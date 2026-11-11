"""Every fact `audit` reports gets a real file that makes it true.

The fixtures are directories on disk, not mocks of `audit`'s own helpers: the
module's whole job is reading files it did not write, so a test that hands it a
pre-parsed structure would prove nothing about the part that can go wrong.

Two properties are asserted that a normal unit test would skip, because they are
the promises this module makes:
  - it is read-only, proved by a before/after snapshot of the tree;
  - it never crashes on a file it cannot read, proved with a binary file, a
    broken symlink and a permission-denied file.
"""

import json
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import audit  # noqa: E402


def write(repo, rel, text, mode=None):
    path = pathlib.Path(repo) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mode is not None:
        path.chmod(mode)
    return path


def clean_repo(tmp_path):
    """A repository with one of each instruction file and no old-kit trace."""
    repo = tmp_path / "clean"
    write(repo, "AGENTS.md", (
        "# Project\n\n"
        "Read `docs/agents/quality.md` before editing.\n\n"
        "- Run `make test` before you commit.\n"
        "- Work lands through a pull request.\n"
    ))
    write(repo, "CLAUDE.md", "@AGENTS.md\n")
    write(repo, ".cursorrules", "Prefer small diffs and run the tests before you push.\n")
    write(repo, ".cursor/rules/python.mdc", (
        "---\n"
        "description: Python style\n"
        "globs:\n"
        '  - "**/*.py"\n'
        "---\n"
        "# Python\n\n"
        "Use `pathlib`. Keep functions short and name things for what they do.\n"
    ))
    write(repo, ".claude/rules/tests.md", (
        "---\n"
        "paths:\n"
        '  - "tests/**"\n'
        "---\n"
        "# Tests\n\n"
        "Every bug fix lands with a test that fails without the fix.\n"
    ))
    write(repo, ".claude/agents/reviewer.md", (
        "---\n"
        "name: reviewer\n"
        "description: Reviews a diff with fresh context\n"
        "model: inherit\n"
        "---\n"
        "# Reviewer\n\n"
        "Read the diff, not the summary. Report findings with a file and a line.\n"
    ))
    write(repo, ".opencode/agent/scout.md", (
        "---\n"
        "description: Reads widely, reports findings\n"
        "---\n"
        "# Scout\n\n"
        "Read far more than you write. Report paths and line numbers.\n"
    ))
    write(repo, ".mcp.json", '{"mcpServers": {"docs": {"command": "npx"}}}\n')
    write(repo, ".agent-tmp/digidev/review.json", '{"head": "abc", "findings": []}\n')
    write(repo, "Makefile", ".PHONY: test\ntest:\n\tpytest -q\n")
    return repo


def by_path(data):
    return {row["path"]: row for row in data["files"]}


