"""Grok's connectors are in the report, from the paths its own guide documents.

The failure this file exists to catch is a silent drop: `facts._rows` returns no
rows for an unknown format and `connectors` only counts a harness whose config
file exists, so a registered-everywhere-else harness whose facts rows are
missing produces a clean, empty report and no error. Every assertion therefore
runs against real files on disk and names the harness and its exact path.
"""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "lib"))

import facts


def write(base, rel, text):
    path = pathlib.Path(base) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path):
    path = tmp_path / "home"
    path.mkdir()
    return path


@pytest.fixture
def repo(tmp_path):
    path = tmp_path / "repo"
    path.mkdir()
    return path


class TestRegistration:
    def test_the_harness_is_named_before_the_pseudo_harness(self):
        assert "grok" in facts.HARNESSES
        assert facts.HARNESSES.index("grok") < facts.HARNESSES.index("agents")

    def test_the_machine_row_is_the_documented_path_and_format(self):
        assert ("grok", ".grok/config.toml", "codex-toml", "mcp") in facts.MACHINE

    def test_the_project_row_is_the_documented_path_and_format(self):
        assert ("grok", ".grok/config.toml", "codex-toml", "mcp") in facts.PROJECT

    def test_the_skill_directory_is_the_documented_one(self):
        assert ("grok", ".grok/skills") in facts.SKILL_DIRS

    def test_the_plugin_directory_is_the_documented_one(self):
        assert ("grok", ".grok/plugins") in facts.PLUGIN_DIRS


class TestConnectors:
    TOML = (
        '[mcp_servers.docs]\n'
        'command = "npx"\n'
        'args = ["-y", "docs-mcp"]\n'
    )

    def test_the_machine_config_contributes_its_servers(self, home, repo):
        write(home, ".grok/config.toml", self.TOML)
        data = facts.connectors(repo, home=home)
        rows = [row for row in data["items"] if row["harness"] == "grok"]
        assert [(row["kind"], row["name"], row["level"]) for row in rows] == [
            ("mcp", "docs", "machine"),
        ]
        assert "grok" in data["harnesses"]

    def test_the_project_config_contributes_its_servers(self, home, repo):
        write(repo, ".grok/config.toml", self.TOML)
        data = facts.connectors(repo, home=home)
        rows = [row for row in data["items"] if row["harness"] == "grok"]
        assert [(row["kind"], row["name"], row["level"]) for row in rows] == [
            ("mcp", "docs", "project"),
        ]
        assert "grok" in data["harnesses"]

    def test_both_levels_appear_and_nothing_is_dropped(self, home, repo):
        write(home, ".grok/config.toml", '[mcp_servers.machine_one]\ncommand = "m1"\n')
        write(repo, ".grok/config.toml", '[mcp_servers.project_one]\ncommand = "p1"\n')
        data = facts.connectors(repo, home=home)
        rows = sorted(
            (row["name"], row["level"])
            for row in data["items"]
            if row["harness"] == "grok"
        )
        assert rows == [("machine_one", "machine"), ("project_one", "project")]
        assert data["errors"] == []

    def test_its_skills_are_rows(self, home, repo):
        write(repo, ".grok/skills/ship/SKILL.md", "---\nname: ship\n---\n# Ship\n")
        data = facts.connectors(repo, home=home)
        rows = [
            row for row in data["items"]
            if row["harness"] == "grok" and row["kind"] == "skill"
        ]
        assert [(row["name"], row["level"]) for row in rows] == [("ship", "project")]
        assert "grok" in data["harnesses"]

    def test_its_plugins_are_found_by_their_manifest(self, home, repo):
        write(repo, ".grok/plugins/demo/plugin.json", '{"name": "demo"}')
        data = facts.connectors(repo, home=home)
        rows = [
            row for row in data["items"]
            if row["harness"] == "grok" and row["kind"] == "plugin"
        ]
        assert [row["name"] for row in rows] == ["demo"]
        assert "grok" in data["harnesses"]
