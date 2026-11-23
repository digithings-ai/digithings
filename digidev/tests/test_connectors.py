"""Connector inventory over a fake home and a fake repo. Never the developer's real config."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))

import facts


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    write(h / ".claude.json", json.dumps({
        "mcpServers": {"github": {"type": "http", "url": "https://u:pw@api.example.com/mcp?token=abc",
                                  "headers": {"Authorization": "Bearer SECRET"}}},
    }))
    write(h / ".claude" / "settings.json", json.dumps({"enabledPlugins": {"review@market": True, "off@market": False}}))
    write(h / ".cursor" / "mcp.json", json.dumps({"mcpServers": {"github": {"url": "https://api.example.com/mcp"},
                                                              "docs": {"command": "/usr/bin/npx", "args": ["-y", "pkg", "--key", "SECRET"],
                                                                       "env": {"DOCS_TOKEN": "SECRET"}}}}))
    write(h / ".codex" / "config.toml", '[mcp_servers.docs]\ncommand = "npx"\nargs = ["pkg"]\n')
    write(h / ".claude" / "skills" / "tidy" / "SKILL.md", "---\nname: tidy\n---\n")
    write(h / ".codex" / "skills" / "plan" / "SKILL.md", "x")
    write(h / ".gemini" / "config" / "mcp_config.json", json.dumps({
        "mcpServers": {"docs": {"url": "https://api.example.com/docs"}},
    }))
    write(h / ".gemini" / "config" / "plugins" / "linter" / "plugin.json", '{"name": "linter"}')
    return h


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    write(r / ".mcp.json", json.dumps({"mcpServers": {"issues": {"command": "issues-server"}}}))
    write(r / "opencode.json", '// comment\n{"mcp": {"issues": {"type": "local", "command": ["issues-server"]}}, "plugin": ["x-plugin"]}\n')
    write(r / ".agents" / "skills" / "tidy" / "SKILL.md", "---\nname: tidy\n---\n")
    return r


def test_machine_and_project_rows_are_separated(home, repo):
    data = facts.connectors(repo, home=home)
    levels = {(row["name"], row["harness"]): row["level"] for row in data["items"] if row["kind"] == "mcp"}
    assert levels[("github", "claude")] == "machine"
    assert levels[("issues", "claude")] == "project"
    assert levels[("issues", "opencode")] == "project"
    assert levels[("docs", "antigravity")] == "machine"


def test_no_credential_value_is_ever_reported(home, repo):
    text = facts.to_json(facts.connectors(repo, home=home))
    for leaked in ("SECRET", "pw@", "token=abc", "--key"):
        assert leaked not in text, leaked
    row = next(r for r in facts.connectors(repo, home=home)["items"] if r["name"] == "docs" and r["harness"] == "cursor")
    assert row["env_keys"] == ["DOCS_TOKEN"] and row["program"] == "npx"


def test_an_mcp_gap_is_a_fact_a_plugin_never_has_one(home, repo):
    matrix = {(row["kind"], row["name"]): row for row in facts.connectors(repo, home=home)["matrix"]}
    assert matrix[("mcp", "github")]["missing_from"] == ["antigravity", "codex", "opencode"]
    assert matrix[("mcp", "docs")]["missing_from"] == ["claude", "opencode"]
    assert matrix[("plugin", "review@market")]["missing_from"] == []


def test_a_skill_gap_only_counts_harnesses_that_keep_skills(home, repo):
    matrix = {(row["kind"], row["name"]): row for row in facts.connectors(repo, home=home)["matrix"]}
    assert matrix[("skill", "tidy")]["harnesses"] == ["agents", "antigravity", "claude"]
    assert matrix[("skill", "tidy")]["missing_from"] == ["codex"]


def test_a_disabled_plugin_is_reported_as_disabled(home, repo):
    rows = {row["name"]: row for row in facts.connectors(repo, home=home)["items"] if row["kind"] == "plugin"}
    assert rows["off@market"]["enabled"] is False and rows["review@market"]["enabled"] is True


def test_claude_keeps_project_servers_in_the_home_file(home, repo):
    data = json.loads((home / ".claude.json").read_text())
    data["projects"] = {str(repo.resolve()): {"mcpServers": {"private": {"command": "p"}}}}
    (home / ".claude.json").write_text(json.dumps(data))
    rows = [r for r in facts.connectors(repo, home=home)["items"] if r["name"] == "private"]
    assert rows and rows[0]["level"] == "project (kept in home)"


def test_a_broken_file_is_an_error_row_not_a_crash(home, repo):
    (home / ".cursor" / "mcp.json").write_text("{not json")
    data = facts.connectors(repo, home=home)
    assert data["totals"]["errors"] == 1
    assert data["errors"][0]["source"].endswith("mcp.json")


def test_an_empty_home_is_an_empty_inventory(tmp_path):
    data = facts.connectors(tmp_path / "r", home=tmp_path / "h")
    assert data["items"] == [] and data["harnesses"] == []


def test_inventory_writes_nothing(home, repo):
    before = sorted(str(p) for p in list(home.rglob("*")) + list(repo.rglob("*")))
    facts.connectors(repo, home=home)
    assert sorted(str(p) for p in list(home.rglob("*")) + list(repo.rglob("*"))) == before


@pytest.mark.parametrize(
    "command, program",
    [
        ("npx -y pkg --key SECRET", "npx"),
        ("/usr/local/bin/server --token=SECRET", "server"),
        ('"unterminated SECRET', "(redacted)"),
        ("TOKEN=SECRET run", "(redacted)"),
        (["/opt/bin/tool", "SECRET"], "tool"),
        ("", ""),
    ],
)
def test_a_command_string_never_leaks_its_arguments(command, program):
    assert facts._program(command) == program


def test_a_url_keeps_only_scheme_host_and_port():
    assert facts._safe_url("https://u:p@mcp.example.com:8443/v1/sk-SECRET/mcp?k=SECRET") == "https://mcp.example.com:8443"
