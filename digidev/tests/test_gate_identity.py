"""The central review-record contract: identity first, then an exact commit.

The repo-local gate answers "was this checkout reviewed?". A workspace needs
"is this exact commit, in this exact repository, approved?" - which means a
canonical identity, a store keyed by it, and a record that names the head and
the tree. Every fact is injected; nothing here knows a host, an owner or a lane.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import gate  # noqa: E402

ORIGIN = "http://127.0.0.1:3000"


def git(path, *args):
    return subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "core.hooksPath=/var/empty",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


@pytest.fixture()
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "remote", "add", "origin", "http://localhost:3000/acme/widgets.git")
    (path / "a.txt").write_text("one\n")
    git(path, "add", "a.txt")
    git(path, "commit", "-q", "-m", "one")
    return path


@pytest.mark.parametrize(
    "url,expected",
    [
        ("http://localhost:3000/acme/widgets", "http://127.0.0.1:3000/acme/widgets"),
        ("http://127.0.0.1:3000/acme/widgets.git", "http://127.0.0.1:3000/acme/widgets"),
        ("http://192.168.1.241:3000/acme/widgets/", "http://127.0.0.1:3000/acme/widgets"),
        ("http://10.0.0.9:3000/acme/widgets", "http://127.0.0.1:3000/acme/widgets"),
        ("http://user:pass@localhost:3000/acme/widgets", "http://127.0.0.1:3000/acme/widgets"),
        ("https://forge.example.com/acme/widgets", "https://forge.example.com/acme/widgets"),
        ("", ""),
        ("not a url", ""),
    ],
)
def test_canonical_url_rewrites_every_local_name(url, expected):
    assert gate.canonical_url(url, ORIGIN) == expected


def test_identity_accepts_a_local_checkout(repo):
    assert gate.identity(repo, ORIGIN) == "http://127.0.0.1:3000/acme/widgets"


def test_identity_refuses_another_host(tmp_path):
    path = tmp_path / "elsewhere"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "remote", "add", "origin", "https://github.com/acme/widgets.git")
    with pytest.raises(ValueError):
        gate.identity(path, ORIGIN)


def test_identity_refuses_a_checkout_without_an_origin(tmp_path):
    path = tmp_path / "bare"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    with pytest.raises(ValueError):
        gate.identity(path, ORIGIN)


def test_record_file_is_keyed_by_identity_and_lowercased_sha(tmp_path):
    one = gate.record_file(tmp_path, "http://127.0.0.1:3000/acme/widgets", "ABC123")
    two = gate.record_file(tmp_path, "http://127.0.0.1:3000/acme/widgets", "abc123")
    other = gate.record_file(tmp_path, "http://127.0.0.1:3000/acme/other", "abc123")
    assert one == two
    assert one.parent != other.parent
    assert one.name == "abc123.json"
    assert len(one.parent.name) == 20


def record(**overrides):
    base = {
        "head": "a" * 40,
        "verdict": "approved",
        "reviewer": "someone",
        "tree": "b" * 40,
        "findings": [],
    }
    base.update(overrides)
    return base


def test_a_clean_approved_record_passes():
    code, message = gate.check_record(record(), "a" * 40, "b" * 40, True)
    assert code == 0, message


@pytest.mark.parametrize(
    "overrides,sha,tree,required",
    [
        ({"head": "c" * 40}, "a" * 40, "b" * 40, True),
        ({"verdict": "changes"}, "a" * 40, "b" * 40, True),
        ({"reviewer": "  "}, "a" * 40, "b" * 40, True),
        ({"tree": ""}, "a" * 40, "b" * 40, True),
        ({"tree": "d" * 40}, "a" * 40, "b" * 40, True),
        ({"findings": [{"id": 1, "severity": "urgent", "disposition": "fixed abc1234"}]},
         "a" * 40, "b" * 40, True),
        ({"findings": [{"id": 1, "severity": "low", "disposition": ""}]},
         "a" * 40, "b" * 40, True),
        ({"findings": [{"id": 1, "severity": "blocker", "disposition": "accepted"}]},
         "a" * 40, "b" * 40, True),
        ({"findings": [{"id": 1, "severity": "high", "disposition": "wont-fix"}]},
         "a" * 40, "b" * 40, True),
    ],
)
def test_every_violation_is_refused(overrides, sha, tree, required):
    assert gate.check_record(record(**overrides), sha, tree, required)[0] == 1


def test_acceptance_clears_medium_and_below_but_never_blocker_or_high():
    medium = record(findings=[{"id": 1, "severity": "medium", "disposition": "accepted"}])
    assert gate.check_record(medium, "a" * 40, "b" * 40, True)[0] == 0
    fixed = record(findings=[{"id": 1, "severity": "high", "disposition": "fixed abc1234"}])
    assert gate.check_record(fixed, "a" * 40, "b" * 40, True)[0] == 0


def test_check_identity_reads_the_central_store(repo, tmp_path):
    head = git(repo, "rev-parse", "HEAD")
    tree = git(repo, "rev-parse", "HEAD^{tree}")
    config = gate.GateConfig(canonical_origin=ORIGIN, state_root=tmp_path / "state")
    path = gate.record_file(config.state_root, gate.identity(repo, ORIGIN), head)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(record(head=head, tree=tree)))

    assert gate.check_identity(repo, head, config)[0] == 0

    path.write_text(json.dumps(record(head=head, tree=tree, verdict="changes")))
    assert gate.check_identity(repo, head, config)[0] == 1

    path.write_text(json.dumps(record(head=head, tree="f" * 40)))
    assert gate.check_identity(repo, head, config)[0] == 1


def test_check_identity_refuses_a_missing_record(repo, tmp_path):
    config = gate.GateConfig(canonical_origin=ORIGIN, state_root=tmp_path / "state")
    assert gate.check_identity(repo, git(repo, "rev-parse", "HEAD"), config)[0] == 1


def test_canonical_url_drops_userinfo_on_a_remote_host():
    assert (
        gate.canonical_url("https://user:pass@forge.example.com/acme/widgets.git", ORIGIN)
        == "https://forge.example.com/acme/widgets"
    )


def test_canonical_url_rewrites_onto_a_configured_origin_host():
    origin = "http://forge.example.com:3000"
    assert (
        gate.canonical_url("http://localhost:3000/acme/widgets", origin)
        == "http://forge.example.com:3000/acme/widgets"
    )


def test_identity_refuses_a_lookalike_host(tmp_path):
    path = tmp_path / "lookalike"
    path.mkdir()
    git(path, "init", "-q", "-b", "main")
    git(path, "remote", "add", "origin", "http://127.0.0.1:3000.evil.com/acme/widgets.git")
    with pytest.raises(ValueError):
        gate.identity(path, ORIGIN)


def test_a_record_without_a_tree_passes_when_no_tree_is_required():
    code, message = gate.check_record(record(tree=""), "a" * 40, "", False)
    assert code == 0, message


def test_a_required_tree_match_needs_a_supplied_tree():
    assert gate.check_record(record(), "a" * 40, "", True)[0] == 1


@pytest.mark.parametrize(
    "value",
    [
        ["not", "a", "dict"],
        "not a dict",
        42,
    ],
)
def test_a_record_that_is_not_an_object_is_refused(value):
    assert gate.check_record(value, "a" * 40, "b" * 40, True)[0] == 1


def test_a_finding_that_is_not_an_object_is_refused():
    failed = record(findings=["severity=low"])
    assert gate.check_record(failed, "a" * 40, "b" * 40, True)[0] == 1


@pytest.mark.parametrize(
    "overrides",
    [
        {"head": 123},
        {"reviewer": 123},
        {"tree": 123},
        {"findings": [{"id": 1, "severity": 123, "disposition": "fixed abc1234"}]},
        {"findings": [{"id": 1, "severity": "low", "disposition": 123}]},
    ],
)
def test_non_string_fields_are_refused(overrides):
    assert gate.check_record(record(**overrides), "a" * 40, "b" * 40, True)[0] == 1
