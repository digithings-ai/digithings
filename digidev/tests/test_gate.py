"""The review gate is an exit code, so every test runs it as a process.

Nothing here imports the module. It is copied into other repositories and run
with whatever Python is on the machine, so the only honest way to test it is the
way a required check runs it: a subprocess against a real git repository.
"""

import json
import pathlib
import subprocess
import sys

GATE = pathlib.Path(__file__).resolve().parents[1] / "lib" / "gate.py"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=60
    )


def make_repo(tmp_path, name="r"):
    repo = tmp_path / name
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "-c", "user.email=a@b.c", "-c", "user.name=a",
        "commit", "-q", "--allow-empty", "-m", "x")
    return repo


def head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.strip()


def record_path(repo):
    return repo / ".agent-tmp" / "digidev" / "review.json"


def write_record(repo, findings, head_sha=None):
    path = record_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {"head": head(repo) if head_sha is None else head_sha, "findings": findings}
        ),
        encoding="utf-8",
    )


def gate(repo):
    return subprocess.run(
        [sys.executable, str(GATE), str(repo)], capture_output=True, text=True, timeout=60
    )


class TestFails:
    def test_no_record(self, tmp_path):
        result = gate(make_repo(tmp_path))
        assert result.returncode == 1
        assert "no review record" in result.stderr

    def test_record_for_a_different_head(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "1", "severity": "low", "disposition": "not-applicable"}],
                     head_sha="0" * 40)
        result = gate(repo)
        assert result.returncode == 1
        assert "HEAD is" in result.stderr

    def test_record_with_no_head(self, tmp_path):
        repo = make_repo(tmp_path)
        path = record_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"findings": []}), encoding="utf-8")
        result = gate(repo)
        assert result.returncode == 1
        assert "unknown revision" in result.stderr

    def test_not_a_git_repository(self, tmp_path):
        repo = tmp_path / "plain"
        repo.mkdir()
        path = record_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"head": "abc", "findings": []}), encoding="utf-8")
        result = gate(repo)
        assert result.returncode == 1
        assert "cannot determine HEAD" in result.stderr

    def test_blocker_with_wont_fix(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "1", "severity": "blocker", "disposition": "wont-fix"}])
        result = gate(repo)
        assert result.returncode == 1
        assert "must be 'fixed <sha>'" in result.stderr

    def test_high_with_deferred(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "2", "severity": "high", "disposition": "deferred #12"}])
        assert gate(repo).returncode == 1

    def test_high_with_no_disposition(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "3", "severity": "high", "disposition": "  "}])
        result = gate(repo)
        assert result.returncode == 1
        assert "no disposition" in result.stderr

    def test_low_with_no_disposition(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "4", "severity": "low", "disposition": ""}])
        result = gate(repo)
        assert result.returncode == 1
        assert "no disposition" in result.stderr

    def test_nit_without_a_disposition(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "5", "severity": "nit"}])
        assert gate(repo).returncode == 1

    def test_unknown_severity(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "6", "severity": "catastrophic", "disposition": "fixed abc"}])
        result = gate(repo)
        assert result.returncode == 1
        assert "unknown severity" in result.stderr

    def test_severity_is_case_and_space_insensitive(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [{"id": "7", "severity": " HIGH ", "disposition": "fixed deadbee"}])
        assert gate(repo).returncode == 0

    def test_malformed_json(self, tmp_path):
        repo = make_repo(tmp_path)
        path = record_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        result = gate(repo)
        assert result.returncode == 1
        assert "not valid JSON" in result.stderr

    def test_no_findings_list(self, tmp_path):
        repo = make_repo(tmp_path)
        path = record_path(repo)
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"head": head(repo), "findings": {}}), encoding="utf-8")
        result = gate(repo)
        assert result.returncode == 1
        assert "no findings list" in result.stderr

    def test_one_unresolved_finding_fails_a_resolved_record(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(
            repo,
            [
                {"id": "1", "severity": "blocker", "disposition": "fixed deadbee"},
                {"id": "2", "severity": "high", "disposition": "fixed deadbee"},
                {"id": "3", "severity": "medium", "disposition": "wont-fix: cosmetic"},
                {"id": "4", "severity": "low", "disposition": "deferred #42"},
                {"id": "5", "severity": "nit", "disposition": "not-applicable"},
                {"id": "6", "severity": "medium", "disposition": ""},
            ],
        )
        assert gate(repo).returncode == 1


class TestPasses:
    def test_everything_resolved(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(
            repo,
            [
                {"id": "1", "severity": "blocker", "disposition": "fixed deadbee"},
                {"id": "2", "severity": "high", "disposition": "fixed deadbee"},
                {"id": "3", "severity": "medium", "disposition": "wont-fix: cosmetic"},
                {"id": "4", "severity": "low", "disposition": "deferred #42"},
                {"id": "5", "severity": "nit", "disposition": "not-applicable"},
            ],
        )
        result = gate(repo)
        assert result.returncode == 0, result.stderr
        assert "5 finding(s) resolved" in result.stdout

    def test_no_findings(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [])
        result = gate(repo)
        assert result.returncode == 0
        assert "0 finding(s) resolved" in result.stdout

    def test_defaults_to_the_current_directory(self, tmp_path):
        repo = make_repo(tmp_path)
        write_record(repo, [])
        result = subprocess.run(
            [sys.executable, str(GATE)], cwd=repo, capture_output=True, text=True, timeout=60
        )
        assert result.returncode == 0, result.stderr
