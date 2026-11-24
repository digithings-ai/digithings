"""`digidev update` re-derives generated files and re-syncs from the upstream.

The fixtures seed every derivation the spec names (a project projection, a lane
brief's shared sections and a `render_from` copy) plus a fake upstream runner,
so the whole verb runs without a network or a real repository. Exit codes are
proven per state: `0` up to date, `1` behind or drifted, `2` when the check
cannot run - a failed fetch never reports clean.
"""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
sys.path.insert(0, str(ROOT / "lib"))

import update  # noqa: E402

import config  # noqa: E402

TOML = """\
instruction_root = "POLICY.md"
changelog = "docs/INSTRUCTION-CHANGELOG.md"

[budgets]
policy = 80
pages = 120

[update]
remote = "local"
base = "develop"
state_dir = ".digidev"
projects_dir = "projects"
repos_dir = "."
project_allowlist = ["digithings"]
lane_brief_dir = ".digidev/lanes"
brief_sections = "docs/lane-brief-sections.md"

[[update.render]]
target = "docs/routing.md"
source = "templates/routing.md"
"""

POLICY = """\
# Policy

- Keep the tree derived, never hand-edited.

## Authority limits

Chris owns this page.
"""

SECTIONS = """\
# Lane brief sections

<!-- digidev:section Shared header -->
Shared text, edited once.
<!-- /digidev:section Shared header -->

<!-- digidev:section Shared footer -->
Shared footer text.
<!-- /digidev:section Shared footer -->
"""

BRIEF = """\
# Lane dev

Hand-maintained intro, never rewritten.

<!-- digidev:section Shared header -->
Old header text.
<!-- /digidev:section Shared header -->

Hand-maintained middle.

<!-- digidev:section Shared footer -->
Old footer text.
<!-- /digidev:section Shared footer -->

Hand-maintained tail.
"""

PROJECT = """\
# digithings

Projection source.
"""

ROUTING = """\
# Routing

Generated copy.
"""

EXPECTED_HEADER = "Shared text, edited once."
EXPECTED_FOOTER = "Shared footer text."


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    return path


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def snapshot(root, skip=(".digidev",)):
    """Every file under root but the tool's own state, as bytes."""
    result = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if any(rel == name or rel.startswith(name + "/") for name in skip):
            continue
        result[rel] = path.read_bytes()
    return result


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write(root, "digidev.toml", TOML)
    write(root, "POLICY.md", POLICY)
    write(root, "docs/INSTRUCTION-CHANGELOG.md", "")
    write(root, "docs/lane-brief-sections.md", SECTIONS)
    write(root, "docs/routing.md", "# Routing\n\nStale copy.\n")
    write(root, "templates/routing.md", ROUTING)
    write(root, ".digidev/lanes/dev.md", BRIEF)
    write(root, "projects/digithings.md", PROJECT)
    # An allowlisted repo, present, with no projection yet.
    write(root, "digithings/.git/info/exclude", "# git ls-files --others\n")
    return root


@pytest.fixture
def clean_workspace(workspace):
    """The same tree with every derivation already in its derived state."""
    write(workspace, "digithings/.digidev-project.md", PROJECT)
    write(workspace, "digithings/.git/info/exclude", ".digidev-project.md\n")
    write(workspace, "docs/routing.md", ROUTING)
    write(
        workspace,
        ".digidev/lanes/dev.md",
        BRIEF.replace("Old header text.", EXPECTED_HEADER).replace(
            "Old footer text.", EXPECTED_FOOTER
        ),
    )
    return workspace


def load(root):
    return config.load(str(root))


class FakeRunner:
    """A git runner that answers exact argv strings and records every call."""

    def __init__(self, responses=None):
        self.calls = []
        self.responses = dict(responses or {})

    def __call__(self, argv):
        self.calls.append(list(argv))
        key = " ".join(argv)
        answer = self.responses.get(key)
        if answer is None:
            return update.Run(1, "", f"unexpected command: {key}")
        return answer(self) if callable(answer) else answer

    def commands(self):
        return [" ".join(call) for call in self.calls]


