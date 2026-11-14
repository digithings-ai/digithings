"""D1 HTTP transport for digikey.

The request shape matches digivault's D1 client: one POST of ``{sql, params}``
or a batch array, Bearer auth, and a bounded retry. This copy does not import
digivault. 401 is one attempt. A bare INSERT is not retried. The client does
not read the environment; the composition root passes the token in.
"""

from __future__ import annotations

import json
import logging
import random
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from digikey.store.errors import StoreUnavailable, UniqueViolation

logger = logging.getLogger(__name__)

API_ROOT = "https://api.cloudflare.com/client/v4"

#: (url, headers, body, content_type) -> (status_code, response_text)
HttpPost = Callable[[str, dict[str, str], bytes, str], tuple[int, str]]

SleepFn = Callable[[float], None]

MAX_ATTEMPTS = 3
INITIAL_BACKOFF_SECONDS = 0.25
BACKOFF_MULTIPLIER = 2.0
#: Kept strictly below ``BACKOFF_MULTIPLIER - 1`` so jitter cannot make attempt
#: N's delay reach attempt N+1's floor. A test can assert growth without
#: controlling the random source.
RETRY_JITTER_FRACTION = 0.2


def default_http_post(
    url: str, headers: dict[str, str], body: bytes, content_type: str
) -> tuple[int, str]:
    import httpx

    response = httpx.post(
        url, headers={**headers, "Content-Type": content_type}, content=body, timeout=60.0
    )
    return response.status_code, response.text


def default_sleep(seconds: float) -> None:
    time.sleep(seconds)


def _is_retryable_status(status: int) -> bool:
    """429 and 5xx only. 401, 400, 403, and 404 are one attempt."""
    return status == 429 or 500 <= status < 600


def _backoff_seconds(attempt: int) -> float:
    """Delay before the retry that follows ``attempt`` (1-indexed)."""
    base = INITIAL_BACKOFF_SECONDS * (BACKOFF_MULTIPLIER ** (attempt - 1))
    return base + base * random.random() * RETRY_JITTER_FRACTION


def _has_bare_insert(sql: str) -> bool:
    """True when any statement's first keyword is INSERT.

    A bare insert is not idempotent. Retrying it can duplicate a row when D1
    applied the call and the response was lost.
    """
    for part in sql.split(";"):
        chunk = part.strip()
        while chunk.startswith("--"):
            chunk = chunk.split("\n", 1)[-1].strip() if "\n" in chunk else ""
        if not chunk:
            continue
        first = chunk.split(None, 1)[0].upper()
        if first == "INSERT":
            return True
    return False


def _reject_transaction_sql(sql: str) -> None:
    """D1 commits each call. BEGIN/COMMIT would pretend a later call can roll back."""
    for part in sql.split(";"):
        chunk = part.strip()
        if not chunk:
            continue
        first = chunk.split(None, 1)[0].upper()
        if first in {"BEGIN", "COMMIT", "ROLLBACK"}:
            raise StoreUnavailable("D1 queries must not send BEGIN, COMMIT, or ROLLBACK")


def stringify_params(params: list[Any]) -> list[Any]:
    """Bind integers as decimal strings and booleans as ``0``/``1``.

    ``None`` stays JSON null so SQL NULL is distinct from a string. Bool is
    checked before int because ``bool`` is a subclass of ``int``.
    """
    out: list[Any] = []
    for value in params:
        if value is None:
            out.append(None)
        elif isinstance(value, bool):
            out.append("1" if value else "0")
        elif isinstance(value, int):
            out.append(str(value))
        elif isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            out.append(value.astimezone(timezone.utc).isoformat())
        elif isinstance(value, str):
            out.append(value)
        else:
            out.append(str(value))
    return out


def _parse_response_body(text: str) -> dict[str, Any]:
    if not text:
        return {}
    try:
        parsed = json.loads(text)
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _error_message(operation: str, status: int, text: str, body: dict[str, Any]) -> str:
    errors = body.get("errors") or []
    detail = json.dumps(errors)[:500] if errors else text[:500]
    return f"d1 {operation} failed ({status}): {detail}"


def _raise_d1_error(operation: str, status: int, text: str, body: dict[str, Any]) -> None:
    message = _error_message(operation, status, text, body)
    if "UNIQUE" in message.upper():
        raise UniqueViolation(message)
    raise StoreUnavailable(message)


