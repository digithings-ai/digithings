"""Tests for the survey: it reports facts and refuses to label.

Every test builds a real git repository in a temp directory. Nothing is mocked
except HOME, so the harness-memory lookup can be pointed at a fixture.
"""

import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import survey  # noqa: E402


def git(repo, *args):
    subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True, timeout=60
    )


def make_repo(path, remote=None, commit=True, dirty=False):
    path = pathlib.Path(path)
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    if commit:
        (path / "a.txt").write_text("a\n", encoding="utf-8")
        git(path, "add", "-A")
        git(path, "-c", "user.email=a@b.c", "-c", "user.name=a", "commit", "-qm", "init")
    if dirty:
        (path / "a.txt").write_text("changed\n", encoding="utf-8")
    if remote:
        git(path, "remote", "add", "origin", remote)
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    home_dir = tmp_path / "home"
    (home_dir / ".claude" / "projects").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home_dir))
    survey._claude_projects.cache_clear()
    yield home_dir
    survey._claude_projects.cache_clear()


class TestDiscovery:
    def test_finds_nested_repos(self, tmp_path, home):
        make_repo(tmp_path / "ws" / "one")
        make_repo(tmp_path / "ws" / "group" / "two")
        found = survey.find_repos(tmp_path / "ws")
        assert sorted(p.name for p in found) == ["one", "two"]

    def test_does_not_descend_into_a_repo(self, tmp_path, home):
        outer = make_repo(tmp_path / "ws" / "outer")
        make_repo(outer / "inner")
        found = survey.find_repos(tmp_path / "ws")
        assert [p.name for p in found] == ["outer"]

    def test_skips_node_modules(self, tmp_path, home):
        make_repo(tmp_path / "ws" / "app")
        make_repo(tmp_path / "ws" / "app" / "node_modules" / "dep")
        found = survey.find_repos(tmp_path / "ws")
        assert [p.name for p in found] == ["app"]


class TestFacts:
    def test_reports_branch_dirt_and_remote(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r", remote="https://example.test/x.git", dirty=True)
        data = survey.facts(repo)
        assert data["remote"] == "https://example.test/x.git"
        assert data["dirty_files"] == 1
        assert data["branch"] in ("main", "master")
        assert data["last_commit"]

    def test_reports_no_remote_as_empty_not_as_a_judgement(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r")
        assert survey.facts(repo)["remote"] == ""

    def test_sizes_are_off_by_default(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r")
        assert survey.facts(repo)["bytes"] == 0
        assert survey.facts(repo, sizes=True)["bytes"] > 0


class TestDependents:
    def test_finds_harness_memory_keyed_to_the_path(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r")
        key = str(repo.resolve()).replace("/", "-")
        (home / ".claude" / "projects" / key).mkdir()
        survey._claude_projects.cache_clear()
        deps = survey.path_dependents(repo)
        assert any(d["what"] == "claude project memory" for d in deps)

    def test_a_different_path_is_not_a_dependent(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r")
        (home / ".claude" / "projects" / "-some-other-project").mkdir()
        survey._claude_projects.cache_clear()
        assert survey.path_dependents(repo) == []


class TestDuplicates:
    def test_same_remote_is_reported_as_a_group(self, tmp_path, home):
        a = survey.facts(make_repo(tmp_path / "ws" / "a", remote="https://example.test/x.git"))
        b = survey.facts(make_repo(tmp_path / "ws" / "b", remote="https://example.test/x.git"))
        c = survey.facts(make_repo(tmp_path / "ws" / "c", remote="https://example.test/y.git"))
        groups = survey.duplicates([a, b, c])
        assert len(groups) == 1
        assert sorted(pathlib.Path(p).name for p in groups[0]["paths"]) == ["a", "b"]

    def test_distinct_remotes_are_not_grouped(self, tmp_path, home):
        a = survey.facts(make_repo(tmp_path / "ws" / "a", remote="https://example.test/x.git"))
        b = survey.facts(make_repo(tmp_path / "ws" / "b", remote="https://example.test/y.git"))
        assert survey.duplicates([a, b]) == []


class TestScratch:
    def test_finds_session_scratch(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "r")
        scratch = repo / ".agent-tmp"
        scratch.mkdir()
        (scratch / "plan.json").write_text("{}", encoding="utf-8")
        found = survey.junk(tmp_path / "ws")
        assert [pathlib.Path(item["path"]).name for item in found] == [".agent-tmp"]
        assert found[0]["files"] == 1

    def test_stays_within_the_depth_limit(self, tmp_path, home):
        deep = tmp_path / "ws" / "a" / "b" / "c" / "d" / "e" / ".agent-tmp"
        deep.mkdir(parents=True)
        assert survey.junk(tmp_path / "ws", max_depth=3) == []


class TestSurvey:
    def test_totals_match_the_repos_it_found(self, tmp_path, home):
        make_repo(tmp_path / "ws" / "a", dirty=True)
        make_repo(tmp_path / "ws" / "b")
        data = survey.survey(tmp_path / "ws")
        assert data["totals"]["repos"] == 2
        assert data["totals"]["dirty"] == 1
        assert data["totals"]["no_remote"] == 2

    def test_survey_changes_nothing(self, tmp_path, home):
        repo = make_repo(tmp_path / "ws" / "a")
        before = sorted(p.name for p in repo.iterdir())
        survey.survey(tmp_path / "ws")
        assert sorted(p.name for p in repo.iterdir()) == before


class TestSizeIsHonest:
    """Found on a real workspace: 187,259 files reported as 20,001."""

    def test_a_truncated_count_is_flagged(self, tmp_path):
        target = tmp_path / "scratch"
        target.mkdir()
        for i in range(10):
            (target / f"{i}.txt").write_text("x")

        total, files, truncated = survey._size(target, limit=5)

        assert truncated is True
        assert files > 5

    def test_a_complete_count_is_not_flagged(self, tmp_path):
        target = tmp_path / "scratch"
        target.mkdir()
        for i in range(10):
            (target / f"{i}.txt").write_text("x")

        total, files, truncated = survey._size(target)

        assert truncated is False
        assert files == 10
        assert total == 10