class TestClean:
    def test_every_instruction_file_gets_one_row(self, tmp_path):
        data = audit.audit(clean_repo(tmp_path))
        assert data["exists"] is True
        assert set(by_path(data)) == {
            ".agent-tmp/digidev/review.json",
            ".claude/agents/reviewer.md",
            ".claude/rules/tests.md",
            ".cursor/rules/python.mdc",
            ".cursorrules",
            ".mcp.json",
            ".opencode/agent/scout.md",
            "AGENTS.md",
            "CLAUDE.md",
        }

    def test_a_clean_repo_reports_no_leftovers_and_no_duplicates(self, tmp_path):
        data = audit.audit(clean_repo(tmp_path))
        assert data["leftovers"] == []
        assert data["duplicates"] == []

    def test_a_file_outside_the_instruction_set_is_not_listed(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "README.md", "# Readme\n\n" + "prose " * 40)
        assert "README.md" not in by_path(audit.audit(repo))

    def test_a_directory_is_not_a_row(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".opencode" / "empty").mkdir()
        assert ".opencode/empty" not in by_path(audit.audit(repo))

    def test_plugin_files_are_not_instruction_files(self, tmp_path):
        # An opencode plugin is code the harness runs, not text an agent reads.
        # Counting it as an instruction file inflated a real repo to 36 rows.
        repo = clean_repo(tmp_path)
        write(repo, ".opencode/plugins/real.js", "export const A = 1;\n")
        write(repo, ".opencode/goals/state.json", '{"goal": "x"}\n')
        paths = set(by_path(audit.audit(repo)))
        assert ".opencode/agent/scout.md" in paths
        assert ".opencode/plugins/real.js" not in paths
        assert ".opencode/goals/state.json" not in paths

    def test_rows_are_sorted_by_path(self, tmp_path):
        paths = [row["path"] for row in audit.audit(clean_repo(tmp_path))["files"]]
        assert paths == sorted(paths)

    def test_inherit_is_not_a_model_id(self, tmp_path):
        row = by_path(audit.audit(clean_repo(tmp_path)))['.claude/agents/reviewer.md']
        assert row["models"] == []

    def test_size_and_line_count_come_from_the_file(self, tmp_path):
        repo = clean_repo(tmp_path)
        row = by_path(audit.audit(repo))["CLAUDE.md"]
        assert row["bytes"] == (repo / "CLAUDE.md").stat().st_size
        assert row["lines"] == 1

    def test_totals_count_what_the_rows_hold(self, tmp_path):
        data = audit.audit(clean_repo(tmp_path))
        assert data["totals"]["files"] == len(data["files"])
        assert data["totals"]["gated"] == 2
        assert data["totals"]["ungated"] == 1
        assert data["totals"]["binary"] == 0
        assert data["totals"]["leftovers"] == 0
        assert data["totals"]["old_kit_markers"] == 0

    def test_one_file_can_be_audited_on_its_own(self, tmp_path):
        repo = clean_repo(tmp_path)
        row = audit.file_facts(repo, repo / "AGENTS.md")
        assert row["path"] == "AGENTS.md"
        assert set(row) == set(audit.ROW_KEYS)


class TestShape:
    def test_every_row_carries_every_key(self, tmp_path):
        for row in audit.audit(clean_repo(tmp_path))["files"]:
            assert set(row) == set(audit.ROW_KEYS)

    def test_the_report_serialises(self, tmp_path):
        data = audit.audit(clean_repo(tmp_path))
        assert json.loads(audit.to_json(data))["totals"]["files"] == len(data["files"])

    def test_no_field_is_a_verdict(self):
        for word in ("severity", "verdict", "stale", "unused", "delete"):
            assert word not in audit.ROW_KEYS


class TestGates:
    def test_a_rule_with_globs_reports_the_gate_key(self, tmp_path):
        row = by_path(audit.audit(clean_repo(tmp_path)))[".cursor/rules/python.mdc"]
        assert row["rule"] is True
        assert row["gate"] == "globs"

    def test_a_rule_with_paths_reports_the_gate_key(self, tmp_path):
        row = by_path(audit.audit(clean_repo(tmp_path)))[".claude/rules/tests.md"]
        assert row["gate"] == "paths"

    def test_an_ungated_rule_is_reported_as_ungated(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".cursor/rules/everything.mdc", "# Everything\n\nApplies to all files.\n")
        data = audit.audit(repo)
        row = by_path(data)[".cursor/rules/everything.mdc"]
        assert row["rule"] is True
        assert row["gate"] == ""
        assert data["totals"]["ungated"] == 2

    def test_always_apply_is_its_own_field_not_a_gate(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".cursor/rules/all.mdc", "---\nalwaysApply: true\n---\n# All\n\nEvery file.\n")
        row = by_path(audit.audit(repo))[".cursor/rules/all.mdc"]
        assert row["always_apply"] is True
        assert row["gate"] == ""

    def test_a_hub_is_not_a_rule(self, tmp_path):
        row = by_path(audit.audit(clean_repo(tmp_path)))["AGENTS.md"]
        assert row["rule"] is False


class TestModels:
    def test_a_model_key_is_reported_with_its_line(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".claude/agents/worker.md", (
            "---\nname: worker\ndescription: Implements one leaf\nmodel: openai/gpt-5-codex\n---\nbody\n"
        ))
        models = by_path(audit.audit(repo))[".claude/agents/worker.md"]["models"]
        assert models == [{"line": 4, "value": "openai/gpt-5-codex", "where": "model key"}]

    def test_a_model_id_in_prose_is_reported(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "AGENTS.md", "# Project\n\nReview runs on claude-sonnet-4-5 today.\n")
        models = by_path(audit.audit(repo))["AGENTS.md"]["models"]
        assert [(item["value"], item["where"]) for item in models] == [
            ("claude-sonnet-4-5", "prose")
        ]

    def test_totals_count_every_id(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".claude/agents/worker.md", "---\nmodel: gpt-5-codex\n---\nbody\n")
        assert audit.audit(repo)["totals"]["models"] == 1


