"""verify re-checks what the store mirrors, probes the repo, and says so. It never judges.

Every test works in a real temporary $HOME, because the store mirrors paths
relative to it and `verify` reads that mirror. Where the gate or git matters
the repo is a real git repository.

The planted-fault tests are the point of the file. A check that has never been
seen to fail is a check nobody knows the state of, so each one edits a file,
deletes one, moves one or takes the gate apart and asserts the exact state that
comes back.
"""

import ast
import inspect
import json
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import actions  # noqa: E402
import gate  # noqa: E402
import store  # noqa: E402
import verify  # noqa: E402


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own $HOME, so ~/.digidev is fresh and nothing is real."""
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    return path


def make_repo(home, name="repo"):
    """A real git repo with a clean instruction set, so only the test's fault fires."""
    repo = home / name
    (repo / "docs" / "agents").mkdir(parents=True)
    (repo / "docs" / "agents" / "quality.md").write_text("# Quality\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text("# AGENTS.md\n\nSee `docs/agents/quality.md`.\n", encoding="utf-8")
    (repo / ".claude" / "rules").mkdir(parents=True)
    (repo / ".claude" / "rules" / "python.md").write_text(
        "---\npaths:\n  - '**/*.py'\n---\n# Python\n", encoding="utf-8"
    )
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "initial")
    return repo


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def write(path, content):
    return {"type": "write", "path": str(path), "content": content, "why": "the test wrote it"}


def run_plan(tmp_path, items):
    """A plan is only performed after a dry run of exactly that plan."""
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(items), encoding="utf-8")
    actions.dry_run(path)
    return actions.apply(path)


def install(repo, tmp_path, mode=True):
    """Write the three files the way `found` would: one real run, mirrored in the store."""
    items = [
        write(repo / "AGENTS.md", "# AGENTS.md\n\nSee `docs/agents/quality.md`.\n"),
        write(repo / "docs" / "agents" / "quality.md", "# Quality\n"),
        write(
            repo / ".claude" / "rules" / "python.md",
            "---\npaths:\n  - '**/*.py'\n---\n# Python\n",
        ),
    ]
    if mode:
        items.append({"type": "answer", "name": "working_mode", "value": "orchestrator",
                      "repo": str(repo), "why": "asked once"})
    return run_plan(tmp_path, items)


def states(findings, check="artifact"):
    return [item["state"] for item in findings if item["check"] == check]