def fake_runner(behind=0, fetch=None, merge=None, extra=None):
    responses = {
        "git rev-parse --git-dir": update.Run(0, ".git\n", ""),
        "git rev-parse --abbrev-ref --symbolic-full-name @{upstream}": update.Run(
            0, "local/develop\n", ""
        ),
        "git fetch --quiet local develop": fetch or update.Run(0, "", ""),
        "git rev-list --count HEAD..local/develop": update.Run(0, f"{behind}\n", ""),
        "git merge --ff-only --quiet local/develop": merge or update.Run(0, "", ""),
    }
    responses.update(extra or {})
    return FakeRunner(responses)


class Recorder:
    """A writer that records (path, text) and can fail on a chosen path."""

    def __init__(self, fail_on=None):
        self.writes = {}
        self.calls = []
        self.fail_on = fail_on

    def __call__(self, path, text):
        target = Path(path)
        if self.fail_on is not None and target.name == self.fail_on:
            raise OSError(f"simulated write failure on {target.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.calls.append(target)
        self.writes[str(target)] = text


# --- settings and validation ------------------------------------------------


def test_settings_applies_defaults_and_toml(workspace):
    settings = update.settings(load(workspace))
    assert settings["remote"] == "local"
    assert settings["base"] == "develop"
    assert settings["project_allowlist"] == ["digithings"]
    assert settings["render"] == [{"target": "docs/routing.md", "source": "templates/routing.md"}]
    assert settings["state_dir"] == ".digidev"


def test_settings_defaults_when_no_update_table(tmp_path):
    root = tmp_path / "bare"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n')
    write(root, "POLICY.md", POLICY)
    settings = update.settings(load(root))
    assert settings["remote"] is None
    assert settings["project_allowlist"] == []
    assert settings["render"] == []
    assert settings["state_dir"] == ".digidev"


def test_settings_reads_the_marker_when_no_toml(tmp_path):
    root = tmp_path / "marker"
    root.mkdir()
    marker = {"update": {"remote": "upstream", "base": "main", "project_allowlist": []}}
    write(root, "POLICY.md", POLICY)
    write(root, ".digidev-workspace/workspace.json", json.dumps(marker))
    settings = update.settings(load(root))
    assert settings["remote"] == "upstream"
    assert settings["base"] == "main"


@pytest.mark.parametrize("key", ["state_dir", "projects_dir", "repos_dir", "lane_brief_dir"])
def test_settings_refuses_an_absolute_path(tmp_path, key):
    root = tmp_path / "abs"
    root.mkdir()
    write(root, "digidev.toml", f'instruction_root = "POLICY.md"\n\n[update]\n{key} = "/etc"\n')
    write(root, "POLICY.md", POLICY)
    with pytest.raises(update.UpdateError) as denied:
        update.settings(load(root))
    assert key in str(denied.value)
    assert denied.value.status == "refused"


def test_settings_refuses_a_parent_escape_in_render(tmp_path):
    root = tmp_path / "escape"
    root.mkdir()
    write(
        root,
        "digidev.toml",
        'instruction_root = "POLICY.md"\n\n[[update.render]]\ntarget = "../x.md"\n'
        'source = "y.md"\n',
    )
    write(root, "POLICY.md", POLICY)
    with pytest.raises(update.UpdateError) as denied:
        update.settings(load(root))
    assert "relative" in str(denied.value)


# --- upstream drift ---------------------------------------------------------


def test_plan_reports_up_to_date_and_exits_zero(clean_workspace):
    plan = update.plan(load(clean_workspace), runner=fake_runner(behind=0))
    assert plan["upstream"]["state"] == "up-to-date"
    assert plan["upstream"]["behind"] == 0
    assert plan["upstream"]["ref"] == "local/develop"
    assert update.exit_code(plan) == 0


def test_plan_reports_behind_and_exits_one(workspace):
    plan = update.plan(load(workspace), runner=fake_runner(behind=3))
    assert plan["upstream"]["state"] == "behind"
    assert plan["upstream"]["behind"] == 3
    assert plan["clean"] is False
    assert any(item["kind"] == "upstream" for item in plan["findings"])
    assert update.exit_code(plan) == 1


def test_failed_fetch_is_never_a_false_clean(workspace):
    runner = fake_runner(behind=0, fetch=update.Run(128, "", "fatal: unable to access remote"))
    plan = update.plan(load(workspace), runner=runner)
    assert plan["upstream"]["state"] == "cannot-check"
    assert "unable to access" in plan["upstream"]["reason"]
    assert plan["clean"] is False
    assert update.exit_code(plan) == 2


def test_unavailable_upstream_is_not_a_clean_result(tmp_path):
    root = tmp_path / "noup"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n\n[budgets]\npolicy = 80\n')
    write(root, "POLICY.md", POLICY)
    runner = FakeRunner(
        {
            "git rev-parse --git-dir": update.Run(0, ".git\n", ""),
            "git rev-parse --abbrev-ref --symbolic-full-name @{upstream}": update.Run(
                1, "", "fatal: no upstream configured"
            ),
        }
    )
    plan = update.plan(load(root), runner=runner)
    assert plan["upstream"]["state"] == "cannot-check"
    assert plan["clean"] is False
    assert update.exit_code(plan) == 2


def test_not_a_repository_cannot_be_checked(tmp_path):
    root = tmp_path / "notgit"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n\n[budgets]\npolicy = 80\n')
    write(root, "POLICY.md", POLICY)
    runner = FakeRunner({"git rev-parse --git-dir": update.Run(128, "", "fatal: not a git repo")})
    plan = update.plan(load(root), runner=runner)
    assert plan["upstream"]["state"] == "cannot-check"
    assert "not a git repository" in plan["upstream"]["reason"]
    assert update.exit_code(plan) == 2


def test_rev_list_failure_is_cannot_check(workspace):
    runner = fake_runner(behind=0)
    runner.responses["git rev-list --count HEAD..local/develop"] = update.Run(128, "", "boom")
    plan = update.plan(load(workspace), runner=runner)
    assert plan["upstream"]["state"] == "cannot-check"
    assert update.exit_code(plan) == 2


def test_dry_plan_fetches_once_and_never_pulls(workspace):
    runner = fake_runner(behind=2)
    before = snapshot(workspace)
    update.plan(load(workspace), runner=runner)
    commands = runner.commands()
    assert len([item for item in commands if item.startswith("git fetch")]) == 1
    assert not [item for item in commands if item.split()[1] in {"pull", "rebase", "merge"}]
    assert snapshot(workspace) == before


def test_subprocess_runner_refuses_commands_that_escape_the_root(tmp_path):
    root = tmp_path / "runner"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n')
    write(root, "POLICY.md", POLICY)
    cfg = load(root)
    runner = update.subprocess_runner(cfg)
    for argv in (
        ["git", "-C", "/tmp", "status"],
        ["git", "--git-dir=/tmp/x", "status"],
        ["git", "add", "/etc/passwd"],
        ["git", "add", "../outside"],
        ["rm", "-rf", "x"],
    ):
        with pytest.raises(update.WriteRefused):
            runner(argv)


# --- derived drift ----------------------------------------------------------


def test_projection_missing_is_drift(workspace):
    result = update.update_check(load(workspace))
    files = [item["file"] for item in result["findings"]]
    assert "digithings/.digidev-project.md" in files
    assert result["changes"]


def test_projection_stale_is_drift(clean_workspace):
    write(clean_workspace, "digithings/.digidev-project.md", "# digithings\n\nStale.\n")
    findings = update.update_check(load(clean_workspace))["findings"]
    assert [item["file"] for item in findings] == ["digithings/.digidev-project.md"]
    assert findings[0]["kind"] == "projection"


def test_projection_matches_source_is_clean(clean_workspace):
    result = update.update_check(load(clean_workspace))
    assert result["findings"] == []
    assert result["changes"] == []


def test_projection_must_be_git_excluded(workspace):
    write(workspace, "digithings/.digidev-project.md", PROJECT)
    write(workspace, "docs/routing.md", ROUTING)
    update_check = update.update_check(load(workspace))
    kinds = {item["kind"] for item in update_check["findings"]}
    assert "exclude" in kinds
    excluded = [item for item in update_check["findings"] if item["kind"] == "exclude"]
    assert excluded[0]["file"] == "digithings/.git/info/exclude"


def test_absent_repo_is_skipped_not_drifted(workspace):
    for path in sorted((workspace / "digithings").rglob("*"), reverse=True):
        if path.is_file():
            path.unlink()
    import shutil

    shutil.rmtree(workspace / "digithings")
    result = update.update_check(load(workspace))
    assert not [item for item in result["findings"] if item["kind"] == "projection"]
    assert any(item["file"].startswith("digithings") for item in result["skipped"])


def test_brief_splice_leaves_hand_maintained_regions_identical(workspace):
    result = update.apply(load(workspace), runner=fake_runner(behind=0))
    assert result["status"] == "applied"
    text = (workspace / ".digidev/lanes/dev.md").read_text(encoding="utf-8")
    assert EXPECTED_HEADER in text
    assert EXPECTED_FOOTER in text
    assert "Old header text." not in text
    assert text.startswith("# Lane dev\n\nHand-maintained intro, never rewritten.\n")
    assert text.endswith("Hand-maintained tail.\n")
    assert "Hand-maintained middle." in text


def test_brief_without_markers_is_untouched_and_skipped(workspace):
    original = "# Lane admin\n\nNo markers here.\n"
    write(workspace, ".digidev/lanes/admin.md", original)
    result = update.update_check(load(workspace))
    assert any("admin.md" in item["file"] for item in result["skipped"])
    assert (workspace / ".digidev/lanes/admin.md").read_text(encoding="utf-8") == original


def test_brief_splice_is_idempotent(workspace):
    cfg = load(workspace)
    update.apply(cfg, runner=fake_runner(behind=0))
    after_first = (workspace / ".digidev/lanes/dev.md").read_bytes()
    second = update.apply(cfg, runner=fake_runner(behind=0))
    assert (workspace / ".digidev/lanes/dev.md").read_bytes() == after_first
    assert second["backup"] is None


def test_render_from_reports_and_writes_the_copy(workspace):
    findings = update.update_check(load(workspace))["findings"]
    assert "docs/routing.md" in [item["file"] for item in findings]
    update.apply(load(workspace), runner=fake_runner(behind=0))
    assert (workspace / "docs/routing.md").read_text(encoding="utf-8") == ROUTING


def test_update_check_does_not_fetch_or_write(workspace):
    before = snapshot(workspace)
    result = update.update_check(load(workspace))
    assert result["findings"]
    assert snapshot(workspace) == before


# --- apply ------------------------------------------------------------------


def test_apply_writes_a_backup_before_changing_anything(workspace):
    original = (workspace / "docs/routing.md").read_bytes()
    result = update.apply(
        load(workspace),
        runner=fake_runner(behind=0),
        clock=lambda: datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc),
    )
    backup = workspace / result["backup"]
    assert backup.is_dir()
    assert (backup / "files/docs/routing.md").read_bytes() == original
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    assert "docs/routing.md" in [item["path"] for item in manifest["files"]]


