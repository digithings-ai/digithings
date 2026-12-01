"""Shipped service images must sit on digest-pinned Alpine bases (leaf chore/alpine-leaf1).

Per the 2026-12-01 Alpine migration plan, the images that are wheel-clean on
musl for both arm64 and amd64 (digibot, digikey, digitrace, digivault,
digivault-mcp, digiquant-mcp) move from ``python:3.12-slim`` to the digest-
pinned ``python:3.12-alpine``; the already-Alpine digichat stages get their
``node:22-alpine`` digest-pinned too. The holds (digigraph, digiquant service
+ sandbox, digisearch, digillm) must stay on glibc bases — nautilus-trader,
onnxruntime, chromadb, pyroscope-io 0.8.16 have no musllinux wheels and
digigraph's matplotlib 3.11.1 has none on aarch64.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Multi-arch manifest digest of python:3.12-alpine (captured 2026-12-01,
#: alpine-migration-plan §3; verified wheel-clean for the migrated dep sets).
PYTHON_ALPINE_PIN = (
    "python:3.12-alpine@sha256:"
    "c5ba3deef00c7758561a0f03c26f44f10589263d40e732b8748e0d1f38f6dd89"
)
#: Multi-arch manifest digest of node:22-alpine (same source, digichat stages).
NODE22_ALPINE_PIN = (
    "node:22-alpine@sha256:"
    "1314fb30ec37592d5845e5a160d522c0e680972aa534549940b8d73bde88481a"
)

#: Images migrated to the pinned Alpine base in this leaf.
MIGRATED_PY = {
    "digibot": "digibot/Dockerfile",
    "digikey": "digikey/Dockerfile",
    "digitrace": "digitrace/Dockerfile",
    "digivault": "digivault/Dockerfile",
    "digivault-mcp": "digivault/Dockerfile.mcp",
    "digiquant-mcp": "digiquant/Dockerfile.mcp",
}

#: Holds: must NOT move to Alpine in this leaf (no musllinux wheels for their
#: blocker deps, or not a shipped Debian-slim image at all).
HELD_GLIBC = {
    "digigraph": "digigraph/Dockerfile",
    "digiquant": "digiquant/Dockerfile",
    "digiquant-sandbox": "digiquant/Dockerfile.sandbox",
    "digisearch": "digisearch/Dockerfile",
    "digillm": "infra/docker/Dockerfile.digillm",
}

FROM_RE = re.compile(r"^FROM\s+(\S+)", re.MULTILINE)

#: A uv step that would populate uv's cache inside the image layer.
UV_INSTALL_RE = re.compile(r"\buv\s+(?:pip\s+install|pip\s+compile|sync)\b")
#: Image-wide switch: ``ENV UV_NO_CACHE=1`` disables the cache for every uv run.
UV_NO_CACHE_RE = re.compile(r"\bUV_NO_CACHE\s*=\s*(?:1|true)\b", re.IGNORECASE)
#: Per-command switch: a BuildKit cache mount keeps the cache out of the layer.
UV_CACHE_MOUNT_RE = re.compile(
    r"--mount=type=cache\b[^\n]*target=[^\s]*(?:\.cache/uv|\$\{?UV_CACHE_DIR)"
)


def froms(rel: str) -> list[str]:
    text = (REPO_ROOT / rel).read_text(encoding="utf-8")
    return FROM_RE.findall(text)


def directives(rel: str) -> list[str]:
    """A Dockerfile's lines with whole-line comments dropped.

    Comments are excluded because both MCP Dockerfiles explain in prose that
    ``uv sync --frozen`` is deliberately not used; matching that text would
    invent an install step that does not exist.
    """
    text = (REPO_ROOT / rel).read_text(encoding="utf-8")
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


@pytest.mark.parametrize("name,rel", sorted(MIGRATED_PY.items()))
def test_migrated_image_does_not_bake_the_uv_cache(name: str, rel: str) -> None:
    """No migrated image may leave ``/root/.cache/uv`` in its final layer.

    ``PIP_NO_CACHE_DIR`` governs pip only. Alpine leaf 1 left 97.4 MB (digikey)
    and 121.9 MB (digivault) of uv cache in the images because nothing turned
    the cache off (review finding F2), so each migrated Dockerfile must disable
    it image-wide, per command, or by mounting it outside the layer.
    """
    lines = directives(rel)
    installs = [line for line in lines if UV_INSTALL_RE.search(line)]
    assert installs, f"{rel} has no uv install step; this guard would be vacuous"
    if any(UV_NO_CACHE_RE.search(line) for line in lines):
        return
    for line in installs:
        assert "--no-cache" in line or UV_CACHE_MOUNT_RE.search(line), (
            f"{rel} installs with uv and keeps uv's cache in the image layer: "
            f"{line.strip()}. Set UV_NO_CACHE=1 in the ENV block, pass "
            "--no-cache, or mount --mount=type=cache,target=/root/.cache/uv. "
            "PIP_NO_CACHE_DIR does not govern uv."
        )


@pytest.mark.parametrize("name,rel", sorted(MIGRATED_PY.items()))
def test_migrated_image_is_digest_pinned_alpine(name: str, rel: str) -> None:
    bases = froms(rel)
    assert bases, f"{rel} has no FROM line"
    assert bases == [PYTHON_ALPINE_PIN] * len(bases), (
        f"{rel} must use exactly {PYTHON_ALPINE_PIN} in every stage, got {bases}"
    )


@pytest.mark.parametrize("name,rel", sorted(MIGRATED_PY.items()))
def test_migrated_image_has_no_apt(name: str, rel: str) -> None:
    text = (REPO_ROOT / rel).read_text(encoding="utf-8")
    assert "apt-get" not in text, f"{rel} still uses apt-get; Alpine needs apk"


def test_digichat_stages_are_digest_pinned_alpine() -> None:
    bases = froms("apps/digichat/Dockerfile")
    assert len(bases) == 3, f"expected deps/builder/runner stages, got {bases}"
    assert bases == [NODE22_ALPINE_PIN] * 3, (
        f"digichat stages must use exactly {NODE22_ALPINE_PIN}, got {bases}"
    )


@pytest.mark.parametrize("name,rel", sorted(HELD_GLIBC.items()))
def test_hold_stays_on_glibc(name: str, rel: str) -> None:
    bases = froms(rel)
    assert bases, f"{rel} has no FROM line"
    assert not any("alpine" in b.lower() for b in bases), (
        f"{rel} is a documented hold and must not move to Alpine, got {bases}"
    )
