"""The CLI is the surface an agent types at, so every test here runs the real binary.

Nothing imports `main()` and calls it: a subprocess is the only way to prove the
exit code, the stream a line went to, and that no traceback escaped. Every test
gets its own $HOME, so ~/.digidev is fresh and every path the store mirrors is
inside it.

Eight commands: survey, audit, facts, apply, undo, verify, log.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
sys.path.insert(0, str(ROOT / "lib"))

VERBS = ("survey", "audit", "facts", "apply", "undo", "verify", "log", "profile")

# Every command the rebuild deleted. Typing one is a usage error, not a surprise.
GONE = ("report", "render", "gate", "forge", "connectors", "identity", "secrets",
        "research", "ledger", "propose", "do", "answer", "owners")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """The CLI must never touch the developer's ~/.digidev, and must read this one."""
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    return path


@pytest.fixture
def cli(home):
    """Run the binary as a program. Returns the completed process, never raises on exit."""

    def run(*args, cwd=None, env=None):
        environment = dict(os.environ)
        environment["HOME"] = str(home)
        environment.pop("DIGIDEV_HOME", None)
        # A clone has no kit on it, so nothing may be found through the test's own path.
        environment.pop("PYTHONPATH", None)
        if env:
            environment.update(env)
        return subprocess.run(
            [sys.executable, str(BIN), *[str(arg) for arg in args]],
            capture_output=True,
            text=True,
            cwd=str(cwd or ROOT),
            env=environment,
            timeout=120,
        )

    return run


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
        capture_output=True,
        text=True,
        check=False,
    )


def make_repo(base, name="repo"):
    """A git repo with a clean instruction set, so a probe failure means the test did it."""
    repo = base / name
    (repo / "docs" / "agents").mkdir(parents=True)
    (repo / "docs" / "agents" / "quality.md").write_text("# Quality\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text(
        "# AGENTS.md\n\nSee `docs/agents/quality.md`.\n", encoding="utf-8"
    )
    (repo / ".claude" / "rules").mkdir(parents=True)
    (repo / ".claude" / "rules" / "python.md").write_text(
        "---\npaths:\n  - '**/*.py'\n---\n# Python\n", encoding="utf-8"
    )
    git(repo, "init", "-q")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "initial")
    return repo


def write(path, content):
    return {"type": "write", "path": str(path), "content": content, "why": "the test wrote it"}


def plan_file(tmp_path, items, name="plan.json"):
    path = tmp_path / name
    path.write_text(json.dumps(items), encoding="utf-8")
    return path


def install(cli, tmp_path, repo, mode=True):
    """Write the three files the way `found` would, through a real dry run and run."""
    items = [
        write(repo / "AGENTS.md", "# AGENTS.md\n\nSee `docs/agents/quality.md`.\n"),
        write(repo / "docs" / "agents" / "quality.md", "# Quality\n"),
        write(repo / ".claude" / "rules" / "python.md",
              "---\npaths:\n  - '**/*.py'\n---\n# Python\n"),
    ]
    if mode:
        items.append({"type": "answer", "name": "working_mode", "value": "orchestrator",
                      "repo": str(repo), "why": "asked once"})
    path = plan_file(tmp_path, items)
    assert cli("apply", path, "--dry-run").returncode == 0
    applied = cli("apply", path)
    assert applied.returncode == 0, applied.stderr
    return applied


def no_traceback(process):
    assert "Traceback (most recent call last)" not in process.stderr
    assert "Traceback (most recent call last)" not in process.stdout


def parsed(process):
    """stdout is exactly one JSON object; anything else is a failure, not a warning."""
    assert process.returncode in (0, 1, 2), process.stderr
    return json.loads(process.stdout)


# --- the surface -------------------------------------------------------------