class D1HttpClient:
    """POST transport. Holds the token and never reads the environment."""

    def __init__(
        self,
        database_id: str,
        *,
        account_id: str,
        api_token: str,
        http_post: HttpPost | None = None,
        sleep: SleepFn | None = None,
    ) -> None:
        self.database_id = database_id
        self._account_id = account_id
        self._api_token = api_token
        self._post = http_post or default_http_post
        self._sleep = sleep or default_sleep

    def __repr__(self) -> str:
        return f"D1HttpClient(database_id={self.database_id!r})"

    def _url(self) -> str:
        return (
            f"{API_ROOT}/accounts/{self._account_id}/d1/database/{self.database_id}/query"
        )

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_token}"}

    def query(
        self,
        sql: str,
        params: list[Any],
        *,
        operation: str,
        require_primary: bool = False,
    ) -> list[dict[str, Any]]:
        """Run one statement. Returns its rows."""
        payload = {"sql": sql, "params": stringify_params(params)}
        body = self._execute(payload, operation=operation, sql_text=sql)
        return _rows_from_body(operation, body, require_primary=require_primary)

    def execute_batch(self, statements: list[tuple[str, list[Any]]], *, operation: str) -> None:
        """Run several statements as one HTTP batch. No BEGIN/COMMIT."""
        payload = [{"sql": sql, "params": stringify_params(params)} for sql, params in statements]
        sql_text = ";\n".join(sql for sql, _ in statements)
        body = self._execute(payload, operation=operation, sql_text=sql_text)
        result = body.get("result") or []
        if not isinstance(result, list) or len(result) != len(statements):
            raise StoreUnavailable(f"d1 {operation} returned an incomplete batch")
        for item in result:
            if not isinstance(item, dict) or item.get("success") is False:
                errors = item.get("errors") if isinstance(item, dict) else None
                detail = json.dumps(errors)[:500] if errors else "batch statement failed"
                message = f"d1 {operation} failed (200): {detail}"
                if "UNIQUE" in message.upper():
                    raise UniqueViolation(message)
                raise StoreUnavailable(message)

    def _execute(self, payload: Any, *, operation: str, sql_text: str) -> dict[str, Any]:
        _reject_transaction_sql(sql_text)
        import httpx

        allow_retry = not _has_bare_insert(sql_text)
        raw = json.dumps(payload).encode()
        start = time.perf_counter()
        for attempt in range(1, MAX_ATTEMPTS + 1):
            is_last_attempt = attempt == MAX_ATTEMPTS or not allow_retry
            try:
                status, text = self._post(self._url(), self._headers(), raw, "application/json")
            except httpx.HTTPError as exc:
                # httpx hangs the request, including Authorization, off the
                # exception. Build the message from str(exc) only.
                if not is_last_attempt:
                    logger.warning(
                        "d1 query transport failure, retrying",
                        extra={
                            "operation": f"d1_{operation}",
                            "duration_ms": int((time.perf_counter() - start) * 1000),
                            "outcome": "retry",
                            "database_id": self.database_id,
                            "attempt": attempt,
                            "error_type": type(exc).__name__,
                        },
                    )
                    self._sleep(_backoff_seconds(attempt))
                    continue
                logger.error(
                    "d1 query transport failure",
                    extra={
                        "operation": f"d1_{operation}",
                        "duration_ms": int((time.perf_counter() - start) * 1000),
                        "outcome": "error",
                        "database_id": self.database_id,
                        "error_type": type(exc).__name__,
                    },
                )
                raise StoreUnavailable(f"d1 {operation} transport failure: {exc}") from exc

            if _is_retryable_status(status) and not is_last_attempt:
                logger.warning(
                    "d1 query failed, retrying",
                    extra={
                        "operation": f"d1_{operation}",
                        "duration_ms": int((time.perf_counter() - start) * 1000),
                        "outcome": "retry",
                        "database_id": self.database_id,
                        "status_code": status,
                        "attempt": attempt,
                    },
                )
                self._sleep(_backoff_seconds(attempt))
                continue

            body = _parse_response_body(text)
            if status >= 300 or body.get("success") is False or body.get("result") is None:
                logger.error(
                    "d1 query failed",
                    extra={
                        "operation": f"d1_{operation}",
                        "duration_ms": int((time.perf_counter() - start) * 1000),
                        "outcome": "error",
                        "database_id": self.database_id,
                        "status_code": status,
                    },
                )
                _raise_d1_error(operation, status, text, body)
            return body

        raise StoreUnavailable(
            f"d1 {operation} exited its retry loop without returning or raising "
            f"(MAX_ATTEMPTS={MAX_ATTEMPTS})"
        )


def _rows_from_body(
    operation: str, body: dict[str, Any], *, require_primary: bool
) -> list[dict[str, Any]]:
    result = body.get("result") or []
    if not isinstance(result, list):
        raise StoreUnavailable(f"d1 {operation} returned no result list")
    if not result:
        if require_primary:
            raise StoreUnavailable(f"d1 {operation} was not served by the primary")
        return []
    first = result[0]
    if not isinstance(first, dict) or first.get("success") is False:
        errors = first.get("errors") if isinstance(first, dict) else None
        detail = json.dumps(errors)[:500] if errors else "statement failed"
        message = f"d1 {operation} failed (200): {detail}"
        if "UNIQUE" in message.upper():
            raise UniqueViolation(message)
        raise StoreUnavailable(message)
    if require_primary:
        meta = first.get("meta") or {}
        if meta.get("served_by_primary") is not True:
            raise StoreUnavailable(f"d1 {operation} was not served by the primary")
    rows = first.get("results") or []
    return [dict(row) for row in rows]
