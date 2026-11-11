"""Commit identity facts from a throwaway repo with a known history."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import facts  # noqa: E402


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


def commit(repo, message, name="Dev", email="dev@x.test"):
    git(repo, "-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "--allow-empty", "-m", message)


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q")
    commit(path, "one")
    commit(path, "two\n\nCo-authored-by: Agent A <a@agents.test>")
    commit(path, "three\n\nCo-authored-by: Agent A <a@agents.test>\nCo-authored-by: Agent B <b@agents.test>")
    commit(path, "four", name="Bot", email="bot@x.test")
    return path


def test_history_counts_authors_and_trailers(repo):
    hist = facts.identity(repo)["history"]
    assert hist["commits"] == 4
    assert hist["authors"] == {"Dev <dev@x.test>": 3, "Bot <bot@x.test>": 1}
    assert hist["co_authors"] == {"Agent A <a@agents.test>": 2, "Agent B <b@agents.test>": 1}
    assert hist["with_trailer"] == 2


def test_limit_bounds_the_walk(repo):
    assert facts.identity(repo, limit=2)["history"]["commits"] == 2


def test_repo_level_config_is_reported(repo):
    git(repo, "config", "user.name", "Local Name")
    assert facts.identity(repo)["config"]["local"]["name"] == "Local Name"


def test_harness_identity_overrides_are_reported(repo):
    (repo / ".claude").mkdir()
    (repo / ".claude" / "settings.json").write_text(json.dumps({"env": {"GIT_AUTHOR_NAME": "claude", "OTHER": "x"}}))
    assert facts.identity(repo)["overrides"] == [
        {"source": ".claude/settings.json", "key": "GIT_AUTHOR_NAME", "value": "claude"}
    ]


def test_not_a_repo_is_a_fact(tmp_path):
    (tmp_path / "plain").mkdir()
    assert facts.identity(tmp_path / "plain") == {"repo": str((tmp_path / "plain").resolve()), "exists": True, "git": False}


def test_an_empty_repo_has_no_history(tmp_path):
    path = tmp_path / "empty"
    path.mkdir()
    git(path, "init", "-q")
    assert facts.identity(path)["history"]["commits"] == 0


def test_identity_changes_no_config(repo):
    before = git(repo, "config", "--local", "--list").stdout
    facts.identity(repo)
    assert git(repo, "config", "--local", "--list").stdout == before
