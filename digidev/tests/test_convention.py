"""The shipped file convention is generic and includes the sweeper rules."""

import re
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
CONVENTION = KIT / "CONVENTION.md"
PERSONAL = re.compile(r"/Users/|/home/|\$HOME/|~/Code|~/\.", re.I)
CAMEL_DIGI = re.compile(r"\bDigi[A-Z]")


def text():
    return CONVENTION.read_text(encoding="utf-8")


def test_convention_is_shipped():
    assert CONVENTION.is_file()


def test_convention_names_the_sweeper():
    body = text().lower()
    assert "## sweeper" in body
    assert "7 days" in body
    assert "quarantine" in body
    assert "human ok" in body or "human okay" in body or "explicit human" in body


def test_convention_stays_generic():
    body = text()
    assert not PERSONAL.search(body), PERSONAL.findall(body)
    assert not CAMEL_DIGI.search(body)
    assert "digi" in body.lower()


# Imperative delete verbs. Nouns such as "removal" stay allowed. The git
# subcommand is the tool's name, so the propose-only check ignores that one token.
IMPERATIVE_DELETE = re.compile(
    r"\b(?:delete|deletes|deleted|deleting|deletion|removed|removes|removing|purged|purges|purging)\b"
    r"|(?:^|\n)\s*(?:\d+\.\s*)?(?:remove|delete|purge)\b",
    re.I,
)


def test_owner_ok_leaves_a_dirty_worktree_in_place():
    section = text().lower().split("## 6.", 1)[1]
    assert "dirty or unpushed worktree stays in place" in section
    assert "a proposal is allowed only" not in section
    assert "may be carried out only for" in section


def test_convention_test_does_not_name_private_repos():
    source = Path(__file__).read_text(encoding="utf-8").lower()
    for name in ("per" + "sonal-ops", "nom" + "adis", "apo" + "llo", "ga" + "ia", "ze" + "us"):
        assert name not in source


def test_sweeper_is_propose_only():
    raw = text()
    stripped = raw.replace("`git worktree remove <path>`", "")
    lowered = stripped.lower()
    assert "proposes removal after 7 days (3 for tool-managed)" in lowered
    assert "explicit per-item ok from the project owner" in lowered
    assert "no force-push" in lowered
    assert "are removed" not in lowered
    assert "is removed" not in lowered
    assert "enforces retention" not in lowered
    assert "enforces these retention" not in lowered
    assert IMPERATIVE_DELETE.search(stripped) is None, IMPERATIVE_DELETE.findall(stripped)
