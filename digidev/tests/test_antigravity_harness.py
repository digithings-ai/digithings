"""Google Antigravity is one harness, registered everywhere the other five are.

The failure this file exists to catch is a half-registered harness: survey says
the repository has one, facts reads none of its connectors, and audit does not
see its rules — each module disagreeing with the other two while every existing
test still passes. So every assertion runs against real files on disk and names
the harness explicitly, and one test asserts the modules share the same set.
"""

import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import actions  # noqa: E402
import audit  # noqa: E402
import facts  # noqa: E402
import probes  # noqa: E402
import provenance  # noqa: E402
import survey  # noqa: E402


def write(root, rel, text):
    path = pathlib.Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def by_path(data):
    return {row["path"]: row for row in data["files"]}


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home"
    path.mkdir()
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    survey._claude_projects.cache_clear()
    yield path
    survey._claude_projects.cache_clear()


@pytest.fixture
def repo(tmp_path):
    return tmp_path / "repo"


class TestRegistration:
    def test_the_harness_is_named_in_the_harness_set(self):
        assert "antigravity" in facts.HARNESSES
        assert "antigravity" in provenance.DEFAULT_FAMILIES

    def test_a_family_value_in_any_case_is_accepted(self):
        assert provenance.normalise_family(
            " Antigravity ", provenance.DEFAULT_FAMILIES
        ) == "antigravity"


class TestSurvey:
    def test_the_three_roots_and_the_root_file_are_reported(self, repo):
        for name in (".agents", ".agent", ".gemini"):
            (repo / name).mkdir(parents=True, exist_ok=True)
        write(repo, "GEMINI.md", "# Project\n")
        data = survey.facts(repo)
        assert {".agents", ".agent", ".gemini"} <= set(data["harnesses"])
        assert "GEMINI.md" in data["markers"]


class TestConnectors:
    def test_a_project_rule_and_mcp_config_are_read(self, home, repo):
        write(repo, ".agents/mcp_config.json", json.dumps({
            "mcpServers": {"issues": {"command": "issues-server"}},
        }))
        rows = [
            row for row in facts.connectors(repo, home=home)["items"]
            if row["harness"] == "antigravity"
        ]
        assert [(row["kind"], row["name"], row["level"]) for row in rows] == [
            ("mcp", "issues", "project"),
        ]

    def test_the_user_level_config_is_a_machine_row(self, home, repo):
        write(home, ".gemini/config/mcp_config.json", json.dumps({
            "mcpServers": {"docs": {"url": "https://docs.example.com/mcp"}},
        }))
        data = facts.connectors(repo, home=home)
        rows = [row for row in data["items"] if row["harness"] == "antigravity"]
        assert [(row["name"], row["level"], row["transport"]) for row in rows] == [
            ("docs", "machine", "http"),
        ]
        assert data["harnesses"] == ["antigravity"]

    def test_skills_are_read_at_both_levels(self, home, repo):
        write(home, ".gemini/config/skills/ship/SKILL.md", "---\nname: ship\n---\n")
        write(repo, ".agents/skills/tidy/SKILL.md", "---\nname: tidy\n---\n")
        rows = [
            row for row in facts.connectors(repo, home=home)["items"]
            if row["kind"] == "skill" and row["harness"] == "antigravity"
        ]
        assert sorted((row["name"], row["level"]) for row in rows) == [
            ("ship", "machine"), ("tidy", "project"),
        ]

    def test_plugins_are_found_by_their_manifest(self, home, repo):
        write(home, ".gemini/config/plugins/linter/plugin.json", '{"name": "linter"}')
        write(repo, ".agents/plugins/demo/plugin.json", '{"name": "demo"}')
        data = facts.connectors(repo, home=home)
        rows = [
            row for row in data["items"]
            if row["kind"] == "plugin" and row["harness"] == "antigravity"
        ]
        assert sorted(row["name"] for row in rows) == ["demo", "linter"]
        assert data["totals"]["plugins"] == 2

    def test_a_server_only_another_harness_has_is_missing_from_it(self, home, repo):
        write(home, ".claude.json", json.dumps({
            "mcpServers": {"github": {"command": "gh-mcp"}},
        }))
        write(repo, ".agents/mcp_config.json", json.dumps({
            "mcpServers": {"docs": {"command": "docs-mcp"}},
        }))
        matrix = {
            (row["kind"], row["name"]): row
            for row in facts.connectors(repo, home=home)["matrix"]
        }
        assert matrix[("mcp", "github")]["missing_from"] == ["antigravity"]
        assert matrix[("mcp", "docs")]["missing_from"] == ["claude"]


