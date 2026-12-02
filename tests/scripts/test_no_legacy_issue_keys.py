"""No legacy issue-key prefix in the tracked tree.

The repository used to carry one issue-key namespace, spelled with a product
prefix. That namespace was neutralised across code, docs, ADRs and
machine-readable config in one pass (#214) so that no tracked file names the
governing board's key format, and so the keys read the same everywhere.

This test is the standing check. It scans every tracked text file for the legacy
prefix and fails on any occurrence outside a short allowlist of lines that quote
an identifier the repository does not own:

- the names of private deploy files that are not in this repo
  (`infra/digichat-release/...`), quoted by two tests and one architecture note;
- the harness's own execution-workspace naming, which the harness emits and we
  do not rename, documented in ``BRANCHING.md`` and spelled out as a taxonomy arm
  in ``config/branch-taxonomy.json``, with its tests in
  ``tests/scripts/test_branch_taxonomy.py``;
- one measured branch name, cited as measured in
  ``docs/local-stack-ui-target-inventory.md``.

Rewriting those would point a test at a file that does not exist, or make a
document describe something other than what was measured. Everything else must
stay clean.

The pattern is written with character classes on purpose: a literal in this file
would be its own first violation.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATTERN = re.compile(r"(?<![A-Za-z])[Dd][Ii][Gg]-(?=\d)")
NEUTRAL = re.compile(r"(?<![A-Za-z])[Rr][Ee][Ff]-(?=\d)")

# (path relative to the repo root, regex matching an allowed line)
ALLOWED_LINES: tuple[tuple[str, str], ...] = (
    ("apps/digichat/src/lib/house-tenant-tools.test.ts", r"infra/digichat-release/[D]IG-"),
    ("apps/digichat/src/lib/mcp-surface.contract.test.ts", r"[D]IG-\d+-[a-z0-9-]*\.json"),
    ("digigraph/ARCHITECTURE.md", r"infra/digichat-release/[D]IG-"),
    ("BRANCHING.md", r"[D]IG-<n>-<slug>"),
    # The taxonomy arm those workspace branches match, plus the names its tests
    # must accept verbatim: renaming either would leave the arm untested.
    ("config/branch-taxonomy.json", r'"example": "[D]IG-\d+-'),
    ("tests/scripts/test_branch_taxonomy.py", r"[D]IG-\d+-"),
    ("docs/local-stack-ui-target-inventory.md", r"[D]IG-" + "2776-"),
)

SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", "dist", "build"}
# 4 MB: the four vendored OpenMono Nerd TTFs in packages/digifonts/fonts/openmono-nerd/ttf/
# are ~3.30–3.35 MB each (added in #531). Binary files are skipped on NUL check after stat.
MAX_BYTES = 4_000_000


def tracked_files() -> list[str]:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-z"],
            check=True,
            capture_output=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is unavailable; the tracked file list cannot be built")
    return [p for p in out.decode().split("\0") if p]


def allowed(path: str, line: str) -> bool:
    return any(
        path == allowed_path and re.search(rx, line)
        for allowed_path, rx in ALLOWED_LINES
    )


def scanned_paths() -> list[str]:
    """Tracked files the check is meant to cover."""
    return [
        rel
        for rel in tracked_files()
        if not any(part in SKIP_DIRS for part in Path(rel).parts)
    ]


def read_text(rel: str) -> str | None:
    full = ROOT / rel
    try:
        if full.stat().st_size > MAX_BYTES:
            return None
        data = full.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def oversized_files() -> list[tuple[int, str]]:
    """Tracked files the scan cap cannot cover, largest first.

    The cap keeps the scan fast; it must never become a place a legacy key can
    hide. ``test_no_tracked_file_exceeds_the_scan_cap`` asserts this is empty,
    so adding a file above the cap fails the check until the file is split or
    ``MAX_BYTES`` is raised in the same change.
    """
    found: list[tuple[int, str]] = []
    for rel in scanned_paths():
        try:
            size = (ROOT / rel).stat().st_size
        except OSError:
            continue
        if size > MAX_BYTES:
            found.append((size, rel))
    return sorted(found, reverse=True)


def violations() -> list[str]:
    found: list[str] = []
    for rel in scanned_paths():
        text = read_text(rel)
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if PATTERN.search(line) and not allowed(rel, line):
                found.append(f"{rel}:{number}: {line.strip()[:120]}")
    return found


def test_no_tracked_file_exceeds_the_scan_cap() -> None:
    """A file above the cap would leave the sweep without a result."""
    oversized = oversized_files()
    assert not oversized, (
        f"{len(oversized)} tracked file(s) are larger than the {MAX_BYTES:,}-byte "
        "scan cap, so the check cannot see inside them. Split the file, or raise "
        "MAX_BYTES in the same change that adds it and say why in the pull "
        "request — do not leave it uncovered:\n"
        + "\n".join(f"{size:>12,} bytes  {rel}" for size, rel in oversized)
    )


def test_no_legacy_issue_keys_outside_the_allowlist() -> None:
    found = violations()
    assert not found, (
        f"{len(found)} line(s) still carry the legacy issue-key prefix. "
        "Rename them to the neutral form, or add a justified allowlist entry in "
        "this test if the identifier belongs to something outside the repo:\n"
        + "\n".join(found)
    )


def test_the_allowlist_entries_still_match() -> None:
    """An allowlist entry that no longer matches would hide a real regression."""
    stale: list[str] = []
    for path, rx in ALLOWED_LINES:
        text = read_text(path)
        if text is None:
            stale.append(f"{path}: missing or unreadable")
        elif not any(re.search(rx, line) for line in text.splitlines()):
            stale.append(f"{path}: no line matches {rx!r}")
    assert not stale, "stale allowlist entries:\n" + "\n".join(stale)


def test_the_neutral_keys_replaced_them() -> None:
    """The sweep must have renamed, not deleted: these files carry neutral keys."""
    for rel in (
        "scripts/ci_paths.yaml",
        "scripts/vendor_content_allowlist.json",
        ".github/policy-checks.yml",
        "docs/agents/source-control.md",
    ):
        text = read_text(rel)
        assert text, f"{rel} is missing or empty"
        assert NEUTRAL.search(text), f"{rel} carries no neutral issue key"
