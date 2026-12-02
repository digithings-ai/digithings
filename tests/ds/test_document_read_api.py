"""Unit tests for the app-api document read client (#33).

No network: ``httpx.MockTransport`` serves the route's envelope, so URL shape,
auth headers, status mapping and the date guard run exactly as in production
while the test stays offline.
"""

from __future__ import annotations

import hashlib

import httpx
import pytest
from digisearch.document_read_api import (
    DocumentDateMismatch,
    DocumentDateRejected,
    DocumentKeyRejected,
    DocumentNotFound,
    DocumentReadConfig,
    DocumentReadRejected,
    DocumentReadUnavailable,
    read_document,
)
from digisearch.research_ingest import (
    RESEARCH_INDEX_NAME,
    fetch_research_row_from_app_api,
    ingest_research_document_from_app_api,
    ingest_research_payload,
)
from digisearch.search._stub import _stub_index

CONFIG = DocumentReadConfig(base_url="http://app-api.test", token="s3cret")

CONTENT = (
    "Tech sector momentum remains positive heading into Q2 earnings. "
    "Mean-reversion signals are weak; trend followers dominate. " * 4
)


@pytest.fixture(autouse=True)
def _isolate_research_index(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep this module off the shared stub slot and off the semantic chunker."""
    monkeypatch.setenv("DIGISEARCH_CHUNKER", "token")
    _stub_index.pop(RESEARCH_INDEX_NAME, None)
    yield
    _stub_index.pop(RESEARCH_INDEX_NAME, None)


def _row(**overrides: object) -> dict:
    """A row shaped like the route's ``data`` object (twelve fields + content)."""
    row: dict = {
        "document_key": "research/technology",
        "date": "2026-04-21",
        "doc_type": "Daily Digest",
        "segment": "technology",
        "sector": None,
        "run_type": "baseline",
        "category": "research",
        "title": "technology 2026-04-21",
        "payload": {"thesis": "Mean reversion in tech megacaps", "asset_class": "equities"},
        "phase": 1,
        "workspace_id": "ws-1",
        "content": CONTENT,
    }
    row.update(overrides)
    return row


def _envelope(row: dict | None, *, pin: str | None = None) -> dict:
    return {
        "data": row,
        "as_of": (row or {}).get("date"),
        "retrieval_pin": pin,
        "provenance": {
            "source": "core:documents",
            "tip_date": (row or {}).get("date"),
            "marks": "stored",
        },
    }


def _client(
    seen: list[httpx.Request], *, status: int = 200, body: object | None = None
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.mark.unit
def test_reads_row_with_bearer_and_content() -> None:
    seen: list[httpx.Request] = []
    row = _row()

    got = read_document(
        CONFIG, document_key="research/technology", client=_client(seen, body=_envelope(row))
    )

    assert got["document_key"] == row["document_key"]
    assert got["content"] == CONTENT
    request = seen[0]
    assert request.url.path == "/documents"
    # Slashes survive as the key, not as path segments: a path-addressed read
    # would be split by the route registry.
    assert request.url.params["key"] == "research/technology"
    assert request.url.params["include"] == "content"
    assert request.headers["authorization"] == "Bearer s3cret"


@pytest.mark.unit
def test_metadata_only_read_omits_include() -> None:
    seen: list[httpx.Request] = []
    row = _row()
    row.pop("content")

    got = read_document(
        CONFIG,
        document_key="research/technology",
        include_content=False,
        client=_client(seen, body=_envelope(row)),
    )

    assert "include" not in seen[0].url.params
    assert "content" not in got


@pytest.mark.unit
def test_404_is_not_found() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentNotFound):
        read_document(
            CONFIG,
            document_key="research/technology",
            client=_client(
                seen,
                status=404,
                body={"error": {"code": "not_found", "message": "document not found"}},
            ),
        )
    assert len(seen) == 1


@pytest.mark.unit
@pytest.mark.parametrize("status", [400, 401, 403, 422])
def test_refusal_statuses_fail_closed(status: int) -> None:
    with pytest.raises(DocumentReadRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            client=_client([], status=status, body={"error": {"code": "refused"}}),
        )


@pytest.mark.unit
def test_5xx_is_unavailable() -> None:
    with pytest.raises(DocumentReadUnavailable):
        read_document(
            CONFIG,
            document_key="research/technology",
            client=_client([], status=503, body={"error": {}}),
        )


@pytest.mark.unit
@pytest.mark.parametrize("status", [301, 302, 307, 308])
def test_redirect_is_unavailable(status: int) -> None:
    # httpx does not follow redirects by default; a 3xx means the endpoint is
    # misconfigured for this caller, not a row we can read.
    with pytest.raises(DocumentReadUnavailable):
        read_document(
            CONFIG, document_key="research/technology", client=_client([], status=status, body={})
        )


@pytest.mark.unit
def test_transport_error_is_unavailable() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=request)

    with httpx.Client(transport=httpx.MockTransport(boom)) as client:
        with pytest.raises(DocumentReadUnavailable) as excinfo:
            read_document(CONFIG, document_key="research/technology", client=client)
    # The message must not carry the key or the token.
    assert "research/technology" not in str(excinfo.value)
    assert "s3cret" not in str(excinfo.value)