def test_apply_fast_forwards_only(workspace):
    runner = fake_runner(behind=2)
    update.apply(load(workspace), runner=runner)
    merges = [call for call in runner.commands() if call.startswith("git merge")]
    assert merges == ["git merge --ff-only --quiet local/develop"]
    assert not [call for call in runner.commands() if "rebase" in call]


def test_apply_refuses_when_the_check_cannot_run(workspace):
    runner = fake_runner(behind=0, fetch=update.Run(128, "", "network down"))
    writer = Recorder()
    before = snapshot(workspace)
    with pytest.raises(update.UpdateError) as denied:
        update.apply(load(workspace), runner=runner, writer=writer)
    assert denied.value.status == "cannot-check"
    assert "network down" in str(denied.value)
    assert writer.calls == []
    assert snapshot(workspace) == before


def test_failed_pull_restores_the_instruction_set_byte_for_byte(workspace):
    original = (workspace / "POLICY.md").read_bytes()

    def clobber_and_fail(_runner):
        (workspace / "POLICY.md").write_text("CLOBBERED BY A PARTIAL PULL\n", encoding="utf-8")
        return update.Run(1, "", "fatal: not possible to fast-forward")

    runner = fake_runner(behind=1, merge=clobber_and_fail)
    before = snapshot(workspace)
    with pytest.raises(update.UpdateError) as denied:
        update.apply(load(workspace), runner=runner)
    assert "not possible to fast-forward" in str(denied.value)
    assert denied.value.status == "refused"
    assert (workspace / "POLICY.md").read_bytes() == original
    assert snapshot(workspace) == before