class TestGenerated:
    def test_a_generator_header_names_the_generator(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".claude/agents/made.md", (
            "---\nname: made\n---\n"
            "<!-- Generated by scripts/agents_init.py from agents.yml — do not edit. -->\n"
            "# Made\n\nbody\n"
        ))
        row = by_path(audit.audit(repo))[".claude/agents/made.md"]
        assert row["generated_by"] == "scripts/agents_init.py"
        assert row["foreign"] is True

    def test_our_own_header_is_a_generator_but_not_foreign(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "CLAUDE.md", "<!-- generated by digidev -->\n# Project\n\n@AGENTS.md\n")
        row = by_path(audit.audit(repo))["CLAUDE.md"]
        assert row["generated_by"] == "digidev"
        assert row["foreign"] is False

    def test_prose_below_the_header_is_not_a_generator(self, tmp_path):
        repo = clean_repo(tmp_path)
        body = "\n".join(f"line {number}" for number in range(1, 30))
        write(repo, ".claude/agents/down.md", f"---\nname: down\n---\n{body}\nThis was generated by a script once.\n")
        assert by_path(audit.audit(repo))[".claude/agents/down.md"]["generated_by"] == ""


class TestDuplicates:
    def test_identical_files_are_one_group(self, tmp_path):
        repo = clean_repo(tmp_path)
        text = "# Shared\n\n" + "The same paragraph, kept twice for no reason at all.\n"
        write(repo, ".claude/agents/twin-a.md", text)
        write(repo, ".claude/agents/twin-b.md", text)
        data = audit.audit(repo)
        assert data["duplicates"] == [{
            "kind": "identical text",
            "chars": len(text.strip()),
            "paths": [".claude/agents/twin-a.md", ".claude/agents/twin-b.md"],
        }]

    def test_each_duplicate_names_the_other(self, tmp_path):
        repo = clean_repo(tmp_path)
        text = "# Shared\n\n" + "The same paragraph, kept twice for no reason at all.\n"
        write(repo, ".claude/agents/twin-a.md", text)
        write(repo, ".claude/agents/twin-b.md", text)
        rows = by_path(audit.audit(repo))
        assert rows[".claude/agents/twin-a.md"]["duplicates"] == [
            {"path": ".claude/agents/twin-b.md", "kind": "identical text"}
        ]

    def test_an_md_and_mdc_twin_shares_a_body_not_a_file(self, tmp_path):
        repo = clean_repo(tmp_path)
        body = (
            "# Database\n\n"
            "Migrations are additive. Never drop a column in the same release that\n"
            "stops writing to it, because a rolling deploy runs both versions at\n"
            "once and the old one still reads the column it is about to lose.\n"
        )
        write(repo, ".claude/rules/database.md", f"---\npaths:\n  - \"migrations/**\"\n---\n{body}")
        write(repo, ".cursor/rules/database.mdc", f"---\nglobs:\n  - \"migrations/**\"\n---\n{body}")
        groups = audit.audit(repo)["duplicates"]
        assert groups == [{
            "kind": "same body",
            "chars": len(body.strip()),
            "paths": [".claude/rules/database.md", ".cursor/rules/database.mdc"],
        }]

    def test_tiny_files_are_not_a_duplicate(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".claude/agents/a.md", "# A\n")
        write(repo, ".claude/agents/b.md", "# A\n")
        assert audit.audit(repo)["duplicates"] == []

    def test_a_file_is_not_its_own_duplicate(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".claude/agents/one.md", "# One\n\n" + "A single long paragraph that appears nowhere else.\n")
        data = audit.audit(repo)
        assert data["duplicates"] == []
        assert by_path(data)[".claude/agents/one.md"]["duplicates"] == []