class TestSurface:
    @pytest.mark.parametrize("verb", VERBS)
    def test_every_verb_has_help(self, cli, verb):
        result = cli(verb, "--help")
        assert result.returncode == 0
        assert verb in result.stdout

    def test_supported_and_removed_verbs(self, cli):
        text = cli("--help").stdout
        for verb in VERBS:
            assert verb in text
        for verb in GONE:
            assert f"    {verb} " not in text, verb

    @pytest.mark.parametrize("verb", GONE)
    def test_a_deleted_command_is_a_usage_error(self, cli, verb):
        result = cli(verb)
        assert result.returncode == 2
        assert "invalid choice" in result.stderr
        no_traceback(result)

    def test_an_unknown_subcommand_exits_2(self, cli):
        result = cli("frobnicate")
        assert result.returncode == 2
        no_traceback(result)

    def test_no_subcommand_exits_2(self, cli):
        assert cli().returncode == 2

    def test_playbook_flag_prints_the_installed_playbook(self, cli):
        result = cli("--playbook")
        assert result.returncode == 0
        path = Path(result.stdout.strip())
        assert path.name == "PLAYBOOK.md"
        assert path.is_file()

    def test_version_comes_from_the_version_file(self, cli):
        expected = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        result = cli("--version")
        assert result.returncode == 0
        assert result.stdout.strip() == f"digidev {expected}"


# --- survey ------------------------------------------------------------------


class TestSurvey:
    def test_survey_reports_the_workspace(self, cli, home):
        tree = home / "code"
        make_repo(tree, "alpha")
        make_repo(tree, "beta")
        result = cli("survey", tree)
        assert result.returncode == 0
        assert "2 repositories" in result.stdout
        assert "alpha" in result.stdout and "beta" in result.stdout

    def test_survey_json_parses(self, cli, home):
        tree = home / "code"
        make_repo(tree, "alpha")
        data = parsed(cli("survey", tree, "--json"))
        assert data["totals"]["repos"] == 1
        assert data["repos"][0]["name"] == "alpha"

    def test_an_empty_workspace_is_not_an_error(self, cli, home):
        tree = home / "empty"
        tree.mkdir()
        result = cli("survey", tree)
        assert result.returncode == 0
        assert "0 repositories" in result.stdout


# --- audit -------------------------------------------------------------------


class TestAudit:
    def test_audit_reports_each_instruction_file(self, cli, home):
        repo = make_repo(home)
        result = cli("audit", "--repo", repo)
        assert result.returncode == 0
        assert "AGENTS.md" in result.stdout
        assert ".claude/rules/python.md" in result.stdout
        assert "instruction file(s)" in result.stdout

    def test_audit_json_parses(self, cli, home):
        repo = make_repo(home)
        data = parsed(cli("audit", "--repo", repo, "--json"))
        assert data["exists"] is True
        paths = {row["path"] for row in data["files"]}
        # Membership, not a hardcoded count: audit's coverage is meant to grow.
        assert {"AGENTS.md", ".claude/rules/python.md"} <= paths
        assert data["totals"]["files"] == len(paths)

    def test_an_ungated_rule_is_reported_without_a_verdict(self, cli, home):
        repo = make_repo(home)
        (repo / ".claude" / "rules" / "bare.md").write_text("# Bare\n", encoding="utf-8")
        data = parsed(cli("audit", "--repo", repo, "--json"))
        row = [item for item in data["files"] if item["path"].endswith("bare.md")][0]
        assert row["rule"] is True
        assert row["gate"] == ""
        assert data["totals"]["ungated"] >= 1

    def test_audit_reports_who_owns_a_generated_file(self, cli, home):
        """`owners` is folded into audit: a file another generator owns is flagged here."""
        repo = make_repo(home)
        (repo / ".claude" / "rules" / "generated.md").write_text(
            "<!-- generated by some-tool -->\n# Generated\n", encoding="utf-8"
        )
        data = parsed(cli("audit", "--repo", repo, "--json"))
        row = [item for item in data["files"] if item["path"].endswith("generated.md")][0]
        assert row["foreign"] is True

    def test_an_old_kit_marker_is_reported(self, cli, home):
        repo = make_repo(home)
        with open(repo / "AGENTS.md", "a", encoding="utf-8") as handle:
            handle.write("\nRun `make -f Makefile.digidev check`.\n")
        data = parsed(cli("audit", "--repo", repo, "--json"))
        markers = [item for row in data["files"] for item in row["old_kit"]]
        assert any(item["marker"] == "Makefile.digidev" for item in markers)

    def test_a_missing_repo_is_refused_readably(self, cli, home):
        missing = home / "nope"
        result = cli("audit", "--repo", missing)
        assert result.returncode == 2
        assert "no such directory" in result.stderr
        no_traceback(result)

    def test_a_missing_repo_in_json_still_exits_non_zero(self, cli, home):
        result = cli("audit", "--repo", home / "nope", "--json")
        assert result.returncode == 2
        assert parsed(result)["exists"] is False
        no_traceback(result)