def test_failed_write_restores_and_names_the_reason(workspace):
    writer = Recorder(fail_on="routing.md")
    before = snapshot(workspace)
    with pytest.raises(update.UpdateError) as denied:
        update.apply(load(workspace), runner=fake_runner(behind=0), writer=writer)
    assert "simulated write failure" in str(denied.value)
    assert snapshot(workspace) == before


def test_apply_never_deletes_an_unrelated_file(workspace):
    write(workspace, "keep.txt", "do not lose me\n")
    update.apply(load(workspace), runner=fake_runner(behind=0))
    assert (workspace / "keep.txt").read_text(encoding="utf-8") == "do not lose me\n"


def test_apply_logs_one_changelog_line_per_changed_file(workspace):
    result = update.apply(load(workspace), runner=fake_runner(behind=0))
    changelog = (workspace / "docs/INSTRUCTION-CHANGELOG.md").read_text(encoding="utf-8")
    lines = [line for line in changelog.splitlines() if line.strip()]
    assert len(lines) == len(result["changes"])
    assert all(" · update · " in line for line in lines)


def test_apply_is_a_noop_when_already_clean(workspace):
    cfg = load(workspace)
    update.apply(cfg, runner=fake_runner(behind=0))
    second = update.apply(cfg, runner=fake_runner(behind=0))
    assert second["status"] == "clean"
    assert second["backup"] is None
    assert second["restored"] is False