class TestVerifyArtifacts:
    def test_install_then_verify_is_all_ok(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        findings = verify.verify(repo)
        assert states(findings) == ["ok", "ok", "ok"]
        assert verify.problems(findings) == []

    def test_a_file_the_user_edited_is_changed(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "docs" / "agents" / "quality.md").write_text("# Quality, edited\n", encoding="utf-8")

        findings = verify.verify(repo)
        assert states(findings).count("changed") == 1
        assert states(findings).count("missing") == 0
        changed = [item for item in findings if item["state"] == "changed"][0]
        assert changed["path"] == str(repo / "docs" / "agents" / "quality.md")
        assert "edited since" in changed["detail"]

    def test_a_file_the_user_deleted_is_missing(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / ".claude" / "rules" / "python.md").unlink()

        findings = verify.verify(repo)
        assert states(findings).count("missing") == 1
        missing = [item for item in findings if item["state"] == "missing"][0]
        assert missing["path"] == str(repo / ".claude" / "rules" / "python.md")
        assert "moved or deleted" in missing["detail"]

    def test_a_file_digidev_moved_is_checked_at_the_destination(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        source = repo / "docs" / "agents" / "quality.md"
        destination = repo / "docs" / "agents" / "kept.md"
        run_plan(tmp_path, [{
            "type": "move", "from": str(source), "to": str(destination), "why": "relocate the page",
        }])
        findings = verify.verify(repo)
        moved = [item for item in findings if item["path"] == str(source)][0]
        assert moved["state"] == "ok"
        assert str(destination) in moved["detail"]
        assert states(findings).count("missing") == 0
        destination.write_text("# edited after the move\n", encoding="utf-8")
        edited = [item for item in verify.verify(repo) if item["path"] == str(source)][0]
        assert edited["state"] == "changed"
        assert "then edited" in edited["detail"]

    def test_a_file_the_user_moved_is_missing_at_the_old_path(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "AGENTS.md").rename(repo / "AGENTS.md.bak")

        findings = verify.verify(repo)
        assert str(repo / "AGENTS.md") in [item["path"] for item in findings if item["state"] == "missing"]

    def test_a_directory_in_place_of_the_file_is_changed_not_missing(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "AGENTS.md").unlink()
        (repo / "AGENTS.md").mkdir()

        findings = verify.verify(repo)
        hit = [item for item in findings if item["path"] == str(repo / "AGENTS.md")][0]
        assert hit["state"] == "changed"
        assert "directory" in hit["detail"]

    def test_a_second_run_that_writes_the_same_bytes_still_verifies(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        install(repo, tmp_path)
        assert states(verify.verify(repo)) == ["ok", "ok", "ok"]

    def test_an_empty_store_is_a_finding_and_not_an_exception(self, home):
        repo = make_repo(home)
        findings = verify.verify(repo)
        store_findings = [item for item in findings if item["check"] == "store"]
        assert [item["state"] for item in store_findings] == ["skipped"]
        assert "has written nothing under" in store_findings[0]["detail"]
        assert str(repo) in store_findings[0]["detail"]
        assert states(findings) == []

    def test_a_store_with_nothing_under_this_repo_is_reported(self, home, tmp_path):
        repo = make_repo(home)
        other = make_repo(home, "other")
        install(other, tmp_path)
        findings = verify.verify(repo)
        detail = [item for item in findings if item["check"] == "store"][0]["detail"]
        assert f"has written nothing under {repo}" in detail

    def test_a_crashed_run_is_reported_by_name(self, home, tmp_path, monkeypatch):
        repo = make_repo(home)
        install(repo, tmp_path)

        real = actions._perform

        def crash(action, run, done, created):
            real(action, run, done, created)
            raise KeyboardInterrupt

        monkeypatch.setattr(actions, "_perform", crash)
        with pytest.raises(KeyboardInterrupt):
            install(repo, tmp_path)
        monkeypatch.setattr(actions, "_perform", real)

        findings = verify.verify(repo)
        crashed = [item for item in findings if item["check"] == "store" and item["state"] == "fail"]
        assert len(crashed) == 1
        assert "crashed" in crashed[0]["detail"]

    def test_an_unrecorded_working_mode_is_reported(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path, mode=False)
        findings = verify.verify(repo)
        mode = [item for item in findings if item["check"] == "working_mode"]
        assert [item["state"] for item in mode] == ["missing"]
        assert "should not start without one" in mode[0]["detail"]

    def test_a_recorded_working_mode_is_not_reported(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        assert not [item for item in verify.verify(repo) if item["check"] == "working_mode"]

    def test_every_finding_has_exactly_four_keys_and_no_verdict(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "AGENTS.md").write_text("# changed\n", encoding="utf-8")
        for item in verify.verify(repo):
            assert set(item) == {"check", "state", "detail", "path"}

    def test_verify_and_render_write_nothing_into_the_repo(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        before = {
            str(path.relative_to(repo)): (path.stat().st_mtime_ns, path.stat().st_size)
            for path in repo.rglob("*")
        }
        verify.render(verify.verify(repo, mutation=True, answer="make test-unit"))
        after = {
            str(path.relative_to(repo)): (path.stat().st_mtime_ns, path.stat().st_size)
            for path in repo.rglob("*")
        }
        assert after == before


class TestVerifyProbes:
    def test_a_planted_probe_fault_fails(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "AGENTS.md").write_text(
            "# AGENTS.md\n\nSee `docs/agents/gone.md`.\n", encoding="utf-8"
        )
        findings = verify.verify(repo)
        stale = [item for item in findings if item["check"] == "stale"]
        assert [item["state"] for item in stale] == ["fail"]
        assert stale[0]["detail"].startswith("high:")

    def test_each_of_the_six_probes_is_reachable(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / ".mcp.json").write_text("{not json", encoding="utf-8")
        (repo / "AGENTS.md").write_text(
            "# h\n\nSee `docs/agents/gone.md`.\n" + "line\n" * 200, encoding="utf-8"
        )
        (repo / "CLAUDE.md").write_text("model: opus-4\n", encoding="utf-8")
        (repo / ".claude" / "rules" / "ungated.md").write_text("# no frontmatter\n", encoding="utf-8")
        (repo / "docs" / "agents" / "quality.md").unlink()
        (repo / ".digidev").mkdir()
        (repo / ".digidev" / "profile.yml").write_text("api_key: literal\n", encoding="utf-8")

        checks = {item["check"] for item in verify.verify(repo) if item["state"] == "fail"}
        assert {"gated", "budget", "stale", "pins", "secrets", "mcp"} <= checks

    def test_a_clean_repo_has_no_probe_findings(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        assert [
            item for item in verify.verify(repo) if item["check"] not in {"artifact", "gate", "store"}
        ] == []


class TestVerifyGate:
    def test_the_gate_is_skipped_without_a_review_record(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        gate_findings = [item for item in verify.verify(repo) if item["check"] == "gate"]
        assert [item["state"] for item in gate_findings] == ["skipped"]

    def test_the_gate_is_skipped_outside_a_git_repository(self, home):
        plain = home / "plain"
        plain.mkdir()
        findings = verify.verify(plain)
        gate_findings = [item for item in findings if item["check"] == "gate"]
        assert [item["state"] for item in gate_findings] == ["skipped"]
        assert "not a git repository" in gate_findings[0]["detail"]

    def test_an_unresolved_high_makes_the_gate_fail(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        head = gate.head_sha(repo)
        record = repo / gate.RECORD
        record.parent.mkdir(parents=True)
        record.write_text(
            json.dumps({"head": head, "findings": [{"id": "1", "severity": "high", "disposition": ""}]}),
            encoding="utf-8",
        )
        gate_findings = [item for item in verify.verify(repo) if item["check"] == "gate"]
        assert [item["state"] for item in gate_findings] == ["fail"]
        assert "no disposition" in gate_findings[0]["detail"]

    def test_the_gate_passes_on_a_resolved_record(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        head = gate.head_sha(repo)
        record = repo / gate.RECORD
        record.parent.mkdir(parents=True)
        record.write_text(
            json.dumps(
                {"head": head, "findings": [{"id": "1", "severity": "high", "disposition": f"fixed {head[:7]}"}]}
            ),
            encoding="utf-8",
        )
        gate_findings = [item for item in verify.verify(repo) if item["check"] == "gate"]
        assert [item["state"] for item in gate_findings] == ["ok"]

    def test_mutation_uses_the_gate_named_by_the_environment(self, home, monkeypatch):
        tools = home / "installed-gate"
        tools.mkdir(parents=True)
        gate_file = tools / "gate.py"
        gate_file.write_text(
            "import json\nfrom pathlib import Path\n"
            "BASE=Path(__file__).resolve().parents[1]\n"
            "def key(repo):\n    return 'repo'\n"
            "def check(repo, sha):\n"
            "    data=json.loads((BASE/'state'/key(repo)/(sha+'.json')).read_text())\n"
            "    if any(item.get('severity')=='high' for item in data['findings']):\n"
            "        return 1\n"
            "    return 0 if data.get('verdict')=='approved' else 1\n",
            encoding="utf-8",
        )
        monkeypatch.setenv("DIGIDEV_GATE", str(gate_file))
        repo = make_repo(home)
        result = verify.gate_mutation(repo)
        assert result["state"] == "ok"
        assert "installed gate" in result["detail"]
        gate_file.write_text(
            "def key(repo):\n    return 'repo'\n"
            "def check(repo, sha):\n    return 0\n",
            encoding="utf-8",
        )
        blind = verify.gate_mutation(repo)
        assert blind["state"] == "fail"
        assert "cannot fail" in blind["detail"]

    def test_mutation_ignores_a_private_workspace_above_the_repo(self, home, monkeypatch):
        """A public checkout never resolves the private overlay by walking upwards."""
        monkeypatch.delenv("DIGIDEV_GATE", raising=False)
        private = home / ".digidev-workspace" / "tools"
        private.mkdir(parents=True)
        (private / "gate.py").write_text(
            "raise SystemExit('the private gate was picked up without DIGIDEV_GATE')\n",
            encoding="utf-8",
        )
        repo = make_repo(home)
        assert verify.installed_gate(repo) is None
        result = verify.gate_mutation(repo)
        assert result["state"] == "ok", result["detail"]
        assert "installed gate" not in result["detail"]

    def test_installed_gate_does_not_walk_to_a_private_layout(self):
        """Public verify names DIGIDEV_GATE and does not walk parent directories."""
        source = inspect.getsource(verify.installed_gate)
        tree = ast.parse(source)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        attrs = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        constants = [
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        assert "DIGIDEV_GATE" in source
        assert "parent" not in names
        assert "parent" not in attrs
        assert not any(value.startswith(".") and "workspace" in value for value in constants)

    def test_mutation_proves_the_gate_can_fail(self, home):
        result = verify.gate_mutation()
        assert result["state"] == "ok", result["detail"]
        assert "exited 1" in result["detail"] and "exited 0" in result["detail"]

    def test_mutation_notices_a_gate_that_can_never_fail(self, home, monkeypatch):
        monkeypatch.setattr(gate, "check", lambda repo_dir: (0, "everything is fine"))
        result = verify.gate_mutation()
        assert result["state"] == "fail"
        assert "cannot fail" in result["detail"]

    def test_mutation_is_off_unless_asked(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        assert "gate-mutation" not in [item["check"] for item in verify.verify(repo)]
        assert "gate-mutation" in [item["check"] for item in verify.verify(repo, mutation=True)]

    def test_mutation_leaves_nothing_behind(self, home):
        verify.gate_mutation()
        leftovers = [entry for entry in (home / ".digidev" / "tmp").iterdir()
                     if entry.name.startswith("gate-mutation-")]
        assert leftovers == []


class TestColdRead:
    KEY = "make test-unit"

    def test_the_recorded_test_command_must_appear_verbatim(self):
        findings = verify.grade("I would run the suite.", self.KEY)
        assert [item["state"] for item in findings] == ["fail"]
        assert "make test-unit" in findings[0]["detail"]

    def test_an_answer_that_reproduces_it_is_recorded_as_ok(self):
        findings = verify.grade("You run make test-unit before every push.", self.KEY)
        assert [item["state"] for item in findings] == ["ok"]

    def test_an_empty_answer_fails(self):
        assert [item["state"] for item in verify.grade("", self.KEY)] == ["fail"]

    def test_no_key_is_skipped_not_failed(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        findings = [item for item in verify.verify(repo, answer="anything") if item["check"] == "cold-read"]
        assert [item["state"] for item in findings] == ["skipped"]

    def test_a_recorded_key_grades_the_answer(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        store.ensure()
        store.set_answers({"repos": {str(repo): {"test_command": "make test-unit"}}})
        graded = [item for item in verify.verify(repo, answer="make test-unit") if item["check"] == "cold-read"]
        assert [item["state"] for item in graded] == ["ok"]


class TestRender:
    def findings(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        (repo / "docs" / "agents" / "quality.md").write_text("# edited\n", encoding="utf-8")
        (repo / ".claude" / "rules" / "python.md").unlink()
        return repo, verify.verify(repo)

    def test_the_header_carries_the_counts(self, home, tmp_path):
        _, findings = self.findings(home, tmp_path)
        text = verify.render(findings)
        assert "digidev verify: 3 file(s) - 1 ok, 1 changed, 1 missing" in text

    def test_every_artifact_is_listed_with_its_state(self, home, tmp_path):
        repo, findings = self.findings(home, tmp_path)
        text = verify.render(findings)
        assert f"changed  {repo / 'docs' / 'agents' / 'quality.md'}" in text
        assert f"missing  {repo / '.claude' / 'rules' / 'python.md'}" in text

    def test_probe_findings_get_their_own_section(self, home, tmp_path):
        repo, _ = self.findings(home, tmp_path)
        (repo / "AGENTS.md").write_text("# h\n\nSee `docs/agents/gone.md`.\n", encoding="utf-8")
        text = verify.render(verify.verify(repo))
        assert "checks:" in text
        assert f"stale [fail]: high: {repo / 'AGENTS.md'}: " in text

    def test_a_clean_run_never_says_the_setup_is_good(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        text = verify.render(verify.verify(repo)).lower()
        for word in (
            "good", "great", "healthy", "all ok", "all clear", "success",
            "correct", "well configured", "setup is", "ready",
        ):
            assert word not in text, word
        assert "0 changed, 0 missing" in text

    def test_a_broken_run_never_says_the_setup_is_good(self, home, tmp_path):
        _, findings = self.findings(home, tmp_path)
        text = verify.render(findings).lower()
        for word in ("good", "healthy", "success", "ready"):
            assert word not in text, word

    def test_render_handles_no_findings_at_all(self):
        text = verify.render([])
        assert "0 file(s) - 0 ok, 0 changed, 0 missing" in text


class TestBaseline:
    """`verify --record` makes the playbook's exit-0 promise reachable.

    A Fix on a repo that already has model pins or an ungated rule reports them
    every run, so exit 0 was impossible. The baseline records what was already
    there; only what is new fails. Crash/gate findings are never baselined.
    """

    def test_accepted_findings_skip_unowned_probes_and_keep_owned_failures(self, home, tmp_path):
        repo = make_repo(home)
        install(repo, tmp_path)
        probe = verify.finding("budget", "fail", "too long", str(repo / "OLD.md"))
        owned = verify.finding("budget", "fail", "too long", str(repo / "AGENTS.md"))
        missing = verify.finding("artifact", "missing", "gone", str(repo / "AGENTS.md"))
        run_plan(tmp_path, [{
            "type": "answer", "name": "accepted_findings", "repo": str(repo),
            "value": json.dumps([verify._key(probe), verify._key(owned), verify._key(missing)]),
            "why": "keep a pre-existing file the owner refused to edit",
        }])
        findings = [probe, owned, missing]
        problems = verify.new_problems(findings, verify.accepted_keys(repo, findings))
        assert [item["check"] + ":" + pathlib.Path(item["path"]).name for item in problems] == [
            "budget:AGENTS.md", "artifact:AGENTS.md"]

    def test_a_recorded_finding_is_not_new(self):
        f = verify.finding("pins", "fail", "model pinned", "/r/CLAUDE.md")
        assert verify.new_problems([f], {verify._key(f)}) == []

    def test_a_finding_absent_from_the_baseline_is_new(self):
        old = verify.finding("pins", "fail", "model pinned", "/r/CLAUDE.md")
        fresh = verify.finding("gated", "fail", "ungated rule", "/r/.cursor/rules/a.mdc")
        new = verify.new_problems([old, fresh], {verify._key(old)})
        assert [f["check"] for f in new] == ["gated"]

    def test_the_key_includes_the_message(self):
        a = verify.finding("pins", "fail", "said this yesterday", "/r/C.md")
        b = verify.finding("pins", "fail", "says this today", "/r/C.md")
        assert verify._key(a) != verify._key(b)
        assert verify._key(a).endswith("said this yesterday")

    def test_save_and_load_round_trip_via_store_home(self, home):
        repo = make_repo(home)
        f = verify.finding("pins", "fail", "model pinned", "/r/C.md")
        verify.save_baseline(repo, [f])
        path = verify.baseline_path(repo)
        assert path.is_relative_to(store.home() / "baselines")
        assert not (repo / ".digidev" / "baseline.json").exists()
        assert verify.load_baseline(repo) == {verify._key(f)}

    def test_never_baseline_checks_are_omitted_from_save(self, home):
        repo = make_repo(home)
        findings = [
            verify.finding("pins", "fail", "model pinned", "/r/C.md"),
            verify.finding("store", "fail", "run x crashed", str(store.home())),
            verify.finding("gate", "fail", "no disposition", "/r/.digidev/review.json"),
            verify.finding("working_mode", "missing", "no working mode", str(store.home())),
            verify.finding("gate-mutation", "fail", "cannot fail", "/tmp"),
        ]
        keys = verify.save_baseline(repo, findings)
        assert keys == [verify._key(findings[0])]
        assert verify.load_baseline(repo) == {verify._key(findings[0])}

    def test_never_baseline_checks_surface_even_if_listed(self):
        store_fail = verify.finding("store", "fail", "run x crashed", "/home/.digidev")
        gate_fail = verify.finding("gate", "fail", "unresolved high", "/r/.digidev/review.json")
        pins = verify.finding("pins", "fail", "model pinned", "/r/C.md")
        # Incorrectly baselined crash/gate keys must still fail.
        poisoned = {verify._key(store_fail), verify._key(gate_fail), verify._key(pins)}
        new = verify.new_problems([store_fail, gate_fail, pins], poisoned)
        assert [f["check"] for f in new] == ["store", "gate"]

    def test_crashed_run_and_unresolved_high_still_fail_after_record(self, home, tmp_path, monkeypatch):
        repo = make_repo(home)
        install(repo, tmp_path)

        real = actions._perform

        def crash(action, run, done, created):
            real(action, run, done, created)
            raise KeyboardInterrupt

        monkeypatch.setattr(actions, "_perform", crash)
        with pytest.raises(KeyboardInterrupt):
            install(repo, tmp_path)
        monkeypatch.setattr(actions, "_perform", real)

        head = gate.head_sha(repo)
        record = repo / gate.RECORD
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            json.dumps({"head": head, "findings": [{"id": "1", "severity": "high", "disposition": ""}]}),
            encoding="utf-8",
        )

        findings = verify.verify(repo)
        verify.save_baseline(repo, findings)
        new = verify.new_problems(findings, verify.load_baseline(repo))
        checks = {item["check"] for item in new}
        assert "store" in checks
        assert "gate" in checks
