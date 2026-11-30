"""Mistral Vibe loopback quota source (digithings #516).

The sentinel in these tests must never appear on stdout, stderr, or a response.
Upstream calls are mocked. Nothing here contacts api.mistral.ai.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import io
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "vibe-usage" / "vibe_usage.py"
_SENTINEL = "fixture-vibe-key-not-for-output"
_RESET = "2027-01-01T00:00:00Z"

pytestmark = pytest.mark.unit


def _load():
    loader = importlib.machinery.SourceFileLoader("vibe_usage_under_test", str(_SCRIPT))
    spec = importlib.util.spec_from_file_location("vibe_usage_under_test", _SCRIPT, loader=loader)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def usage(monkeypatch, tmp_path):
    home = tmp_path / "home"
    root = home / ".config" / "digithings"
    root.mkdir(parents=True)
    root.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    module = _load()
    module.clear_cache()
    return module, home, root


def _write_key(root: Path, value: str, mode: int = 0o600) -> Path:
    path = root / "secrets" / "MISTRAL_USAGE_API_KEY.env"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    path.write_text(value + "\n", encoding="utf-8")
    path.chmod(mode)
    return path


def _budget(percent: object, reset: object = _RESET) -> bytes:
    body = {"vibe_budget": {"usage_percentage": percent, "reset_at": reset}}
    return json.dumps(body).encode("utf-8")


def _captured(capsys) -> str:
    out = capsys.readouterr()
    return out.out + out.err


def test_sample_budget_maps_a_string_percent_and_clamps_over_100(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    status, payload = module.respond(lambda _key: (200, _budget("42.5")))
    assert status == 200
    assert payload == {
        "version": 1,
        "accounts": [
            {
                "id": "vibe",
                "label": "Mistral Vibe",
                "providerInstanceId": "acpRegistry_mistral_vibe",
                "windows": [
                    {
                        "id": "monthly",
                        "kind": "monthly",
                        "label": "Monthly Vibe allowance",
                        "usedPercent": 42.5,
                        "resetsAt": _RESET,
                    }
                ],
            }
        ],
    }
    module.clear_cache()
    status, payload = module.respond(lambda _key: (200, _budget("150")))
    assert status == 200
    assert payload["accounts"][0]["windows"][0]["usedPercent"] == 100
    module.clear_cache()
    status, payload = module.respond(lambda _key: (200, _budget(-4)))
    assert payload["accounts"][0]["windows"][0]["usedPercent"] == 0


def test_null_vibe_budget_is_502(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    status, payload = module.respond(lambda _key: (200, b'{"vibe_budget": null}'))
    assert status == 502
    assert payload == {"error": "no vibe budget"}


def test_uses_vibe_budget_not_api_budget_or_top_level(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    body = {
        "usage_percentage": 1,
        "reset_at": "2026-01-01T00:00:00Z",
        "api_budget": {"usage_percentage": 2, "reset_at": "2026-06-01T00:00:00Z"},
        "vibe_budget": {"usage_percentage": "42.5", "reset_at": _RESET},
    }
    status, payload = module.respond(lambda _key: (200, json.dumps(body).encode()))
    assert status == 200
    window = payload["accounts"][0]["windows"][0]
    assert window["usedPercent"] == 42.5
    assert window["resetsAt"] == _RESET
    rendered = json.dumps(payload)
    assert "2026-01-01" not in rendered
    assert "2026-06-01" not in rendered


def test_null_vibe_budget_does_not_fall_back(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    body = {
        "usage_percentage": 9,
        "reset_at": "2026-01-01T00:00:00Z",
        "api_budget": {"usage_percentage": 8, "reset_at": "2026-06-01T00:00:00Z"},
        "vibe_budget": None,
    }
    status, payload = module.respond(lambda _key: (200, json.dumps(body).encode()))
    assert status == 502
    assert payload == {"error": "no vibe budget"}


def test_upstream_401_403_and_429(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    echoed = json.dumps({"detail": _SENTINEL}).encode("utf-8")
    status, payload = module.respond(lambda _key: (401, echoed))
    assert status == 502
    assert payload == {"error": "mistral key rejected (401)"}
    assert _SENTINEL not in json.dumps(payload)
    module.clear_cache()
    status, payload = module.respond(lambda _key: (403, echoed))
    assert status == 502
    assert payload == {"error": "mistral key rejected (403)"}
    module.clear_cache()
    status, payload = module.respond(lambda _key: (429, echoed))
    assert status == 503
    assert payload == {"error": "mistral rate limited"}
    assert _SENTINEL not in json.dumps(payload)


def test_missing_key_file_is_500_and_does_not_call_upstream(usage):
    module, _home, _root = usage
    called = False

    def fetcher(_key):
        nonlocal called
        called = True
        return 200, _budget(1)

    status, payload = module.respond(fetcher)
    assert status == 500
    assert payload == {"error": "missing token MISTRAL_USAGE_API_KEY"}
    assert called is False


def test_sentinel_never_appears_in_output_or_the_response(usage, capsys):
    module, _home, root = usage
    _write_key(root, _SENTINEL)

    def fetcher(key):
        assert key == _SENTINEL
        body = _budget("42.5")
        return 200, body.replace(b"}", f', "echo": "{_SENTINEL}"}}'.encode("utf-8"), 1)

    status, payload = module.respond(fetcher)
    assert status == 200
    rendered = json.dumps(payload)
    assert _SENTINEL not in rendered
    assert _SENTINEL not in _captured(capsys)
    assert _SENTINEL not in _SCRIPT.read_text(encoding="utf-8")


def test_wrong_mode_and_symlink_escape_are_refused(usage, capsys, tmp_path):
    module, _home, root = usage
    path = _write_key(root, _SENTINEL, mode=0o644)
    status, payload = module.respond(lambda _key: (200, _budget(1)))
    assert status == 500
    assert payload == {"error": "bad token MISTRAL_USAGE_API_KEY"}
    assert _SENTINEL not in json.dumps(payload)
    assert _SENTINEL not in _captured(capsys)

    path.unlink()
    outside = tmp_path / "outside"
    outside.write_text(_SENTINEL + "\n", encoding="utf-8")
    outside.chmod(0o600)
    path.symlink_to(outside)
    module.clear_cache()
    status, payload = module.respond(lambda _key: (200, _budget(1)))
    assert status == 500
    assert _SENTINEL not in json.dumps(payload)
    assert _SENTINEL not in _captured(capsys)


def test_timeout_is_504(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)

    def fetcher(_key):
        raise TimeoutError("timed out")

    status, payload = module.respond(fetcher)
    assert status == 504
    assert payload == {"error": "mistral timeout"}
    assert _SENTINEL not in json.dumps(payload)


def test_success_is_cached_for_sixty_seconds(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    calls = {"n": 0}

    def fetcher(_key):
        calls["n"] += 1
        return 200, _budget("10")

    assert module.respond(fetcher, now=1000.0)[0] == 200
    assert module.respond(fetcher, now=1059.0)[0] == 200
    assert calls["n"] == 1
    assert module.respond(fetcher, now=1060.0)[0] == 200
    assert calls["n"] == 2


def test_default_fetch_puts_the_key_in_the_header_only(usage, monkeypatch):
    module, _home, _root = usage
    seen: dict[str, str] = {}

    def fake_urlopen(request, timeout=0):
        seen["url"] = request.full_url
        seen["header"] = request.get_header("X-api-key")
        body = _budget(1)
        response = io.BytesIO(body)
        response.status = 200

        def read(self, _n):
            return body

        response.read = read.__get__(response, type(response))
        return response

    monkeypatch.setattr(module.urllib.request, "urlopen", fake_urlopen)
    code, raw = module.default_fetch(_SENTINEL)
    assert code == 200
    assert seen["url"] == module.UPSTREAM
    assert _SENTINEL not in seen["url"]
    assert seen["header"] == _SENTINEL
    assert _SENTINEL not in raw.decode("utf-8")


def test_http_error_is_a_status_not_a_timeout(usage, monkeypatch):
    module, _home, _root = usage

    def fake_urlopen(request, timeout=0):
        raise urllib.error.HTTPError(
            module.UPSTREAM,
            401,
            "unauthorized",
            hdrs=None,
            fp=io.BytesIO(f'{{"detail":"{_SENTINEL}"}}'.encode("utf-8")),
        )

    monkeypatch.setattr(module.urllib.request, "urlopen", fake_urlopen)
    code, raw = module.default_fetch(_SENTINEL)
    assert code == 401
    failure = module._upstream_error(code)
    assert failure is not None
    assert failure.status == 502
    assert _SENTINEL not in str(failure)
    assert _SENTINEL in raw.decode("utf-8")


def test_loopback_get_returns_the_quota_and_hides_the_key(usage):
    module, _home, root = usage
    _write_key(root, _SENTINEL)
    module.clear_cache()

    def fetcher(_key):
        return 200, _budget("42.5")

    real_respond = module.respond

    def respond(fetcher=fetcher, now=None):
        return real_respond(fetcher, now=now)

    module.respond = respond
    server = ThreadingHTTPServer((module.HOST, 0), module.Handler)
    assert server.server_address[0] == "127.0.0.1"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/quota", timeout=2) as response:
            raw = response.read()
            status = response.status
        body = json.loads(raw)
        assert status == 200
        assert body["accounts"][0]["windows"][0]["usedPercent"] == 42.5
        assert _SENTINEL.encode("utf-8") not in raw
        missing = urllib.request.Request(f"http://127.0.0.1:{port}/other")
        try:
            urllib.request.urlopen(missing, timeout=2)
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_plist_is_a_template_and_names_the_agent():
    text = (_REPO_ROOT / "scripts" / "vibe-usage" / "ai.digithings.vibe-usage.plist").read_text(
        encoding="utf-8"
    )
    assert "ai.digithings.vibe-usage" in text
    assert "__DIGITHINGS_ROOT__/scripts/vibe-usage/vibe_usage.py" in text
    assert "launchctl" not in text
    assert _SENTINEL not in text