@pytest.mark.unit
@pytest.mark.parametrize(
    "key",
    ["", "   ", "x" * 201, "has spaces and a\nnewline", "emoji-🙂", "semi;colon"],
)
def test_key_validation_rejects_before_sending(key: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentKeyRejected):
        read_document(CONFIG, document_key=key, client=_client(seen, body=_envelope(_row())))
    assert seen == []


@pytest.mark.unit
def test_date_mismatch_is_refused() -> None:
    # The route resolves a key to its newest row; a caller asking for an older
    # date must not receive that row.
    newer = _row(date="2026-04-22")
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            expect_date="2026-04-21",
            client=_client([], body=_envelope(newer)),
        )


@pytest.mark.unit
def test_wrong_key_echoed_is_unavailable() -> None:
    with pytest.raises(DocumentReadUnavailable):
        read_document(
            CONFIG,
            document_key="research/technology",
            client=_client([], body=_envelope(_row(document_key="research/energy"))),
        )


@pytest.mark.unit
def test_missing_data_object_is_unavailable() -> None:
    with pytest.raises(DocumentReadUnavailable):
        read_document(
            CONFIG, document_key="research/technology", client=_client([], body={"data": None})
        )


@pytest.mark.unit
def test_non_json_body_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(DocumentReadUnavailable):
            read_document(CONFIG, document_key="research/technology", client=client)


@pytest.mark.unit
def test_fixture_ingest_without_supabase_matches_supabase_path() -> None:
    """Acceptance: fixture ingestion runs with no Supabase client and matches ids/checksums.

    Scope: a row the route leaves unchanged. The route trims every string field
    and turns whitespace-only ``content`` into ``null``, so a padded stored row
    would legitimately chunk differently — see
    :func:`test_client_does_not_repeat_the_route_normalisation`.
    """
    row = _row()

    # The existing path: a row already fetched from Supabase, indexed directly.
    supabase_result = ingest_research_payload(dict(row))
    supabase_chunk_objs = [
        chunk
        for chunk in _stub_index[RESEARCH_INDEX_NAME]
        if chunk.doc_id == supabase_result.doc_id
    ]
    supabase_chunks = [(chunk.id, chunk.doc_id, chunk.content) for chunk in supabase_chunk_objs]
    assert supabase_chunks, "the Supabase-row path indexed nothing"

    _stub_index.pop(RESEARCH_INDEX_NAME, None)

    # The app-api path: same row served over HTTP, no Supabase client anywhere.
    api_result = ingest_research_document_from_app_api(
        CONFIG,
        "2026-04-21",
        "research/technology",
        client=_client([], body=_envelope(row)),
    )
    assert api_result is not None
    api_chunks = [
        (chunk.id, chunk.doc_id, chunk.content)
        for chunk in _stub_index[RESEARCH_INDEX_NAME]
        if chunk.doc_id == api_result.doc_id
    ]

    assert api_result.doc_id == supabase_result.doc_id
    assert api_result.document_key == supabase_result.document_key
    assert api_result.date == supabase_result.date
    assert api_result.chunks_created == supabase_result.chunks_created
    assert [c[0] for c in api_chunks] == [c[0] for c in supabase_chunks]
    assert (
        hashlib.sha256("".join(c[2] for c in api_chunks).encode()).hexdigest()
        == hashlib.sha256("".join(c[2] for c in supabase_chunks).encode()).hexdigest()
    )
    assert api_chunks[0][2] == supabase_chunks[0][2]

    # Metadata matches except lineage, which is intentionally truthful: this
    # row never went through Supabase and must not be cited as if it had.
    api_meta = [
        dict(chunk.metadata)
        for chunk in _stub_index[RESEARCH_INDEX_NAME]
        if chunk.doc_id == api_result.doc_id
    ]
    supabase_meta = [dict(chunk.metadata) for chunk in supabase_chunk_objs]
    assert len(api_meta) == len(supabase_meta)
    for left, right in zip(api_meta, supabase_meta, strict=True):
        assert left["path"].startswith("app-api://documents/")
        assert right["path"].startswith("supabase://documents/")
        assert {k: v for k, v in left.items() if k not in {"path", "source_url"}} == {
            k: v for k, v in right.items() if k not in {"path", "source_url"}
        }


