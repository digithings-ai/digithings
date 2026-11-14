"""D1 transport: retries, envelope, and parameter typing. Not cloud proof."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from digikey.store.d1_http import D1HttpClient, stringify_params
from digikey.store.errors import StoreUnavailable

SENTINEL = "test-token-not-a-secret"
_PROBE = "SELECT 1"


class _LeakyTransport(httpx.TransportError):
    def __init__(self) -> None:
        super().__init__("connection failed")
        self.request = type("Req", (), {"headers": {"Authorization": "Bearer SENTINEL"}})()


def _client(post, sleep):
    return D1HttpClient(
        "db-1",
        account_id="acct",
        api_token=SENTINEL,
        http_post=post,
        sleep=sleep,
    )


def test_transport_error_retries_and_hides_the_request() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        calls.append(1)
        raise _LeakyTransport()

    client = _client(post, sleeps.append)
    with pytest.raises(StoreUnavailable) as raised:
        client.query(_PROBE, [], operation="probe")
    message = str(raised.value)
    assert len(calls) == 3
    assert len(sleeps) == 2
    assert sleeps[0] < sleeps[1]
    assert "SENTINEL" not in message
    assert SENTINEL not in message
    assert "Bearer" not in message


@pytest.mark.parametrize("status", [401, 400, 403, 404])
def test_client_error_is_one_attempt(status: int) -> None:
    calls: list[int] = []

    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        calls.append(1)
        return status, json.dumps({"success": False, "errors": [{"message": "no"}]})

    client = _client(post, lambda _seconds: None)
    with pytest.raises(StoreUnavailable):
        client.query(_PROBE, [], operation="probe")
    assert calls == [1]


def test_retryable_status_backs_off_three_times() -> None:
    calls: list[int] = []
    sleeps: list[float] = []

    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        calls.append(1)
        return 429, json.dumps({"success": False, "errors": [{"message": "slow"}]})

    client = _client(post, sleeps.append)
    with pytest.raises(StoreUnavailable):
        client.query(_PROBE, [], operation="probe")
    assert len(calls) == 3
    assert len(sleeps) == 2
    assert sleeps[0] < sleeps[1]


def test_bare_insert_is_not_retried() -> None:
    calls: list[int] = []

    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        calls.append(1)
        return 429, json.dumps({"success": False, "errors": [{"message": "slow"}]})

    client = _client(post, lambda _seconds: pytest.fail("insert must not sleep"))
    with pytest.raises(StoreUnavailable):
        client.query("INSERT INTO digikey_jti_issued (jti) VALUES (?)", ["abc"], operation="ins")
    assert calls == [1]


def test_http_200_success_false_is_an_error() -> None:
    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        return 200, json.dumps(
            {"success": False, "errors": [{"message": "nope"}], "result": []}
        )

    client = _client(post, lambda _seconds: None)
    with pytest.raises(StoreUnavailable):
        client.query(_PROBE, [], operation="probe")


def test_empty_success_result_is_an_empty_row_set() -> None:
    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        return 200, json.dumps(
            {
                "success": True,
                "result": [
                    {"success": True, "results": [], "meta": {"served_by_primary": True}}
                ],
            }
        )

    client = _client(post, lambda _seconds: None)
    assert client.query(_PROBE, [], operation="probe") == []


def test_begin_and_commit_are_not_posted() -> None:
    calls: list[int] = []

    def post(url, headers, body, content_type):
        del url, headers, body, content_type
        calls.append(1)
        return 200, "{}"

    client = _client(post, lambda _seconds: None)
    for sql in ("BEGIN", "COMMIT", "ROLLBACK"):
        with pytest.raises(StoreUnavailable):
            client.query(sql, [], operation="tx")
    assert calls == []


def test_params_stringify_bool_before_int_and_null() -> None:
    posted: list[dict] = []

    def post(url, headers, body, content_type):
        del url, headers, content_type
        posted.append(json.loads(body))
        return 200, json.dumps(
            {
                "success": True,
                "result": [
                    {"success": True, "results": [], "meta": {"served_by_primary": True}}
                ],
            }
        )

    assert stringify_params([True, False, 2, None]) == ["1", "0", "2", None]
    client = _client(post, lambda _seconds: None)
    client.query("SELECT ?", [None, True, 7], operation="params")
    assert posted[0]["params"] == [None, "1", "7"]
    assert "null" in json.dumps(posted[0]["params"])
    assert SENTINEL not in json.dumps(posted[0])


def test_client_repr_and_source_do_not_carry_the_token() -> None:
    client = _client(lambda *args: (200, "{}"), lambda _seconds: None)
    assert SENTINEL not in repr(client)
    from digikey.store import d1_http

    module_text = Path(d1_http.__file__).read_text(encoding="utf-8")
    assert "import digivault" not in module_text
    assert "from digivault" not in module_text