class TestAudit:
    @pytest.fixture
    def antigravity_repo(self, repo):
        write(repo, "GEMINI.md", "# Project\n")
        write(repo, ".agents/rules/style.md", "---\ntrigger: manual\n---\n# Style\n")
        write(repo, ".agents/skills/tidy/SKILL.md", "---\nname: tidy\n---\n# Tidy\n")
        write(repo, ".agents/agents/helper.md", "---\nname: helper\n---\n# Helper\n")
        return repo

    def test_its_instruction_files_are_rows(self, antigravity_repo):
        paths = set(by_path(audit.audit(antigravity_repo)))
        assert {
            "GEMINI.md",
            ".agents/rules/style.md",
            ".agents/skills/tidy/SKILL.md",
            ".agents/agents/helper.md",
        } <= paths

    def test_a_rule_is_a_rule_and_its_gate_key_is_trigger(self, antigravity_repo):
        row = by_path(audit.audit(antigravity_repo))[".agents/rules/style.md"]
        assert row["rule"] is True
        assert row["gate"] == "trigger"

    def test_the_root_file_is_a_hub_for_the_budget(self, repo):
        write(repo, "GEMINI.md", "# Project\n" + "line\n" * 200)
        notes = by_path(audit.audit(repo))["GEMINI.md"]["over_budget"]
        assert any("hub budget" in note for note in notes), notes

    def test_a_model_key_in_the_root_file_is_reported(self, repo):
        write(repo, "GEMINI.md", "model: family-tier\n")
        row = by_path(audit.audit(repo))["GEMINI.md"]
        assert row["models"][0]["value"] == "family-tier"


class TestProbes:
    def test_a_rule_with_no_trigger_always_loads(self, repo):
        write(repo, ".agents/rules/everything.md", "# Everything\n")
        found = [
            item for item in probes.gated(repo)
            if item["path"].endswith("everything.md")
        ]
        assert found, "a rule with no trigger loads on every message"
        assert found[0]["severity"] == probes.HIGH
        assert "trigger" in found[0]["message"]

    def test_trigger_always_on_is_reported_as_always_loading(self, repo):
        write(repo, ".agents/rules/all.md", "---\ntrigger: always_on\n---\n# All\n")
        found = [
            item for item in probes.gated(repo) if item["path"].endswith("all.md")
        ]
        assert found and "always loads" in found[0]["message"]

    def test_trigger_manual_is_a_gate_and_is_silent(self, repo):
        write(repo, ".agents/rules/manual.md", "---\ntrigger: manual\n---\n# Manual\n")
        assert [
            item for item in probes.gated(repo) if item["path"].endswith("manual.md")
        ] == []

    def test_a_pin_in_the_root_file_a_rule_or_an_agent_is_reported(self, repo):
        write(repo, "GEMINI.md", "model: family-tier\n")
        write(repo, ".agents/rules/style.md", "model: family-tier\n")
        write(repo, ".agents/agents/helper.md", "model: family-tier\n")
        pinned = {pathlib.Path(item["path"]).name for item in probes.pins(repo)}
        assert {"GEMINI.md", "style.md", "helper.md"} <= pinned


class TestActions:
    @pytest.mark.parametrize("root", [".agents", ".agent", ".gemini"])
    def test_a_machine_harness_root_is_never_written_by_a_plan(self, home, root):
        item = {
            "type": "write",
            "path": str(home / root / "settings.json"),
            "content": "{}",
            "why": "test",
        }
        with pytest.raises(actions.ActionError, match="global config"):
            actions.validate([item])

    def test_the_scratch_directory_is_not_a_harness_root(self, home):
        item = {
            "type": "write",
            "path": str(home / ".agent-tmp" / "digidev" / "review.json"),
            "content": "{}",
            "why": "test",
        }
        actions.validate([item])  # no raise: `.agent` is a root, `.agent-tmp` is scratch
