"""The four workspace-maintenance subcommands, as an agent types them.

Dry-run is the default and is proven here the only way it can be: run the
command, then show the tree is byte-identical. `check`/`doctor` report and
never write; `compact`, `update` and `tune` run their engines. Where the fixture
has no git repository the `update` verb reports that it cannot check rather
than guessing.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"

SUBCOMMANDS = {
    "compact": "L2",
    "update": "L4",
    "check": "L3",
    "tune": "L5",
}

# L2 implemented compact, L4 implemented update and L5 implemented tune, so
# none of them refuses with its leaf any more.
SKELETON = ()

# The rules the product must never carry. Tests live outside this list.
FORBIDDEN = [
    r"/Users/",
    r"~/",
    r"\bapollo\b",
    r"\bgaia\b",
    r"\bzeus\b",
    r"\bdatatap\b",
    r"\bdigithings\b",
    r"\b(claude|gpt|gemini|deepseek|glm|grok|sonnet|opus|haiku|llama|mistral)\b",
    r"\bsk-[A-Za-z0-9]",
    r"\bghp_",
    r"github_pat_",
]

TOML = "\n".join(
    [
        'instruction_root = "POLICY.md"',
        'changelog = "docs/INSTRUCTION-CHANGELOG.md"',
        'never_compact = ["private/"]',
        "[budgets]",
        "policy = 80",
        "pages = 120",
    ]
)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    return path


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "ws"
    (root / ".digidev-workspace").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "digidev.toml").write_text(TOML, encoding="utf-8")
    (root / ".digidev-workspace" / "workspace.json").write_text(
        json.dumps({"workspace_root": str(root), "project_allowlist": ["one", "two"]}),
        encoding="utf-8",
    )
    (root / "docs" / "INSTRUCTION-CHANGELOG.md").write_text("", encoding="utf-8")
    (root / "POLICY.md").write_text("# Policy\n", encoding="utf-8")
    return root


@pytest.fixture
def cli(home):
    def run(*args, cwd=None):
        environment = dict(os.environ)
        environment["HOME"] = str(home)
        environment.pop("DIGIDEV_HOME", None)
        environment.pop("PYTHONPATH", None)
        return subprocess.run(
            [sys.executable, str(BIN), *[str(arg) for arg in args]],
            capture_output=True,
            text=True,
            cwd=str(cwd or ROOT),
            env=environment,
            timeout=120,
        )

    return run


def snapshot(root):
    """Every path under root with its bytes, so a write cannot hide."""
    tree = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            tree[str(path.relative_to(root))] = path.read_bytes()
        else:
            tree[str(path.relative_to(root)) + "/"] = b""
    return tree


def test_help_lists_all_four_subcommands(cli):
    result = cli("--help")
    assert result.returncode == 0
    for name in SUBCOMMANDS:
        assert name in result.stdout


def test_each_subcommand_has_its_own_help_with_the_common_flags(cli):
    for name in SUBCOMMANDS:
        result = cli(name, "--help")
        assert result.returncode == 0, result.stderr
        for flag in ("--workspace", "--dry-run", "--apply", "--json", "--budget", "--quiet"):
            assert flag in result.stdout, f"{name} is missing {flag}"
        assert "workspace" in result.stdout.lower()


def test_doctor_is_check_with_the_report_flags_on(cli, workspace):
    result = cli("doctor", "--workspace", workspace, "--json")
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["clean"] is True
    assert set(payload["counts"]) == {"links", "stale", "budget", "drift", "unsanctioned"}


def test_every_subcommand_accepts_all_common_flags(cli, workspace):
    for name in ("tune",):
        result = cli(
            name,
            "--workspace",
            workspace,
            "--dry-run",
            "--json",
            "--budget",
            "policy=60",
            "--quiet",
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        assert payload["command"] == name
        assert payload["dry_run"] is True
        assert payload["config"]["budgets"]["policy"] == 60

    result = cli(
        "check",
        "--workspace",
        workspace,
        "--dry-run",
        "--json",
        "--budget",
        "policy=60",
        "--quiet",
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["workspace"] == str(workspace.resolve())
    assert payload["clean"] is True

    # update runs its engine now: the fixture has no git repository, so the
    # flags are accepted and the verb reports that it cannot check.
    result = cli(
        "update",
        "--workspace",
        workspace,
        "--dry-run",
        "--json",
        "--budget",
        "policy=60",
        "--quiet",
    )
    assert result.returncode == 2, result.stderr
    payload = json.loads(result.stdout)
    assert payload["command"] == "update"
    assert payload["mode"] == "dry-run"
    assert payload["upstream"]["state"] == "cannot-check"

    # compact runs its engine now; the same flags must still be accepted.
    result = cli(
        "compact", "--workspace", workspace, "--dry-run", "--json", "--budget", "policy=60", "--quiet"
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["command"] == "compact"
    assert payload["dry_run"] is True
    assert payload["config"]["budgets"]["policy"] == 60


def test_no_flags_writes_nothing_and_exits_2(cli, workspace):
    before = snapshot(workspace)
    # tune runs its engine; the fixture has no feedback file, so it has
    # nothing to propose and still writes nothing.
    result = cli("tune", cwd=workspace)
    assert result.returncode == 0, result.stderr
    assert "not implemented yet" not in result.stderr
    assert snapshot(workspace) == before, "tune wrote to the tree"

    result = cli("update", cwd=workspace)
    assert result.returncode == 2, result.stderr
    assert "cannot check" in result.stdout
    assert snapshot(workspace) == before, "update wrote to the tree"

    # compact's fixture is inside budget, so it reports clean and still writes nothing.
    result = cli("compact", "--workspace", workspace)
    assert result.returncode == 0, result.stderr
    assert snapshot(workspace) == before, "compact wrote to the tree"


def test_check_and_doctor_write_nothing(cli, workspace):
    before = snapshot(workspace)
    for name in ("check", "doctor"):
        result = cli(name, cwd=workspace)
        assert result.returncode == 0, result.stderr
        assert snapshot(workspace) == before, f"{name} wrote to the tree"


def test_dry_run_is_the_default_in_json(cli, workspace):
    result = cli("update", "--workspace", workspace, "--json")
    payload = json.loads(result.stdout)
    assert payload["mode"] == "dry-run"
    assert result.returncode == 2


def test_apply_is_opt_in_and_refuses_when_the_check_cannot_run(cli, workspace):
    before = snapshot(workspace)
    result = cli("update", "--workspace", workspace, "--apply", "--json")
    payload = json.loads(result.stdout)
    assert payload["mode"] == "apply"
    assert payload["status"] == "cannot-check"
    assert result.returncode == 2
    assert "cannot check the upstream" in result.stderr
    assert snapshot(workspace) == before


def test_workspace_flag_finds_the_fixture_config(cli, workspace):
    result = cli("tune", "--workspace", workspace, "--json")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["workspace"] == str(workspace.resolve())
    assert payload["config"]["instruction_root"] == "POLICY.md"
    assert payload["config"]["changelog"] == "docs/INSTRUCTION-CHANGELOG.md"
    assert payload["config"]["never_compact"] == ["private/"]


def test_ancestor_discovery_finds_the_config_from_a_nested_directory(cli, workspace):
    nested = workspace / "a" / "b"
    nested.mkdir(parents=True)
    result = cli("check", "--json", cwd=nested)
    payload = json.loads(result.stdout)
    assert payload["workspace"] == str(workspace.resolve())
    assert result.returncode == 0


def test_missing_config_exits_2_and_names_what_to_create(cli, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    result = cli("compact", "--workspace", empty)
    assert result.returncode == 2
    assert "digidev.toml" in result.stderr
    assert "not implemented yet" not in result.stderr


def test_workspace_json_is_read_but_never_written(cli, workspace):
    marker = workspace / ".digidev-workspace" / "workspace.json"
    before = marker.read_bytes()
    result = cli("compact", "--workspace", workspace, "--json")
    assert result.returncode == 0
    assert marker.read_bytes() == before
    assert json.loads(result.stdout)["config"]["workspace_json"] == str(marker.resolve())


def test_new_source_carries_no_model_ids_clients_or_secrets():
    # bin/digidev predates this leaf and carries one existing `~/Code` default in
    # survey, which this leaf may not change. The new modules are the product here.
    sources = [
        ROOT / "lib" / "config.py",
        ROOT / "lib" / "cli_workspace.py",
        ROOT / "lib" / "update.py",
        ROOT / "lib" / "tune.py",
    ]
    offenders = []
    for source in sources:
        text = source.read_text(encoding="utf-8")
        for pattern in FORBIDDEN:
            for match in re.finditer(pattern, text, re.IGNORECASE):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{source.name}:{line}: {match.group(0)}")
    assert offenders == [], offenders