def test_guarded_writer_refuses_a_path_outside_its_roots(tmp_path):
    root = tmp_path / "ws"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n')
    write(root, "POLICY.md", POLICY)
    cfg = load(root)
    outside = tmp_path / "elsewhere.md"
    writer = update.guarded_writer(cfg, allowed=[outside], roots=[root])
    with pytest.raises(update.WriteRefused):
        writer(outside, "nope\n")
    assert not outside.exists()


def test_apply_noop_result_is_still_dry_checked(workspace):
    """A clean apply reports the same upstream state a dry run would."""
    result = update.apply(
        load(workspace), runner=fake_runner(behind=0), writer=Recorder()
    )
    assert result["upstream"]["state"] == "up-to-date"


# --- schema and human output ------------------------------------------------


PLAN_KEYS = {
    "command",
    "workspace",
    "mode",
    "status",
    "clean",
    "upstream",
    "findings",
    "changes",
    "skipped",
    "backup",
    "restored",
    "error",
}
UPSTREAM_KEYS = {"remote", "base", "ref", "state", "behind", "reason"}


def test_json_schema_is_stable_for_dry_and_apply(workspace):
    cfg = load(workspace)
    plan = update.plan(cfg, runner=fake_runner(behind=1))
    assert set(plan) == PLAN_KEYS
    assert set(plan["upstream"]) == UPSTREAM_KEYS
    assert plan["mode"] == "dry-run"

    applied = update.apply(cfg, runner=fake_runner(behind=0))
    assert set(applied) == PLAN_KEYS
    assert applied["mode"] == "apply"
    json.dumps(plan)  # serializable
    json.dumps(applied)


