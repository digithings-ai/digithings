"""Alpine leaf 2: the vault/quant MCP images must install from wheels only.

Per the 2026-12-01 Alpine migration plan §4, every migrated image has to fail
its *build* when a dependency falls back to a source distribution — a musl
image ships no compiler, so an sdist that resolves today either fails late
with an opaque ``gcc: not found`` or silently pulls build tooling into the
layer. ``uv pip install --no-build`` (or the equivalent ``--only-binary``)
turns that into an explicit resolve-time error, and the 2026-12-01 probes in
plan §7 show these three dep sets are wheel-clean on linux/amd64 and
linux/arm64 musl, so the flag costs nothing.

Scope is leaf 2's images (digivault, digivault-mcp, digiquant-mcp); leaf 3/4
add their own sets rather than widening this one, so a failure names the image
that actually regressed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Leaf 2 images: digivault (HTTP), digivault-mcp and digiquant-mcp (MCP).
LEAF2_IMAGES = {
    "digivault": "digivault/Dockerfile",
    "digivault-mcp": "digivault/Dockerfile.mcp",
    "digiquant-mcp": "digiquant/Dockerfile.mcp",
}

UV_INSTALL_RE = re.compile(r"\buv\s+pip\s+install\b")
#: A wheel-only flag, as a standalone token. ``--no-build-isolation`` only
#: stops uv isolating the build backend, so the lookahead keeps it out.
WHEEL_ONLY_RE = re.compile(r"--no-build(?!-isolation)|--only-binary(?:=|\s)")


def directives(rel: str) -> list[str]:
    """A Dockerfile's lines with whole-line comments dropped.

    Comments are excluded because all three files explain in prose why
    ``uv sync --frozen`` is not used; matching that prose would invent steps.
    """
    lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
    return [line for line in lines if not line.lstrip().startswith("#")]


@pytest.mark.parametrize("name,rel", sorted(LEAF2_IMAGES.items()))
def test_every_uv_install_is_wheel_only(name: str, rel: str) -> None:
    lines = [line for line in directives(rel) if UV_INSTALL_RE.search(line)]
    assert lines, f"{rel} has no uv pip install step; this guard would be vacuous"
    for line in lines:
        assert WHEEL_ONLY_RE.search(line), (
            f"{rel} installs without a wheel-only guard: {line.strip()}. Add "
            "--no-build (or --only-binary :all:) so a dependency without a "
            "musllinux wheel fails the build instead of needing a compiler."
        )


@pytest.mark.parametrize("name,rel", sorted(LEAF2_IMAGES.items()))
def test_migrated_image_keeps_the_musl_conventions(name: str, rel: str) -> None:
    """Digest-pinned Alpine, apk ``--no-cache``, CA certs with curl, explicit locale.

    Review finding F4 on leaf 1 noted the unit lane would stay green if a future
    edit dropped ``--no-cache``, deleted the ``ca-certificates`` that the compose
    healthchecks need to curl over TLS, or removed ``LANG=C.UTF-8``. Asserted for
    the leaf-2 images rather than retro-fitted to all six.
    """
    lines = directives(rel)
    text = "\n".join(lines)
    apk_lines = [line for line in lines if re.search(r"\bapk\s+add\b", line)]

    assert "python:3.12-alpine@sha256:" in text, f"{rel} is not the pinned Alpine base"
    assert "LANG=C.UTF-8" in text, f"{rel} must set LANG=C.UTF-8 for musl"
    for line in apk_lines:
        assert "--no-cache" in line, f"{rel} installs apk packages without --no-cache"
        if re.search(r"\bcurl\b", line):
            assert "ca-certificates" in line, (
                f"{rel} installs curl without ca-certificates: {line.strip()}"
            )
