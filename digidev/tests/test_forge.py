"""Source-control facts: what is set up, read from git and the tree, never from the network."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import facts  # noqa: E402


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60)


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "-c", "user.email=a@b.c", "-c", "user.name=a", "commit", "-q", "--allow-empty", "-m", "x")
    return path


@pytest.mark.parametrize(
    "url, where",
    [
        ("git@github.com:me/x.git", "github.com"),
        ("https://github.com/me/x.git", "github.com"),
        ("https://gitlab.com/me/x.git", "gitlab.com"),
        ("http://localhost:3000/me/x.git", "local network"),
        ("ssh://git@192.168.1.20:2222/me/x.git", "local network"),
        ("https://forge.home.arpa/me/x.git", "local network"),
        ("git@nas:me/x.git", "local network"),
        ("https://git.example.org/me/x.git", "other host"),
        ("/srv/git/x.git", "local path"),
        ("file:///srv/git/x.git", "local path"),
        ("../x.git", "local path"),
    ],
)
def test_where_a_remote_lives(url, where):
    assert facts.where(url) == where


def test_local_only_repo_has_no_remotes(repo):
    data = facts._forge_repo(repo)
    assert data["git"] is True
    assert data["remotes"] == []
    assert data["branch"] == "main"


def test_remotes_are_listed_and_visibility_is_never_guessed(repo):
    git(repo, "remote", "add", "origin", "git@github.com:me/x.git")
    git(repo, "remote", "add", "local", "http://localhost:3000/me/x.git")
    rows = {row["name"]: row for row in facts._forge_repo(repo)["remotes"]}
    assert rows["origin"]["where"] == "github.com"
    assert rows["local"]["where"] == "local network"
    assert all(row["visibility"] is None for row in rows.values())


def test_a_token_in_a_remote_url_never_reaches_the_report(repo):
    git(repo, "remote", "add", "origin", "https://me:ghp_SECRET123@github.com/me/x.git")
    text = facts.to_json(facts.forge(repo))
    assert "ghp_SECRET123" not in text
    assert "github.com/me/x.git" in text


def test_templates_ci_and_gate_are_reported(repo):
    (repo / ".forgejo").mkdir()
    (repo / ".forgejo" / "PULL_REQUEST_TEMPLATE.md").write_text("x")
    (repo / ".github" / "workflows").mkdir(parents=True)
    (repo / ".digidev").mkdir()
    (repo / ".digidev" / "gate.py").write_text("x")
    (repo / "Makefile").write_text("review-gate:\n\tpython3 .digidev/gate.py\n")
    data = facts._forge_repo(repo)
    assert data["templates"] == [".forgejo/PULL_REQUEST_TEMPLATE.md"]
    assert data["ci"] == [".github/workflows"]
    assert data["review_gate"] == {"vendored": True, "make_target": True}


def test_a_directory_with_no_git_is_the_none_shape(tmp_path):
    (tmp_path / "plain").mkdir()
    data = facts._forge_repo(tmp_path / "plain")
    assert data["exists"] is True and data["git"] is False and data["remotes"] == []


def test_a_missing_directory_is_a_fact_not_a_crash(tmp_path):
    assert facts._forge_repo(tmp_path / "nope")["exists"] is False


def test_forge_writes_nothing(repo):
    before = sorted(str(p) for p in repo.rglob("*"))
    facts.forge(repo)
    assert sorted(str(p) for p in repo.rglob("*")) == before
