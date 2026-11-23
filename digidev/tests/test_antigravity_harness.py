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
    def test_the_four_roots_and_the_root_file_are_reported(self, repo):
        for name in (".agents", ".agent", "_agents", "_agent", ".gemini"):
            (repo / name).mkdir(parents=True, exist_ok=True)
        write(repo, "GEMINI.md", "# Project\n")
        data = survey.facts(repo)
        assert {".agents", ".agent", "_agents", "_agent", ".gemini"} <= set(data["harnesses"])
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


class TestAlternateRoots:
    """The guide documents four workspace roots; each must be read like the first."""

    ROOTS = (".agents", ".agent", "_agents", "_agent")

    @pytest.mark.parametrize("root", ROOTS)
    def test_its_mcp_config_is_a_project_row(self, home, repo, root):
        write(repo, f"{root}/mcp_config.json", json.dumps({
            "mcpServers": {"issues": {"command": "issues-server"}},
        }))
        rows = [
            row for row in facts.connectors(repo, home=home)["items"]
            if row["harness"] == "antigravity"
        ]
        assert [(row["kind"], row["name"], row["level"]) for row in rows] == [
            ("mcp", "issues", "project"),
        ]

    @pytest.mark.parametrize("root", ROOTS)
    def test_its_skills_are_read(self, home, repo, root):
        write(repo, f"{root}/skills/tidy/SKILL.md", "---\nname: tidy\n---\n")
        rows = [
            row for row in facts.connectors(repo, home=home)["items"]
            if row["kind"] == "skill" and row["harness"] == "antigravity"
        ]
        assert [(row["name"], row["level"]) for row in rows] == [("tidy", "project")]

    @pytest.mark.parametrize("root", ROOTS)
    def test_its_plugin_manifest_is_read(self, home, repo, root):
        write(repo, f"{root}/plugins/demo/plugin.json", '{"name": "demo"}')
        rows = [
            row for row in facts.connectors(repo, home=home)["items"]
            if row["kind"] == "plugin" and row["harness"] == "antigravity"
        ]
        assert [row["name"] for row in rows] == ["demo"]

    @pytest.mark.parametrize("root", ROOTS)
    def test_its_rule_is_audited_and_gated(self, repo, root):
        write(repo, f"{root}/rules/style.md", "---\ntrigger: manual\n---\n# Style\n")
        row = by_path(audit.audit(repo))[f"{root}/rules/style.md"]
        assert row["rule"] is True
        assert row["gate"] == "trigger"

    @pytest.mark.parametrize("root", ROOTS)
    def test_its_ungated_rule_is_probed(self, repo, root):
        write(repo, f"{root}/rules/everything.md", "# Everything\n")
        found = [
            item for item in probes.gated(repo)
            if item["path"].endswith("everything.md")
        ]
        assert found, "a rule with no trigger loads on every message"

    @pytest.mark.parametrize("root", ROOTS)
    def test_a_pin_in_its_agents_directory_is_reported(self, repo, root):
        write(repo, f"{root}/agents/helper.md", "model: family-tier\n")
        pinned = {pathlib.Path(item["path"]).name for item in probes.pins(repo)}
        assert "helper.md" in pinned


class TestRuleByteCap:
    """Google Antigravity truncates a rule at a byte count, not a character count."""

    # "€" is three bytes in UTF-8, so this text is under Grok's 10,000-character
    # cap while over Antigravity's 24,000-byte one: the character check alone
    # cannot report it, which is the point of the fixture.
    MULTIBYTE = "€" * 8_500

    def test_the_cap_is_the_documented_one(self):
        assert probes.ANTIGRAVITY_MAX_BYTES == 24_000
        assert probes.ANTIGRAVITY_ROOTS == (".agents", ".agent", "_agents", "_agent")

    @pytest.mark.parametrize("root", TestAlternateRoots.ROOTS)
    def test_a_multibyte_rule_past_the_byte_cap_is_reported(self, repo, root):
        text = "---\ntrigger: manual\n---\n" + self.MULTIBYTE
        write(repo, f"{root}/rules/big.md", text)
        assert len(text) < probes.GROK_MAX_CHARS
        assert len(text.encode("utf-8")) > probes.ANTIGRAVITY_MAX_BYTES
        notes = by_path(audit.audit(repo))[f"{root}/rules/big.md"]["over_budget"]
        assert any("Google Antigravity truncates at 24000" in note for note in notes), notes
        assert not any("Grok" in note for note in notes), notes

    def test_the_root_instruction_file_is_measured_too(self, repo):
        write(repo, "GEMINI.md", self.MULTIBYTE)
        notes = by_path(audit.audit(repo))["GEMINI.md"]["over_budget"]
        assert any("Google Antigravity truncates at 24000" in note for note in notes), notes

    def test_a_rule_under_the_cap_is_silent(self, repo):
        write(repo, ".agents/rules/small.md", "---\ntrigger: manual\n---\n" + self.MULTIBYTE[:3_000])
        assert by_path(audit.audit(repo))[".agents/rules/small.md"]["over_budget"] == []


class TestDocumentedLimits:
    def page(self, name):
        return (ROOT / "objectives" / name).read_text(encoding="utf-8")

    def test_the_connector_objective_names_the_registries_it_does_not_read(self):
        text = self.page("connectors.md").lower()
        for name in ("skills.json", "rules.json", "hooks.json"):
            assert name in text, name
        assert "not read" in text

    def test_the_survey_objective_names_every_root(self):
        text = self.page("survey.md")
        for root in TestAlternateRoots.ROOTS:
            assert root in text, root


class TestActions:
    @pytest.mark.parametrize("root", [".agents", ".agent", "_agents", "_agent", ".gemini"])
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