class TestOldKit:
    def old_kit_repo(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "agents.yml", "agents:\n  - name: reviewer\n")
        write(repo, "docs/scoring/rubric.md", "# Rubric\n")
        write(repo, "integrations/github.py", "print('hook')\n")
        write(repo, "scripts/score.py", "print(0)\n")
        write(repo, "install.sh", "#!/bin/sh\necho install\n")
        write(repo, "templates/claude/AGENTS.md", "# Template\n")
        write(repo, ".digidev/env.mk", "DIGIDEV_DIR := /Users/someone/Code/digidev\nexport DIGIDEV_DIR\n")
        write(repo, "Makefile.digidev", "dd-score:\n\techo score\n")
        write(repo, "Makefile", "include Makefile.digidev\n\ndd-review:\n\techo review\n")
        write(repo, "AGENTS.md", "# Old\n\nEdit `Makefile.digidev` instead.\nSee `docs/scoring/rubric.md`.\n")
        return repo

    def test_every_old_kit_path_is_listed(self, tmp_path):
        paths = {item["path"] for item in audit.audit(self.old_kit_repo(tmp_path))["leftovers"]}
        assert paths == {
            ".digidev/env.mk",
            "Makefile",
            "Makefile.digidev",
            "agents.yml",
            "docs/scoring",
            "install.sh",
            "integrations",
            "scripts/score.py",
            "templates/claude",
        }

    def test_an_absolute_digidev_dir_is_reported_verbatim(self, tmp_path):
        leftovers = {item["path"]: item for item in audit.audit(self.old_kit_repo(tmp_path))["leftovers"]}
        assert "DIGIDEV_DIR is absolute: /Users/someone/Code/digidev" in leftovers[".digidev/env.mk"]["notes"]

    def test_a_directory_leftover_says_how_many_entries(self, tmp_path):
        leftovers = {item["path"]: item for item in audit.audit(self.old_kit_repo(tmp_path))["leftovers"]}
        assert leftovers["integrations"]["kind"] == "dir"
        assert leftovers["integrations"]["notes"] == ["1 entries"]

    def test_a_makefile_that_includes_the_old_fragment_says_so(self, tmp_path):
        leftovers = {item["path"]: item for item in audit.audit(self.old_kit_repo(tmp_path))["leftovers"]}
        notes = " | ".join(leftovers["Makefile"]["notes"])
        assert "includes the old kit's fragment on line 1: include Makefile.digidev" in notes

    def test_a_dd_target_is_reported_with_its_line(self, tmp_path):
        leftovers = {item["path"]: item for item in audit.audit(self.old_kit_repo(tmp_path))["leftovers"]}
        assert "dd- target on line 3: dd-review" in leftovers["Makefile"]["notes"]
        assert "dd- target on line 1: dd-score" in leftovers["Makefile.digidev"]["notes"]

    def test_markers_inside_an_instruction_file_get_their_own_row_fact(self, tmp_path):
        data = audit.audit(self.old_kit_repo(tmp_path))
        row = by_path(data)["AGENTS.md"]
        assert row["old_kit"] == [
            {"marker": "Makefile.digidev", "line": 3},
            {"marker": "docs/scoring", "line": 4},
        ]
        assert data["totals"]["old_kit_markers"] == 2
        assert data["totals"]["leftovers"] == len(data["leftovers"])

    def test_a_pre_digidev_backup_is_a_leftover(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "CLAUDE.md.pre-digidev", "@AGENTS.md\n")
        paths = [item["path"] for item in audit.audit(repo)["leftovers"]]
        assert paths == ["CLAUDE.md.pre-digidev"]

    def test_dd_is_not_matched_inside_a_word(self):
        assert audit._old_kit("add-on helpers\n") == []
        assert audit._old_kit("dd-review:\n\techo\n") == [{"marker": "dd- target", "line": 1}]


