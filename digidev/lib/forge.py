"""Forgejo JSON client with an injected credential provider.

Every fact the client needs is injected: the base URL, an optional token
provider, a timeout, and an optional transport. There is no house path, no
organisation constant, and no file read for a token; the caller supplies the
credential through ``token_provider``.
"""

from __future__ import annotations

import json
import re
import typing
import urllib.error
import urllib.request
from dataclasses import dataclass


class ForgeError(Exception):
    """Raised for transport-level failures. HTTP status codes are returned."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class ForgeConfig:
    """Configuration for a Forgejo client instance."""

    base_url: str
    token_provider: typing.Callable[[], str] | None = None
    timeout: float = 20.0
    transport: typing.Callable[[urllib.request.Request, float], tuple[int, bytes]] | None = None


def _default_transport(request: urllib.request.Request, timeout: float) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.getcode(), response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _segment(name: str, value: object) -> str:
    """Validate one URL path segment (owner or repo); refuse anything else."""
    text = value if isinstance(value, str) else ""
    if not text or not _SEGMENT.match(text) or ".." in text or text.endswith(".git"):
        raise ValueError(f"{name} must be one plain path segment, got {value!r}")
    return text


def _parse_body(raw: bytes) -> object:
    if not raw:
        return None
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return text


def api(
    config: ForgeConfig,
    method: str,
    path: str,
    payload: dict | None = None,
) -> tuple[int, object]:
    """Perform one Forgejo API request and return ``(status, parsed)``."""

    url = config.base_url.rstrip("/") + "/" + path.lstrip("/")
    body = json.dumps(payload).encode("utf-8") if payload is not None else None

    headers: dict[str, str] = {
        "Accept": "application/json",
        "User-Agent": "digidev",
    }
    if body is not None:
        headers["Content-Type"] = "application/json"

    if config.token_provider is not None:
        value = config.token_provider()
        if value is not None:
            value = str(value).strip()
            if value:
                headers["Authorization"] = "token " + value

    request = urllib.request.Request(url, data=body, method=method, headers=headers)

    transport = config.transport if config.transport is not None else _default_transport
    try:
        status, raw = transport(request, config.timeout)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise ForgeError(0, f"transport: {exc}") from exc

    if raw is None:
        raw = b""
    elif isinstance(raw, str):
        raw = raw.encode("utf-8")
    return status, _parse_body(bytes(raw))


def get(config: ForgeConfig, path: str) -> tuple[int, object]:
    """GET ``path`` and return ``(status, parsed)``."""
    return api(config, "GET", path)


def post(config: ForgeConfig, path: str, payload: dict) -> tuple[int, object]:
    """POST ``payload`` to ``path`` and return ``(status, parsed)``."""
    return api(config, "POST", path, payload)


def pull_state(config: ForgeConfig, owner: str, repo: str, number: int) -> dict:
    """Fetch one pull request and return its normalised state."""
    status, data = get(
        config,
        f"/api/v1/repos/{_segment('owner', owner)}/{_segment('repo', repo)}/pulls/{int(number)}",
    )
    if not isinstance(data, dict):
        raise ForgeError(status, "pull state response is not an object")
    head = data.get("head")
    head = head if isinstance(head, dict) else {}
    return {
        "state": data.get("state"),
        "merged": bool(data.get("merged")),
        "merge_commit_sha": data.get("merge_commit_sha"),
        "head": head.get("sha"),
    }


def list_open_pulls(
    config: ForgeConfig,
    owner: str,
    repo: str,
    page: int = 1,
    limit: int = 50,
) -> list:
    """List open pull requests for ``owner/repo``, page by page."""
    _status, data = get(
        config,
        f"/api/v1/repos/{_segment('owner', owner)}/{_segment('repo', repo)}"
        f"/pulls?state=open&limit={int(limit)}&page={int(page)}",
    )
    if not isinstance(data, list):
        return []
    return data