@pytest.mark.unit
def test_client_does_not_repeat_the_route_normalisation() -> None:
    """The route trims; this client must neither trim nor pad on its own account."""
    padded = _row(content="\n\n  padded body  \n\n")
    fetched = read_document(
        CONFIG, document_key="research/technology", client=_client([], body=_envelope(padded))
    )
    assert fetched["content"] == "\n\n  padded body  \n\n"


@pytest.mark.unit
def test_ingest_skips_absent_and_wrong_date_rows() -> None:
    assert (
        fetch_research_row_from_app_api(
            CONFIG,
            "2026-04-21",
            "research/technology",
            client=_client([], status=404, body={"error": {}}),
        )
        is None
    )
    result = ingest_research_document_from_app_api(
        CONFIG,
        "2026-04-21",
        "research/technology",
        client=_client([], body=_envelope(_row(date="2026-04-22"))),
    )
    assert result is None
    assert RESEARCH_INDEX_NAME not in _stub_index


@pytest.mark.unit
def test_accepts_a_date_object_for_the_requested_date() -> None:
    from datetime import date

    row = _row(date="2026-04-21")
    fetched = fetch_research_row_from_app_api(
        CONFIG, date(2026, 4, 21), "research/technology", client=_client([], body=_envelope(row))
    )
    assert fetched is not None
    assert fetched["date"] == "2026-04-21"


@pytest.mark.unit
def test_a_dated_read_sends_the_date_filter() -> None:
    seen: list[httpx.Request] = []
    row = read_document(
        CONFIG,
        document_key="research/technology",
        at_date="2026-04-21",
        client=_client(seen, body=_envelope(_row())),
    )

    assert row["date"] == "2026-04-21"
    sent = seen[0].url.params
    assert sent["date"] == "2026-04-21"
    assert sent["key"] == "research/technology"


@pytest.mark.unit
def test_a_newer_row_returned_despite_the_date_filter_is_refused() -> None:
    seen: list[httpx.Request] = []

    # The route ignoring date= (or a lagging projection) must not index the
    # newest edition under the date that was asked for.
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            at_date="2026-04-20",
            client=_client(seen, body=_envelope(_row(date="2026-04-21"))),
        )
    assert len(seen) == 1


@pytest.mark.unit
def test_a_datetime_addresses_its_calendar_day() -> None:
    from datetime import datetime, timezone

    seen: list[httpx.Request] = []
    read_document(
        CONFIG,
        document_key="research/technology",
        at_date=datetime(2026, 4, 21, 23, 30, tzinfo=timezone.utc),
        client=_client(seen, body=_envelope(_row())),
    )

    assert seen[0].url.params["date"] == "2026-04-21"


@pytest.mark.unit
def test_an_expectation_alone_is_checked_without_filtering() -> None:
    # expect_date is a local guard, not an addressed read: the request must not
    # grow a date= filter the caller never asked for.
    seen: list[httpx.Request] = []
    row = read_document(
        CONFIG,
        document_key="research/technology",
        expect_date="2026-04-21",
        client=_client(seen, body=_envelope(_row(date="2026-04-21"))),
    )

    assert row["date"] == "2026-04-21"
    assert "date" not in seen[0].url.params


@pytest.mark.unit
def test_an_undated_read_sends_no_date_filter() -> None:
    seen: list[httpx.Request] = []
    read_document(
        CONFIG,
        document_key="research/technology",
        client=_client(seen, body=_envelope(_row())),
    )

    assert "date" not in seen[0].url.params


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    [
        "2026-4-1",
        "2026-02-30",
        "21-04-2026",
        "  ",
        "2026-04-21T00:00:00",
        "2026-04-21T23:00:00-05:00",
    ],
)
def test_a_bad_date_is_rejected_before_any_request(bad: str) -> None:
    seen: list[httpx.Request] = []

    with pytest.raises(DocumentDateRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            at_date=bad,
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_contradictory_dates_are_rejected_before_any_request() -> None:
    seen: list[httpx.Request] = []

    with pytest.raises(DocumentDateRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            at_date="2026-04-20",
            expect_date="2026-04-21",
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_a_before_read_sends_the_before_filter_and_no_exact_date() -> None:
    seen: list[httpx.Request] = []
    row = read_document(
        CONFIG,
        document_key="research/technology",
        before="2026-04-21",
        client=_client(seen, body=_envelope(_row(date="2026-04-20"))),
    )

    assert row["date"] == "2026-04-20"
    sent = seen[0].url.params
    assert sent["before"] == "2026-04-21"
    assert "date" not in sent
    assert sent["key"] == "research/technology"


@pytest.mark.unit
def test_a_before_read_refuses_the_boundary_day_itself() -> None:
    # before= is strictly before: an edition ON that date is not the read asked
    # for, and indexing it as "the previous edition" would be a wrong day.
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row(date="2026-04-21"))),
        )
    assert len(seen) == 1


