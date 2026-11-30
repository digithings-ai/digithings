#!/usr/bin/env python3
"""Loopback HTTP quota source for the Mistral Vibe monthly allowance.

Binds 127.0.0.1:8794 and serves GET /v1/quota in T3's HttpQuotaResponse shape.
The upstream is GET https://api.mistral.ai/v1/billing/budget with the key in
x-api-key. Stdlib only. This file does not install a launchd agent and does
not change T3 settings.

The key is MISTRAL_USAGE_API_KEY, one line in
$HOME/.config/digithings/secrets/MISTRAL_USAGE_API_KEY.env (mode 0600, owned
by the current user). The same relative path is in scripts/dt-secrets
TOKEN_FILES. A missing file is HTTP 500 ``missing token MISTRAL_USAGE_API_KEY``.
The value is never printed, logged, or copied into a response.
"""

from __future__ import annotations

import json
import os
import stat
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8794
QUOTA_PATH = "/v1/quota"
UPSTREAM = "https://api.mistral.ai/v1/billing/budget"
TOKEN_NAME = "MISTRAL_USAGE_API_KEY"
TOKEN_RELATIVE = "secrets/MISTRAL_USAGE_API_KEY.env"
CACHE_SECONDS = 60.0
UPSTREAM_TIMEOUT = 8
MAX_BODY = 1_048_576
MISSING = f"missing token {TOKEN_NAME}"
BAD = f"bad token {TOKEN_NAME}"

_cache = {"at": 0.0, "body": None}
_lock = threading.Lock()


class QuotaError(Exception):
    """A non-2xx quota result. ``error`` is safe to return; it never holds the key."""

    def __init__(self, status: int, error: str) -> None:
        self.status = status
        self.error = error
        super().__init__(error)


def clear_cache() -> None:
    with _lock:
        _cache["at"] = 0.0
        _cache["body"] = None


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def read_key() -> str:
    """Read the mapped token file. Raise QuotaError; never return or print the value on failure."""
    home_text = os.environ.get("HOME", "").strip()
    if not home_text:
        raise QuotaError(500, MISSING)
    home = Path(home_text)
    root = home / ".config" / "digithings"
    if not root.exists():
        raise QuotaError(500, MISSING)
    try:
        resolved_home = home.resolve()
        resolved_root = root.resolve()
    except OSError:
        raise QuotaError(500, BAD) from None
    if not _within(resolved_root, resolved_home):
        raise QuotaError(500, BAD)

    current = root
    for part in Path(TOKEN_RELATIVE).parts:
        current = current / part
        try:
            if current.is_symlink():
                if not _within(current.resolve(), resolved_root):
                    raise QuotaError(500, BAD)
            elif not current.exists():
                raise QuotaError(500, MISSING)
        except QuotaError:
            raise
        except OSError:
            raise QuotaError(500, BAD) from None

    try:
        resolved = current.resolve()
        if not _within(resolved, resolved_root):
            raise QuotaError(500, BAD)
        info = resolved.stat()
    except QuotaError:
        raise
    except OSError:
        raise QuotaError(500, BAD) from None
    if not stat.S_ISREG(info.st_mode):
        raise QuotaError(500, BAD)
    if stat.S_IMODE(info.st_mode) != 0o600:
        raise QuotaError(500, BAD)
    if info.st_uid != os.getuid():
        raise QuotaError(500, BAD)
    try:
        value = resolved.read_text(encoding="utf-8").strip()
    except OSError:
        raise QuotaError(500, BAD) from None
    if not value or "\n" in value or "\r" in value:
        raise QuotaError(500, BAD)
    return value


def clamp_percent(raw: object) -> float | int:
    """Parse usage_percentage, including a numeric string, and clamp to 0..100."""
    if isinstance(raw, bool) or raw is None:
        raise ValueError(BAD)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            raise ValueError(BAD)
        value = float(text)
    elif isinstance(raw, (int, float)):
        value = float(raw)
    else:
        raise ValueError(BAD)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(BAD)
    clamped = min(100.0, max(0.0, value))
    if clamped == int(clamped):
        return int(clamped)
    return clamped