class TestBrokenFiles:
    def test_a_binary_file_gets_a_row_and_does_not_crash(self, tmp_path):
        repo = clean_repo(tmp_path)
        blob = repo / ".claude" / "agents" / "blob.md"
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(b"\x00\x01\x02\xff\xfe\x00binary\n")
        data = audit.audit(repo)
        row = by_path(data)[".claude/agents/blob.md"]
        assert row["binary"] is True
        assert row["bytes"] == len(blob.read_bytes())
        assert data["totals"]["binary"] == 1
        assert json.loads(audit.to_json(data))["exists"] is True

    def test_invalid_utf8_without_a_nul_is_still_binary(self, tmp_path):
        repo = clean_repo(tmp_path)
        path = repo / ".claude" / "agents" / "latin.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"caf\xe9\n")
        row = by_path(audit.audit(repo))[".claude/agents/latin.md"]
        assert row["binary"] is True
        assert row["lines"] == 1

    def test_a_broken_symlink_is_skipped_not_fatal(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".opencode" / "links").mkdir()
        os.symlink("/definitely/not/here", repo / ".opencode" / "links" / "gone.md")
        data = audit.audit(repo)
        assert ".opencode/links/gone.md" not in by_path(data)
        assert data["exists"] is True

    @pytest.mark.skipif(os.geteuid() == 0, reason="root can read anything")
    def test_an_unreadable_file_is_reported_not_raised(self, tmp_path):
        repo = clean_repo(tmp_path)
        path = write(repo, "AGENTS.md", "# Project\n\n" + "text\n" * 20)
        size = path.stat().st_size
        path.chmod(0o000)
        data = audit.audit(repo)
        row = by_path(data)["AGENTS.md"]
        assert row["error"].startswith("PermissionError")
        assert row["bytes"] == size
        assert data["totals"]["unreadable"] == 1
        path.chmod(0o644)

    def test_a_json_file_that_does_not_parse_is_only_a_file(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".mcp.json", '{"mcpServers": {invalid\n')
        row = by_path(audit.audit(repo))[".mcp.json"]
        assert row["error"] == ""
        assert row["lines"] == 1


class TestMissingRepo:
    def test_a_missing_directory_is_a_fact_not_an_exception(self, tmp_path):
        data = audit.audit(tmp_path / "nowhere")
        assert data["exists"] is False
        assert data["files"] == []
        assert data["leftovers"] == []
        assert data["duplicates"] == []
        assert data["totals"]["files"] == 0

    def test_a_file_path_is_not_a_repository(self, tmp_path):
        path = tmp_path / "AGENTS.md"
        path.write_text("# Project\n", encoding="utf-8")
        assert audit.audit(path)["exists"] is False

    def test_an_empty_directory_is_clean_and_empty(self, tmp_path):
        repo = tmp_path / "empty"
        repo.mkdir()
        data = audit.audit(repo)
        assert data["exists"] is True
        assert data["files"] == []


class TestReadOnly:
    def snapshot(self, repo):
        state = {}
        for path in sorted(pathlib.Path(repo).rglob("*")):
            if path.is_file():
                stat = path.stat()
                state[path.relative_to(repo).as_posix()] = (stat.st_size, stat.st_mtime_ns, stat.st_mode)
        return state

    def test_audit_changes_nothing_on_disk(self, tmp_path):
        repo = clean_repo(tmp_path)
        before = self.snapshot(repo)
        audit.audit(repo)
        assert self.snapshot(repo) == before

    def test_audit_creates_no_files(self, tmp_path):
        repo = clean_repo(tmp_path)
        before = set(self.snapshot(repo))
        audit.audit(repo)
        assert set(self.snapshot(repo)) == before


class TestBudget:
    def test_a_long_hub_reports_both_numbers(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, "AGENTS.md", "# Project\n\n" + "line\n" * 198)
        notes = by_path(audit.audit(repo))["AGENTS.md"]["over_budget"]
        assert notes == ["200 lines; the hub budget is 150"]

    def test_a_short_file_is_not_past_any_limit(self, tmp_path):
        assert by_path(audit.audit(clean_repo(tmp_path)))["CLAUDE.md"]["over_budget"] == []

    def test_a_large_file_no_harness_loads_as_instructions_is_not_measured(self, tmp_path):
        repo = clean_repo(tmp_path)
        write(repo, ".opencode/plugins/big.js", "// padding\n" * 2000)
        assert ".opencode/plugins/big.js" not in by_path(audit.audit(repo))

    def test_a_rule_past_the_grok_limit_says_so(self, tmp_path):
        repo = clean_repo(tmp_path)
        path = write(repo, ".claude/rules/big.md", "---\npaths:\n  - '**/*'\n---\n" + "word " * 2100)
        chars = len(path.read_text(encoding="utf-8"))
        assert by_path(audit.audit(repo))[".claude/rules/big.md"]["over_budget"] == [
            f"{chars} characters; Grok reads at most 10000"
        ]