def test_apply_uses_the_shipped_runner_when_none_is_injected(workspace, monkeypatch):
    """The CLI passes no runner; apply must default to subprocess_runner (review blocker)."""
    fake = fake_runner(behind=1)
    calls = []

    def shipped(cfg_, timeout=120):
        def run(argv):
            calls.append(list(argv))
            return fake(argv)

        return run

    monkeypatch.setattr(update, "subprocess_runner", shipped)

    applied = update.apply(load(workspace))

    assert applied["mode"] == "apply"
    assert ["git", "merge", "--ff-only", "--quiet", "local/develop"] in calls


def test_json_findings_are_serializable_and_named(workspace):
    plan = update.plan(load(workspace), runner=fake_runner(behind=0))
    assert all({"kind", "file", "message"} <= set(item) for item in plan["findings"])
    assert plan["findings"]


def test_render_is_one_line_per_step(workspace):
    plan = update.plan(load(workspace), runner=fake_runner(behind=0))
    lines = update.render(plan).splitlines()
    assert lines
    assert all(line.strip() for line in lines)
    assert any(line.startswith("upstream") for line in lines)
    assert any(line.startswith("drift") for line in lines)
    assert any(line.startswith("write") for line in lines)


def test_exit_codes_cover_every_status():
    assert update.exit_code({"status": "clean"}) == 0
    assert update.exit_code({"status": "applied"}) == 0
    assert update.exit_code({"status": "behind"}) == 1
    assert update.exit_code({"status": "drift"}) == 1
    assert update.exit_code({"status": "cannot-check"}) == 2


# --- the CLI arm ------------------------------------------------------------


def run_cli(args, cwd=None):
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "HOME": str(Path.home())}
    return subprocess.run(
        [sys.executable, str(BIN), *args],
        cwd=str(cwd or ROOT),
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
    )


def test_cli_update_check_reports_cannot_check_outside_repo(tmp_path):
    root = tmp_path / "cli"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n\n[budgets]\npolicy = 80\n')
    write(root, "POLICY.md", POLICY)
    completed = run_cli(["update", "--json", "--workspace", str(root)])
    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["upstream"]["state"] == "cannot-check"


def test_cli_update_check_flag_forces_the_dry_run(tmp_path):
    root = tmp_path / "clidry"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n\n[budgets]\npolicy = 80\n')
    write(root, "POLICY.md", POLICY)
    completed = run_cli(["update", "--check", "--json", "--workspace", str(root)])
    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["mode"] == "dry-run"


def test_cli_update_apply_prints_the_reason_and_exits_two(tmp_path):
    root = tmp_path / "cliapply"
    root.mkdir()
    write(root, "digidev.toml", 'instruction_root = "POLICY.md"\n\n[budgets]\npolicy = 80\n')
    write(root, "POLICY.md", POLICY)
    completed = run_cli(["update", "--apply", "--json", "--workspace", str(root)])
    assert completed.returncode == 2
    payload = json.loads(completed.stdout)
    assert payload["command"] == "update"
    assert payload["status"] == "cannot-check"
    assert payload["error"]


def test_cli_update_help_lists_the_three_modes():
    completed = run_cli(["update", "--help"])
    assert completed.returncode == 0
    for fragment in ("--dry-run", "--apply", "--json", "--check"):
        assert fragment in completed.stdout