@pytest.mark.unit
def test_a_before_read_refuses_a_later_row() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row(date="2026-04-25"))),
        )


@pytest.mark.unit
def test_a_before_read_refuses_a_row_with_no_usable_date() -> None:
    # A date that cannot be shown to precede the cutoff fails closed, the same
    # way a wrong date does: nothing is indexed under an unproven day.
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row(date=""))),
        )


@pytest.mark.unit
def test_a_before_read_refuses_a_returned_date_that_is_not_a_calendar_day() -> None:
    # Well-formed but non-existent days still sort before the cutoff, so the
    # shape alone is not proof: the day has to exist.
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row(date="2026-02-30"))),
        )


@pytest.mark.unit
def test_before_and_at_date_together_are_rejected_before_any_request() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            at_date="2026-04-20",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad",
    [
        "2026-4-1",
        "2026-02-30",
        "21-04-2026",
        "  ",
        "2026-04-21T00:00:00",
        "2026-04-21T23:00:00-05:00",
    ],
)
def test_a_bad_before_is_rejected_before_any_request(bad: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            before=bad,
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_an_expectation_on_the_cutoff_is_rejected_before_any_request() -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateRejected):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            expect_date="2026-04-21",
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_a_before_read_keeps_an_earlier_expectation() -> None:
    seen: list[httpx.Request] = []
    row = read_document(
        CONFIG,
        document_key="research/technology",
        before="2026-04-21",
        expect_date="2026-04-20",
        client=_client(seen, body=_envelope(_row(date="2026-04-20"))),
    )

    assert row["date"] == "2026-04-20"
    assert seen[0].url.params["before"] == "2026-04-21"


@pytest.mark.unit
def test_a_before_read_still_refuses_a_row_that_is_not_the_expected_one() -> None:
    # expect_date is checked as an exact match even when a cutoff also applies;
    # the cutoff branch must not swallow the expectation.
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            expect_date="2026-04-20",
            client=_client(seen, body=_envelope(_row(date="2026-04-19"))),
        )
    assert seen[0].url.params["before"] == "2026-04-21"


@pytest.mark.unit
def test_a_before_read_accepts_a_date_object_and_drops_a_clock_time() -> None:
    from datetime import date, datetime, timezone

    seen: list[httpx.Request] = []
    read_document(
        CONFIG,
        document_key="research/technology",
        before=date(2026, 4, 21),
        client=_client(seen, body=_envelope(_row(date="2026-04-20"))),
    )
    read_document(
        CONFIG,
        document_key="research/technology",
        before=datetime(2026, 4, 21, 23, 30, tzinfo=timezone.utc),
        client=_client(seen, body=_envelope(_row(date="2026-04-20"))),
    )

    assert [request.url.params["before"] for request in seen] == ["2026-04-21", "2026-04-21"]


@pytest.mark.unit
def test_a_before_read_with_no_earlier_edition_is_not_found() -> None:
    # The route answers the same 404 for "no edition before that date" as for an
    # unknown key, so the client has one absence to report.
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentNotFound):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, status=404, body={"error": "not_found"}),
        )
    assert len(seen) == 1


@pytest.mark.unit
def test_the_ingest_adapter_addresses_the_date_it_names() -> None:
    seen: list[httpx.Request] = []
    row = fetch_research_row_from_app_api(
        CONFIG, "2026-04-21", "research/technology", client=_client(seen, body=_envelope(_row()))
    )

    assert row is not None
    assert seen[0].url.params["date"] == "2026-04-21"


@pytest.mark.unit
def test_the_ingest_adapter_drops_the_clock_time() -> None:
    # A datetime is a date's subtype. Pasting isoformat() onto the query would
    # send a timestamp that matches no date column, so the row would silently
    # go missing — the adapter is documented as accepting str | date.
    from datetime import datetime, timedelta, timezone

    seen: list[httpx.Request] = []
    row = fetch_research_row_from_app_api(
        CONFIG,
        # 23:30 on the 21st at -05:00 is the 22nd in UTC: the day the caller
        # named is the 21st, and truncating an isoformat string would not say so.
        datetime(2026, 4, 21, 23, 30, tzinfo=timezone(timedelta(hours=-5))),
        "research/technology",
        client=_client(seen, body=_envelope(_row())),
    )

    assert row is not None
    assert seen[0].url.params["date"] == "2026-04-21"