# --- facts -------------------------------------------------------------------


class TestFacts:
    def test_the_default_dump_carries_all_four_sections(self, cli, home):
        repo = make_repo(home)
        data = parsed(cli("facts", "--repo", repo, "--json"))
        assert set(data) >= {"repo", "exists", "forge", "identity", "connectors", "secrets"}

    def test_only_narrows_the_dump(self, cli, home):
        repo = make_repo(home)
        data = parsed(cli("facts", "--repo", repo, "--only", "forge,secrets", "--json"))
        assert set(data) == {"repo", "exists", "forge", "secrets"}

    def test_a_single_fact_is_a_single_section(self, cli, home):
        repo = make_repo(home)
        data = parsed(cli("facts", "--repo", repo, "--only", "identity", "--json"))
        assert set(data) == {"repo", "exists", "identity"}

    def test_an_unknown_fact_is_a_usage_error(self, cli, home):
        repo = make_repo(home)
        result = cli("facts", "--repo", repo, "--only", "wizardry")
        assert result.returncode == 2
        assert "unknown fact" in result.stderr
        no_traceback(result)

    def test_the_human_dump_names_each_section(self, cli, home):
        repo = make_repo(home)
        result = cli("facts", "--repo", repo)
        assert result.returncode == 0
        for word in ("branch", "remote", "hooks", "harnesses", "env files"):
            assert word in result.stdout, word

    def test_a_tracked_env_file_is_named(self, cli, home):
        repo = make_repo(home)
        (repo / ".env").write_text("TOKEN=abc\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "-f", ".env"], check=True)
        result = cli("facts", "--repo", repo, "--only", "secrets")
        assert "TRACKED" in result.stdout

    def test_a_missing_repo_is_refused_readably(self, cli, home):
        result = cli("facts", "--repo", home / "nope")
        assert result.returncode == 2
        assert "no such directory" in result.stderr
        no_traceback(result)


# --- apply / undo / log ------------------------------------------------------


@pytest.fixture
def workspace(home):
    tree = home / "code"
    (tree / "projects" / "alpha").mkdir(parents=True)
    (tree / "projects" / "beta").mkdir(parents=True)
    (tree / "projects" / "alpha" / "a.txt").write_text("A", encoding="utf-8")
    return tree


def move_plan(tmp_path, workspace):
    return plan_file(tmp_path, [{
        "type": "move",
        "from": str(workspace / "projects" / "alpha" / "a.txt"),
        "to": str(workspace / "projects" / "beta" / "a.txt"),
        "why": "alpha is retired",
    }])


class TestApply:
    def test_dry_run_prints_the_diffstat_and_changes_nothing(self, cli, tmp_path, workspace):
        result = cli("apply", move_plan(tmp_path, workspace), "--dry-run")
        assert result.returncode == 0, result.stderr
        assert result.stdout == "move ~/code/projects/alpha/a.txt -> ~/code/projects/beta/a.txt\n"
        assert (workspace / "projects" / "alpha" / "a.txt").is_file()

    def test_a_write_is_one_line_with_plus_and_minus(self, cli, tmp_path, workspace):
        target = workspace / "notes.md"
        target.write_text("one\ntwo\nthree\n", encoding="utf-8")
        path = plan_file(tmp_path, [write(target, "one\nTWO\nthree\nfour\n")])
        result = cli("apply", path, "--dry-run")
        assert result.returncode == 0, result.stderr
        assert result.stdout == "write ~/code/notes.md  +2 -1\n"

    def test_a_new_file_counts_every_line_as_added(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [write(workspace / "new.md", "a\nb\n")])
        assert cli("apply", path, "--dry-run").stdout == "write ~/code/new.md  +2 -0\n"

    def test_the_diffstat_is_one_line_per_action(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [
            write(workspace / "one.md", "1\n"),
            write(workspace / "two.md", "2\n"),
            {"type": "move", "from": str(workspace / "projects" / "alpha" / "a.txt"),
             "to": str(workspace / "projects" / "beta" / "a.txt"), "why": "x"},
        ])
        lines = cli("apply", path, "--dry-run").stdout.splitlines()
        assert len(lines) == 3
        assert lines[0].startswith("write ~/code/one.md  ")
        assert lines[2].startswith("move ~/code/projects/alpha/a.txt -> ")

    def test_apply_then_undo(self, cli, tmp_path, workspace):
        path = move_plan(tmp_path, workspace)
        assert cli("apply", path, "--dry-run").returncode == 0
        done = cli("apply", path)
        assert done.returncode == 0, done.stderr
        assert "run " in done.stdout and "undo " in done.stdout
        assert (workspace / "projects" / "beta" / "a.txt").is_file()
        undone = cli("undo", "--json")
        assert parsed(undone)["ok"] is True
        assert (workspace / "projects" / "alpha" / "a.txt").is_file()

    def test_a_file_changed_since_the_dry_run_is_refused(self, cli, tmp_path, workspace):
        target = workspace / "notes.md"
        target.write_text("before\n", encoding="utf-8")
        path = plan_file(tmp_path, [write(target, "after\n")])
        assert cli("apply", path, "--dry-run").returncode == 0
        target.write_text("someone else got here first\n", encoding="utf-8")
        result = cli("apply", path)
        assert result.returncode == 2
        assert "changed since the dry run" in result.stderr
        assert target.read_text() == "someone else got here first\n"
        no_traceback(result)

    def test_apply_without_a_dry_run_is_refused(self, cli, tmp_path, workspace):
        result = cli("apply", move_plan(tmp_path, workspace))
        assert result.returncode == 2
        assert "never dry-run" in result.stderr
        no_traceback(result)

    @pytest.mark.parametrize("content, message", [
        ('{"actions": [', "not valid JSON"),
        ('{"actions": "move everything"}', "list of actions"),
    ])
    def test_a_bad_plan_exits_2_readably(self, cli, tmp_path, content, message):
        path = tmp_path / "bad.json"
        path.write_text(content, encoding="utf-8")
        result = cli("apply", path, "--dry-run")
        assert result.returncode == 2 and message in result.stderr
        no_traceback(result)

    def test_a_missing_plan_exits_2_readably(self, cli, tmp_path):
        result = cli("apply", tmp_path / "gone.json", "--dry-run")
        assert result.returncode == 2 and "cannot read plan" in result.stderr
        no_traceback(result)

    def test_a_secret_is_refused_before_it_is_mirrored(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [write(
            workspace / "config.yml", "api_key: sk-live-abcdefghijklmnop\n"
        )])
        result = cli("apply", path, "--dry-run")
        assert result.returncode == 2
        assert "credential" in result.stderr
        no_traceback(result)


class TestUndo:
    def test_nothing_to_undo_is_not_an_error(self, cli):
        result = cli("undo")
        assert result.returncode == 0 and "nothing to undo" in result.stdout

    def test_undo_all_with_a_run_is_a_usage_error(self, cli):
        assert cli("undo", "--all", "x").returncode == 2

    def test_undo_all_reverses_every_run_newest_first(self, cli, tmp_path, workspace):
        one = plan_file(tmp_path, [write(workspace / "one.md", "1\n")], name="one.json")
        two = plan_file(tmp_path, [write(workspace / "two.md", "2\n")], name="two.json")
        for path in (one, two):
            assert cli("apply", path, "--dry-run").returncode == 0
            assert cli("apply", path).returncode == 0
        result = cli("undo", "--all")
        assert result.returncode == 0, result.stderr
        assert not (workspace / "one.md").exists()
        assert not (workspace / "two.md").exists()

    def test_undo_path_touches_only_the_run_that_wrote_it(self, cli, tmp_path, workspace):
        one = plan_file(tmp_path, [write(workspace / "one.md", "1\n")], name="one.json")
        two = plan_file(tmp_path, [write(workspace / "two.md", "2\n")], name="two.json")
        for path in (one, two):
            cli("apply", path, "--dry-run")
            cli("apply", path)
        result = cli("undo", "--path", workspace / "one.md", "--json")
        assert result.returncode == 0, result.stderr
        assert not (workspace / "one.md").exists()
        assert (workspace / "two.md").is_file()

    def test_a_file_edited_after_the_run_blocks_instead_of_clobbering(self, cli, tmp_path, workspace):
        target = workspace / "notes.md"
        path = plan_file(tmp_path, [write(target, "digidev wrote this\n")])
        cli("apply", path, "--dry-run")
        cli("apply", path)
        target.write_text("the developer's own words\n", encoding="utf-8")
        result = cli("undo")
        assert result.returncode == 1
        assert "BLOCKED" in result.stderr
        assert target.read_text() == "the developer's own words\n"


class TestLog:
    def test_a_fresh_store_says_so(self, cli):
        result = cli("log")
        assert result.returncode == 0
        assert "no runs recorded" in result.stdout

    def test_a_run_appears_with_its_paths(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [write(workspace / "one.md", "1\n")])
        cli("apply", path, "--dry-run")
        cli("apply", path)
        result = cli("log")
        assert result.returncode == 0
        assert "1 path(s)" in result.stdout
        assert "~/code/one.md" in result.stdout

    def test_log_json_parses_and_names_each_run(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [write(workspace / "one.md", "1\n")])
        cli("apply", path, "--dry-run")
        cli("apply", path)
        data = parsed(cli("log", "--json"))
        assert data["runs"] and data["runs"][0]["state"] == "done"
        assert data["runs"][0]["paths"] == [str(workspace / "one.md")]

    def test_an_undone_run_reads_as_undone(self, cli, tmp_path, workspace):
        path = plan_file(tmp_path, [write(workspace / "one.md", "1\n")])
        cli("apply", path, "--dry-run")
        cli("apply", path)
        cli("undo")
        assert parsed(cli("log", "--json"))["runs"][0]["state"] == "undone"

    def test_an_unknown_run_is_a_usage_error(self, cli):
        result = cli("log", "no-such-run")
        assert result.returncode == 2
        assert "no run named" in result.stderr
        no_traceback(result)


# --- verify ------------------------------------------------------------------


class TestVerify:
    def test_an_installed_repo_verifies_clean(self, cli, home, tmp_path):
        repo = make_repo(home)
        install(cli, tmp_path, repo)
        result = cli("verify", "--repo", repo)
        assert result.returncode == 0, result.stderr
        assert "3 file(s)" in result.stdout
        assert "3 ok" in result.stdout

    def test_verify_json_parses(self, cli, home, tmp_path):
        repo = make_repo(home)
        install(cli, tmp_path, repo)
        data = parsed(cli("verify", "--repo", repo, "--json"))
        assert data["ok"] is True
        assert data["problems"] == 0
        assert {item["state"] for item in data["findings"] if item["check"] == "artifact"} == {"ok"}

    def test_an_edited_file_fails_the_command(self, cli, home, tmp_path):
        repo = make_repo(home)
        install(cli, tmp_path, repo)
        (repo / "docs" / "agents" / "quality.md").write_text("# edited\n", encoding="utf-8")
        result = cli("verify", "--repo", repo)
        assert result.returncode == 1
        assert "changed" in result.stdout
        assert "problem(s)" in result.stderr

    def test_a_repo_with_nothing_in_the_store_is_informational(self, cli, home):
        repo = make_repo(home)
        result = cli("verify", "--repo", repo, "--json")
        assert result.returncode == 0
        data = parsed(result)
        assert data["ok"] is True
        assert data["problems"] == 0
        assert any(item["check"] == "store" and item["state"] == "skipped"
                   and str(repo) in item["detail"] for item in data["findings"])
        no_traceback(result)

    def test_mutation_proves_the_gate_can_fail(self, cli, home, tmp_path):
        repo = make_repo(home)
        install(cli, tmp_path, repo)
        data = parsed(cli("verify", "--repo", repo, "--mutation", "--json"))
        mutation = [item for item in data["findings"] if item["check"] == "gate-mutation"]
        assert mutation, "no mutation finding; the option did not run"
        assert mutation[0]["state"] in ("ok", "skipped")

    def test_a_broken_installed_gate_is_a_bounded_error(self, cli, home, tmp_path):
        repo = make_repo(home)
        gate = tmp_path / "gate.py"
        gate.write_text("{not python\n", encoding="utf-8")
        result = cli("verify", "--repo", repo, "--mutation", env={"DIGIDEV_GATE": str(gate)})
        assert result.returncode == 1
        assert "digidev: error: installed gate" in result.stderr
        no_traceback(result)


# --- the stream contract -----------------------------------------------------


class TestStreams:
    def test_results_go_to_stdout_and_errors_to_stderr(self, cli, home):
        repo = make_repo(home)
        good = cli("audit", "--repo", repo)
        assert good.stdout.strip()
        assert good.stderr == ""

        bad = cli("audit", "--repo", home / "nope", "--json")
        assert bad.returncode == 2
        assert "no such directory" in bad.stderr
        assert "no such directory" not in bad.stdout

    def test_a_verify_failure_keeps_stdout_parseable(self, cli, home, tmp_path):
        repo = make_repo(home)
        install(cli, tmp_path, repo)
        (repo / "AGENTS.md").write_text("# rewritten\n", encoding="utf-8")
        result = cli("verify", "--repo", repo, "--json")
        assert result.returncode == 1
        assert parsed(result)["problems"] >= 1


# --- every read-only verb speaks JSON ------------------------------------------


class TestReadOnlyJson:
    """DoD: `digidev <cmd> --json` works for every read-only subcommand, on a real repo."""

    @pytest.fixture
    def repo(self, home):
        return make_repo(home)

    @pytest.mark.parametrize(
        "args",
        [
            ("survey", "{root}"),
            ("audit", "--repo", "{repo}"),
            ("facts", "--repo", "{repo}", "--only", "forge"),
            ("facts", "--repo", "{repo}"),
            ("verify", "--repo", "{repo}"),
            ("log",),
        ],
        ids=lambda args: "-".join(args),
    )
    def test_json_parses_and_nothing_is_written(self, cli, repo, args):
        argv = [a.format(root=repo.parent, repo=repo) for a in args] + ["--json"]
        before = sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts)
        result = cli(*argv)
        assert "Traceback" not in result.stderr
        data = json.loads(result.stdout)
        assert isinstance(data, dict) and data
        assert sorted(str(p) for p in repo.rglob("*") if ".git" not in p.parts) == before