def quota_from_budget(payload: object) -> dict:
    budget = payload.get("vibe_budget") if isinstance(payload, dict) else None
    if not isinstance(budget, dict):
        raise QuotaError(502, "no vibe budget")
    try:
        used = clamp_percent(budget.get("usage_percentage"))
    except (TypeError, ValueError):
        raise QuotaError(502, "no vibe budget") from None
    window: dict = {
        "id": "monthly",
        "kind": "monthly",
        "label": "Monthly Vibe allowance",
        "usedPercent": used,
    }
    reset = budget.get("reset_at")
    if reset is not None:
        if not isinstance(reset, str) or not reset.strip():
            raise QuotaError(502, "no vibe budget")
        window["resetsAt"] = reset
    return {
        "version": 1,
        "accounts": [
            {
                "id": "vibe",
                "label": "Mistral Vibe",
                "providerInstanceId": "acpRegistry_mistral_vibe",
                "windows": [window],
            }
        ],
    }


def _upstream_error(code: int) -> QuotaError | None:
    if 200 <= code < 300:
        return None
    if code in (401, 403):
        return QuotaError(502, f"mistral key rejected ({code})")
    if code == 429:
        return QuotaError(503, "mistral rate limited")
    return QuotaError(502, "no vibe budget")


def default_fetch(key: str) -> tuple[int, bytes]:
    """GET the budget. HTTP errors become status codes. Timeouts become QuotaError 504.

    The key travels only in the x-api-key header. It is not placed in the URL,
    an exception message, or the returned body (the body is upstream bytes the
    caller must not forward).
    """
    request = urllib.request.Request(
        UPSTREAM,
        headers={"Accept": "application/json", "x-api-key": key},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=UPSTREAM_TIMEOUT) as response:
            return response.status, response.read(MAX_BODY)
    except urllib.error.HTTPError as exc:
        # HTTPError is a URLError. It must be handled before the timeout branch
        # or a 401 becomes a 504.
        try:
            body = exc.read(MAX_BODY)
        except OSError:
            body = b""
        return exc.code, body
    except (TimeoutError, urllib.error.URLError):
        raise QuotaError(504, "mistral timeout") from None


def _uncached(fetcher) -> tuple[int, dict]:
    try:
        key = read_key()
    except QuotaError as exc:
        return exc.status, {"error": exc.error}
    try:
        code, raw = fetcher(key)
    except QuotaError as exc:
        return exc.status, {"error": exc.error}
    except (TimeoutError, OSError):
        return 504, {"error": "mistral timeout"}
    failure = _upstream_error(code)
    if failure is not None:
        return failure.status, {"error": failure.error}
    try:
        payload = json.loads(raw.decode("utf-8"))
        return 200, quota_from_budget(payload)
    except QuotaError as exc:
        return exc.status, {"error": exc.error}
    except (UnicodeError, json.JSONDecodeError, TypeError, ValueError):
        return 502, {"error": "no vibe budget"}


def respond(fetcher=default_fetch, *, now: float | None = None) -> tuple[int, dict]:
    """Return (status, JSON object). Successful mappings are cached for 60 seconds."""
    moment = time.monotonic() if now is None else now
    with _lock:
        cached = _cache["body"]
        if cached is not None and moment - _cache["at"] < CACHE_SECONDS:
            return 200, cached
    status, payload = _uncached(fetcher)
    if status == 200:
        with _lock:
            _cache["at"] = moment
            _cache["body"] = payload
    return status, payload


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path != QUOTA_PATH:
            self._send(404, {"error": "not found"})
            return
        status, payload = respond()
        self._send(status, payload)

    def log_message(self, fmt: str, *args: object) -> None:
        """Drop access logs. They are not needed, and a request line must not grow a secret."""
        return None

    def _send(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)


def serve() -> None:
    if HOST != "127.0.0.1":
        raise SystemExit(2)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        return
    finally:
        server.server_close()


if __name__ == "__main__":
    serve()