@pytest.mark.unit
def test_a_missing_date_is_refused_rather_than_sent() -> None:
    # None is outside the declared str | date contract, so it is a caller bug:
    # refusing it beats sending date=None and getting an empty result back.
    seen: list[httpx.Request] = []

    with pytest.raises(DocumentDateRejected):
        fetch_research_row_from_app_api(
            CONFIG,
            None,  # type: ignore[arg-type]
            "research/technology",
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_the_ingest_adapter_refuses_a_timestamp_string() -> None:
    # The adapter feeds the read client's date filter. A string cut to ten
    # characters would address the 21st for a value that is the 22nd in UTC.
    seen: list[httpx.Request] = []

    with pytest.raises(DocumentDateRejected):
        fetch_research_row_from_app_api(
            CONFIG,
            "2026-04-21T23:00:00-05:00",
            "research/technology",
            client=_client(seen, body=_envelope(_row())),
        )
    assert seen == []


@pytest.mark.unit
def test_the_ingest_adapter_rejects_a_malformed_date_without_a_request() -> None:
    seen: list[httpx.Request] = []

    with pytest.raises(DocumentDateRejected):
        fetch_research_row_from_app_api(
            CONFIG, "2026-4-1", "research/technology", client=_client(seen, body=_envelope(_row()))
        )
    assert seen == []


# A returned date is validated in full before it is compared. Slicing the first
# ten characters let ``2026-04-20garbage`` pass as the 20th, both against a
# cutoff and against an exact expectation.
_MALFORMED_RETURNED_DATES = [
    "2026-04-20garbage",
    "2026-04-20 garbage",
    "2026-04-20T",
    "2026-04-20T25:00:00",
    "2026-04-20T00:00:00+99:00",
    "2026-04-20\n",
    "20260420",
]

# The full-timestamp shapes a ``date`` column can serialise to. Each names the
# 20th as written; the offset does not move the edition to another day.
_TIMESTAMPED_RETURNED_DATES = [
    "2026-04-20T00:00:00",
    "2026-04-20T00:00:00Z",
    "2026-04-20T00:00:00+00:00",
    "2026-04-20T00:00:00.000000+00:00",
    "2026-04-20 00:00:00",
]


@pytest.mark.unit
@pytest.mark.parametrize("returned", _MALFORMED_RETURNED_DATES)
@pytest.mark.parametrize("expect", [None, "2026-04-20"])
def test_a_before_read_refuses_a_malformed_returned_date(returned: str, expect: str | None) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            expect_date=expect,
            client=_client(seen, body=_envelope(_row(date=returned))),
        )
    assert len(seen) == 1


@pytest.mark.unit
@pytest.mark.parametrize("returned", _MALFORMED_RETURNED_DATES)
def test_an_exact_read_refuses_a_malformed_returned_date(returned: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            at_date="2026-04-20",
            client=_client(seen, body=_envelope(_row(date=returned))),
        )
    assert len(seen) == 1


@pytest.mark.unit
@pytest.mark.parametrize("returned", _TIMESTAMPED_RETURNED_DATES)
@pytest.mark.parametrize(
    "dates",
    [
        {"before": "2026-04-21"},
        {"before": "2026-04-21", "expect_date": "2026-04-20"},
        {"at_date": "2026-04-20"},
    ],
)
def test_a_timestamped_returned_date_is_read_as_its_day(
    returned: str, dates: dict[str, str]
) -> None:
    seen: list[httpx.Request] = []
    row = read_document(
        CONFIG,
        document_key="research/technology",
        client=_client(seen, body=_envelope(_row(date=returned))),
        **dates,
    )
    assert row["date"] == returned


@pytest.mark.unit
@pytest.mark.parametrize("returned", ["2026-04-21T00:00:00", "2026-04-21 00:00:00+00:00"])
def test_a_before_read_refuses_a_timestamp_on_the_cutoff_day(returned: str) -> None:
    seen: list[httpx.Request] = []
    with pytest.raises(DocumentDateMismatch):
        read_document(
            CONFIG,
            document_key="research/technology",
            before="2026-04-21",
            client=_client(seen, body=_envelope(_row(date=returned))),
        )
