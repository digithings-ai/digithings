"""Read one ``documents`` row through the app-api route the server must serve (#33).

This is the client half of a move away from a direct Supabase select: one
bounded, authenticated read of a single row. The route itself lives in the
service that owns ``/documents``, not in this repository, so everything below
describes the contract this client expects of that route rather than shipped
server code. The payload tests here hold the client to its half; the guarantees
that only a server can make are named as such and are not tested here.

Expected route: ``GET /documents?key=<document_key>[&date=<YYYY-MM-DD>][&before=<YYYY-MM-DD>][&include=content]``. It must
return the twelve metadata columns, make the body opt-in behind
``include=content``, scope every read to the deployment's workspace, and answer
an unknown key and another workspace's key with one indistinguishable 404. The
last of those is asserted server-side and cannot be proven by a client test —
nothing here claims otherwise.

Date semantics are the one place this client is deliberately stricter than the
expected route. Without a date the route resolves a key to its newest row
(``order=date.desc&limit=1``), which is not what a historical or resumed ingest
wants. Such a caller passes ``at_date``: the read is addressed with
``date=YYYY-MM-DD`` (the route's exact-edition filter) and the returned row is
still checked against that date, so a route that ignores the filter, or a
projection that lags it, raises :class:`DocumentDateMismatch` instead of
indexing the wrong day. A caller that wants the newest edition *strictly
earlier* than a day passes ``before``: the read is addressed with
``before=YYYY-MM-DD`` (the route's ``date=lt.`` filter, so the bound excludes
the newest row inside the query rather than after one row comes back), and the
returned row is checked against the bound — a row on or after the cutoff raises
:class:`DocumentDateMismatch`. The two addressed shapes are mutually exclusive,
as they are on the route.

Two things this client does not do, because they are the route's job:

- **Normalise.** The expected contract has every string field already trimmed
  and a whitespace-only ``content`` returned as ``null`` rather than ``""``. A
  row read through the route can therefore differ from the same row read
  straight from Supabase when the stored value carried padding. Parity between
  the two paths is asserted for rows the route leaves unchanged, which is what
  the fixtures use; this client neither trims nor pads on its own account, so
  what the route answered is what gets indexed.
- **Follow redirects.** A 3xx means the endpoint is misconfigured for this
  caller, so it fails like any other transport problem instead of silently
  reading from wherever it points.

Configuration is passed in rather than read from the environment: no existing
deployment acquires new behaviour because this module exists.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import date as _date
from datetime import datetime as _datetime
from typing import Any, Mapping
from urllib.parse import urlencode

import httpx
from digibase.http import outbound_service_headers
from digibase.http_client import sync_client

logger = logging.getLogger(__name__)

#: Longest ``document_key`` this client will send. The expected route bound is
#: the same; check locally to fail before a request rather than after one.
MAX_DOCUMENT_KEY = 200

#: The key alphabet this client will send. A key outside it is treated as a
#: client bug, not as a document that happens not to exist.
DOCUMENT_KEY_RE = re.compile(r"^[A-Za-z0-9 ._:@/+\-]+$")

#: The only date shape this client will send. The route's ``date=`` filter is an
#: exact edition, so a partial or timestamped value would address something the
#: caller did not mean (or be refused upstream after a round trip).
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

#: The shape of a returned ``date``: a day, optionally followed by a clock time.
#: Only a prefilter — :func:`_returned_day` parses the full value.
_RETURNED_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})(?:[T ].+)?")


class DocumentReadError(RuntimeError):
    """Base class for a failed document read."""


class DocumentKeyRejected(DocumentReadError):
    """The key cannot be sent: blank, too long, or outside the allowed set."""


class DocumentNotFound(DocumentReadError):
    """The route answered 404 — unknown key, or a key in another workspace."""


class DocumentReadRejected(DocumentReadError):
    """The route refused the caller (401, 403, or another 4xx)."""


class DocumentReadUnavailable(DocumentReadError):
    """The route or the transport failed, or the body was not usable."""


class DocumentDateMismatch(DocumentReadError):
    """The returned row is for a different date than the caller asked for.

    Covers both addressed shapes: an exact ``at_date`` that the row does not
    equal, and a ``before`` cutoff that the row does not strictly precede.
    """


class DocumentDateRejected(DocumentReadError):
    """The date cannot be sent: not an ISO calendar day, or self-contradictory."""


@dataclass(frozen=True)
class DocumentReadConfig:
    """Where to read documents from, and as whom.

    ``token`` is the raw bearer secret (digikey JWT or API key material) — not
    a pre-prefixed ``Authorization`` value.
    """

    base_url: str
    token: str | None = None
    timeout: float = 15.0


def validate_document_key(document_key: str) -> str:
    """Return the trimmed key, or raise :class:`DocumentKeyRejected`.

    Applies the client-side half of the key contract so a malformed key never
    costs a round trip and never reads like an absent document.
    """
    key = (document_key or "").strip()
    if not key:
        raise DocumentKeyRejected("document key is blank")
    if len(key) > MAX_DOCUMENT_KEY:
        raise DocumentKeyRejected(f"document key exceeds {MAX_DOCUMENT_KEY} characters")
    if not DOCUMENT_KEY_RE.match(key):
        raise DocumentKeyRejected("document key contains characters outside [A-Za-z0-9 ._:@/+\\-]")
    return key


def iso_day(value: object, field: str) -> str:
    """Return ``value`` as ``YYYY-MM-DD``, or raise :class:`DocumentDateRejected`.

    A ``date`` names one day and so does a ``datetime``: the clock time has no
    bearing on which edition is addressed, so it is dropped rather than pasted
    onto the front of the string. A timestamp *string* is refused instead of
    truncated, because ``2026-04-21T23:00:00-05:00`` is the 22nd in UTC and a
    silent ``[:10]`` would address a day the caller did not name.
    """
    if isinstance(value, _datetime):
        text = value.date().isoformat()
    else:
        text = value.isoformat() if hasattr(value, "isoformat") else str(value)
    text = text.strip()
    if not DATE_RE.match(text):
        raise DocumentDateRejected(f"{field} must be an ISO date (YYYY-MM-DD)")
    try:
        _date.fromisoformat(text)
    except ValueError as exc:
        raise DocumentDateRejected(f"{field} is not a calendar day: {text}") from exc
    return text


def _returned_day(value: object) -> str | None:
    """The ISO day a returned ``date`` names, or ``None`` when it names none.

    The whole value is validated, never just its first ten characters:
    ``2026-04-20garbage`` names no day, and slicing it would let it pass as the
    20th against a cutoff or an exact expectation. Accepted shapes are a bare
    calendar day and an ISO timestamp on one (``T`` or space separator,
    optional fraction and offset), which is how a ``date`` column can
    serialise. The day is the one written: the offset is not used to move the
    edition onto another day.
    """
    if not isinstance(value, str):
        return None
    match = _RETURNED_DATE_RE.fullmatch(value)
    if match is None:
        return None
    day = match.group(1)
    try:
        _date.fromisoformat(day)
        if len(value) > len(day):
            _datetime.fromisoformat(value)
    except ValueError:
        return None
    return day


def read_document(
    config: DocumentReadConfig,
    *,
    document_key: str,
    include_content: bool = True,
    at_date: str | _date | None = None,
    before: str | _date | None = None,
    expect_date: str | _date | None = None,
    client: httpx.Client | None = None,
) -> Mapping[str, Any]:
    """Read one document row by ``document_key``.

    Parameters
    ----------
    config:
        Base URL, bearer token and timeout. See :class:`DocumentReadConfig`.
    document_key:
        The key to read. Validated locally before the request.
    include_content:
        Ask for the body (``include=content``). Off means a metadata-only read,
        which the expected route serves without the ``content`` column at all.
    at_date:
        The edition to address, sent as the route's ``date=YYYY-MM-DD`` filter.
        A ``YYYY-MM-DD`` string, a ``date`` or a ``datetime`` — for the last the
        clock time is dropped, since it names no edition. A timestamp *string*
        is refused rather than truncated: the first ten characters of
        ``2026-04-21T23:00:00-05:00`` are the 22nd in UTC. Anything that is not
        an ISO calendar day raises :class:`DocumentDateRejected` before a
        request is made. Also applied as the returned row's date check.
    before:
        The cutoff for "the newest edition strictly earlier than this day",
        sent as the route's ``before=YYYY-MM-DD`` filter (a ``date=lt.``
        predicate in the query). Same accepted shapes as ``at_date``. Mutually
        exclusive with ``at_date``: passing both raises
        :class:`DocumentDateRejected` before a request is made, as the route
        would answer 400. The returned row must strictly precede the cutoff —
        an edition on that date, a later one, or a date that cannot be shown
        to precede it raises :class:`DocumentDateMismatch`, so a filter the
        server ignored is caught instead of indexed.
    expect_date:
        The ISO date the caller believes the row belongs to. When given, a row
        whose ``date`` differs raises :class:`DocumentDateMismatch`; nothing is
        returned to be indexed under the wrong day.
    client:
        Optional caller-owned ``httpx.Client`` (tests, connection reuse). When
        omitted a short-lived bounded-timeout client is created and closed.

    Returns
    -------
    Mapping[str, Any]
        The route's ``data`` object as expected: the twelve metadata fields,
        plus ``content`` when requested.

    Raises
    ------
    DocumentKeyRejected, DocumentNotFound, DocumentReadRejected,
    DocumentReadUnavailable, DocumentDateMismatch, DocumentDateRejected
        See each class. Every failure is a typed exception so callers can tell
        "absent" from "refused" from "broken".
    """
    key = validate_document_key(document_key)
    addressed = None if at_date is None else iso_day(at_date, "at_date")
    cutoff = None if before is None else iso_day(before, "before")
    if addressed is not None and cutoff is not None:
        # The route answers 400 for this pair; refuse it before the round trip.
        raise DocumentDateRejected("at_date and before are mutually exclusive")
    if expect_date is not None:
        expected = iso_day(expect_date, "expect_date")
        if addressed is not None and addressed != expected:
            raise DocumentDateRejected(
                f"at_date {addressed!r} contradicts expect_date {expected!r}"
            )
        if cutoff is not None and expected >= cutoff:
            raise DocumentDateRejected(
                f"expect_date {expected!r} does not precede before {cutoff!r}"
            )
    else:
        expected = addressed
    params: dict[str, str] = {"key": key}
    if addressed is not None:
        params["date"] = addressed
    elif cutoff is not None:
        params["before"] = cutoff
    if include_content:
        params["include"] = "content"
    url = f"{config.base_url.rstrip('/')}/documents?{urlencode(params)}"
    headers = outbound_service_headers(None, config.token, extra={"Accept": "application/json"})

    owns_client = client is None
    http = client or sync_client(timeout=config.timeout)
    try:
        try:
            response = http.get(url, headers=headers)
        except httpx.HTTPError as exc:
            # Type name only: a message can carry the URL, and the URL carries
            # the document key.
            raise DocumentReadUnavailable(f"documents read failed: {type(exc).__name__}") from exc

        if response.status_code == 404:
            raise DocumentNotFound(f"document not found: {key}")
        if response.status_code >= 500:
            raise DocumentReadUnavailable(
                f"documents read unavailable ({response.status_code}) for {key}"
            )
        if 300 <= response.status_code < 400:
            raise DocumentReadUnavailable(
                f"documents read redirected ({response.status_code}); the endpoint is misconfigured for {key}"
            )
        if response.status_code != 200:
            raise DocumentReadRejected(f"documents read refused ({response.status_code}) for {key}")

        try:
            body = response.json()
        except ValueError as exc:
            raise DocumentReadUnavailable("documents read returned a non-JSON body") from exc
    finally:
        if owns_client:
            http.close()

    row = body.get("data") if isinstance(body, Mapping) else None
    if not isinstance(row, Mapping):
        raise DocumentReadUnavailable("documents read returned no data object")

    returned_key = row.get("document_key")
    if returned_key != key:
        # A wrong row under the right status is worse than an error.
        raise DocumentReadUnavailable(f"documents read returned key {returned_key!r} for {key!r}")

    if expected is not None or cutoff is not None:
        # Validate the whole returned date before any comparison: a value that
        # names no calendar day is refused, never compared as a string prefix.
        actual = _returned_day(row.get("date"))
        shown = actual or "no valid date"
        if expected is not None:
            if actual != expected:
                raise DocumentDateMismatch(
                    f"documents read returned {shown!r} for requested date {expected!r} ({key})"
                )
        elif cutoff is not None and (actual is None or actual >= cutoff):
            # Strictly earlier: an edition on the cutoff day is not "before" it.
            raise DocumentDateMismatch(
                f"documents read returned {shown!r} for before {cutoff!r} ({key})"
            )

    return row


__all__ = [
    "DOCUMENT_KEY_RE",
    "MAX_DOCUMENT_KEY",
    "DATE_RE",
    "DocumentDateMismatch",
    "DocumentDateRejected",
    "DocumentKeyRejected",
    "DocumentNotFound",
    "DocumentReadConfig",
    "DocumentReadError",
    "DocumentReadRejected",
    "DocumentReadUnavailable",
    "iso_day",
    "read_document",
    "validate_document_key",
]
