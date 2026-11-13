"""Each probe gets a fixture that trips it, and one clean fixture proves silence.

A probe that fires on everything is ignored; one that fires on nothing is
decoration. These tests assert facts, not exit codes: the module has no opinion
about whether a repository is good.
"""

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import probes  # noqa: E402


def clean_repo(tmp_path):
    repo = tmp_path / "clean"
    (repo / "docs" / "agents").mkdir(parents=True)
    (repo / "docs" / "agents" / "quality.md").write_text("# Quality\n", encoding="utf-8")
    (repo / "AGENTS.md").write_text(
        "# AGENTS.md\n\nSee `docs/agents/quality.md`.\n", encoding="utf-8"
    )
    (repo / ".claude" / "rules").mkdir(parents=True)
    (repo / ".claude" / "rules" / "python.md").write_text(
        "---\npaths:\n  - '**/*.py'\n---\n# Python\n", encoding="utf-8"
    )
    (repo / ".claude" / "agents").mkdir(parents=True)
    (repo / ".claude" / "agents" / "reviewer.md").write_text(
        "---\nname: reviewer\nmodel: inherit\n---\nbody\n", encoding="utf-8"
    )
    return repo


def messages(findings):
    return " | ".join(item["message"] for item in findings)


class TestShape:
    def test_a_finding_carries_four_keys(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\nSee `docs/agents/gone.md`.\n", encoding="utf-8")
        found = probes.stale(repo)
        assert len(found) == 1
        assert set(found[0]) == {"probe", "severity", "message", "path"}

    def test_every_finding_names_its_probe(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\nSee `docs/agents/gone.md`.\n", encoding="utf-8")
        for item in probes.run(repo):
            assert item["probe"] in {name for name, _ in probes.PROBES}


class TestClean:
    def test_clean_fixture_has_no_findings(self, tmp_path):
        assert probes.run(clean_repo(tmp_path)) == []

    def test_missing_files_are_not_findings(self, tmp_path):
        bare = tmp_path / "bare"
        bare.mkdir()
        assert probes.run(bare) == []


class TestGated:
    def test_claude_rule_without_paths(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".claude" / "rules" / "x.md").write_text("# no frontmatter\n", encoding="utf-8")
        found = probes.gated(repo)
        assert [item["message"] for item in found] == [
            "rule has no paths gate, so it always loads"
        ]
        assert found[0]["severity"] == "high"

    def test_cursor_rule_without_globs(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".cursor" / "rules").mkdir(parents=True)
        (repo / ".cursor" / "rules" / "x.mdc").write_text(
            "---\ndescription: x\n---\nbody\n", encoding="utf-8"
        )
        assert "no globs gate" in messages(probes.gated(repo))

    def test_always_apply_true(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".claude" / "rules" / "x.md").write_text(
            "---\npaths:\n  - '**/*.py'\nalwaysApply: true\n---\nbody\n", encoding="utf-8"
        )
        assert "alwaysApply: true" in messages(probes.gated(repo))

    def test_gated_rule_is_clean(self, tmp_path):
        assert probes.gated(clean_repo(tmp_path)) == []


class TestBudget:
    def test_hub_over_the_line_target(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n" + "line\n" * 200, encoding="utf-8")
        found = probes.budget(repo)
        assert any("target is under 150" in item["message"] for item in found)
        assert all(item["severity"] == "medium" for item in found)

    def test_hub_over_the_size_cap(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n" + "x" * 40000 + "\n", encoding="utf-8")
        found = probes.budget(repo)
        assert any("truncates" in item["message"] for item in found)
        assert any(item["severity"] == "high" for item in found)

    def test_budget_is_clean(self, tmp_path):
        assert probes.budget(clean_repo(tmp_path)) == []


class TestStale:
    def test_pointer_to_a_missing_file(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\nSee `docs/agents/gone.md`.\n", encoding="utf-8")
        found = probes.stale(repo)
        assert len(found) == 1
        assert "docs/agents/gone.md, which does not exist" in found[0]["message"]

    def test_pointer_outside_the_agents_dir_is_ignored(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\nSee `docs/other/gone.md`.\n", encoding="utf-8")
        assert probes.stale(repo) == []


class TestPins:
    def test_pinned_agent(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".claude" / "agents" / "x.md").write_text(
            "---\nname: x\nmodel: sonnet\n---\nbody\n", encoding="utf-8"
        )
        found = probes.pins(repo)
        assert len(found) == 1
        assert "model pinned on line 3" in found[0]["message"]

    def test_pinned_root_instruction_file(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "CLAUDE.md").write_text("model: opus-4\n", encoding="utf-8")
        assert "model pinned" in messages(probes.pins(repo))

    def test_pinned_rule(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".claude" / "rules" / "x.md").write_text(
            "---\npaths:\n  - '**/*.py'\nmodel: haiku\n---\nbody\n", encoding="utf-8"
        )
        assert "model pinned" in messages(probes.pins(repo))

    def test_inherit_is_not_a_pin(self, tmp_path):
        assert probes.pins(clean_repo(tmp_path)) == []


class TestSecrets:
    def test_literal_secret_in_the_profile(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".digidev").mkdir()
        (repo / ".digidev" / "profile.yml").write_text("api_key: placeholder\n", encoding="utf-8")
        found = probes.secrets(repo)
        assert len(found) == 1
        assert "literal secret" in found[0]["message"]

    def test_env_reference_is_not_a_secret(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".digidev").mkdir()
        (repo / ".digidev" / "profile.yml").write_text("api_key: env:API_KEY\n", encoding="utf-8")
        assert probes.secrets(repo) == []

    def test_commented_line_is_not_a_secret(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".digidev").mkdir()
        (repo / ".digidev" / "profile.yml").write_text("# api_key: placeholder\n", encoding="utf-8")
        assert probes.secrets(repo) == []


class TestCredentialScan:
    def test_pem_private_key(self):
        assert "PEM" in probes.credential("key.pem", "-----BEGIN RSA PRIVATE KEY-----\nabc\n")

    def test_url_userinfo(self):
        assert "userinfo" in probes.credential("cfg.yml", "url: https://user:s3cret@host/path\n")

    def test_npmrc_auth_token_not_skipped_as_comment(self):
        line = "//registry.npmjs.org/:_authToken=npm_live_abc\n"
        assert "secrets" in probes.credential(".npmrc", line)

    def test_json_authorization_bearer(self):
        body = json.dumps({"headers": {"Authorization": "Bearer ghp_abc123"}})
        assert "credential" in probes.credential("cfg.json", body)

    def test_shell_script_with_secret_is_scanned(self):
        assert "secrets" in probes.credential("setup.sh", "export API_TOKEN=sk-live-abc\n")


class TestMcp:
    def test_embedded_credential(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".mcp.json").write_text(
            json.dumps({"mcpServers": {"x": {"command": "npx", "env": {"API_TOKEN": "placeholder"}}}}),
            encoding="utf-8",
        )
        found = probes.mcp(repo)
        assert len(found) == 1
        assert "embeds API_TOKEN instead of referencing it" in found[0]["message"]

    def test_referenced_credential_is_clean(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".mcp.json").write_text(
            json.dumps({"mcpServers": {"x": {"env": {"API_TOKEN": "${API_TOKEN}"}}}}),
            encoding="utf-8",
        )
        assert probes.mcp(repo) == []

    def test_unparseable_config(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".mcp.json").write_text("{not json", encoding="utf-8")
        found = probes.mcp(repo)
        assert len(found) == 1
        assert "does not parse" in found[0]["message"]


class TestCommands:
    def test_a_make_target_the_makefile_lacks_is_reported(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "Makefile").write_text("test:\n\tpytest\nVAR := x\ngate lint: deps\n\ttrue\n")
        (repo / "AGENTS.md").write_text("# A\n\n`make test` `make gate` `make lint` `make review-gate` `make VAR`\n")
        found = probes.commands(repo)
        assert [item["message"] for item in found] == [
            "AGENTS.md names `make VAR`; no Makefile defines it",
            "AGENTS.md names `make review-gate`; no Makefile defines it",
        ]

    def test_no_makefile_at_all_is_reported(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# A\n\nRun `make test`.\n")
        assert "there is no Makefile" in messages(probes.commands(repo))

    def test_a_target_in_an_included_mk_file_counts(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "Makefile").write_text("include tools.mk\n")
        (repo / "tools.mk").write_text("review-gate:\n\tpython3 .digidev/gate.py\n")
        (repo / "AGENTS.md").write_text("# A\n\n`make review-gate`\n")
        assert probes.commands(repo) == []


class TestHeadings:
    def test_two_documents_glued_together_are_reported(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\nold\n\n# AGENTS.md — x\n\nnew\n")
        found = probes.headings(repo)
        assert len(found) == 1 and "lines 1, 5" in found[0]["message"]

    def test_a_heading_inside_a_code_fence_is_not_counted(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "AGENTS.md").write_text("# AGENTS.md\n\n```sh\n# a comment\n```\n")
        assert probes.headings(repo) == []


class TestUntouchable:
    """The mirror-bot cold read scored 4/5 because the hub never named its node_modules or .venv."""

    def test_an_unnamed_vendored_directory_is_reported(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "worker" / "node_modules").mkdir(parents=True)
        (repo / ".venv").mkdir()
        found = probes.untouchable(repo)
        assert len(found) == 1
        assert found[0]["severity"] == "medium"
        assert ".venv/" in found[0]["message"] and "worker/node_modules/" in found[0]["message"]

    def test_a_named_directory_is_silent(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "worker" / "node_modules").mkdir(parents=True)
        (repo / "AGENTS.md").write_text("# A\n\n## Do not touch\n\n- `worker/node_modules/` — never edit.\n")
        assert probes.untouchable(repo) == []

    def test_a_bare_name_in_backticks_names_every_copy(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "apps" / "web" / "node_modules").mkdir(parents=True)
        (repo / "apps" / "api" / "node_modules").mkdir(parents=True)
        (repo / "AGENTS.md").write_text("# A\n\nNever edit `node_modules`.\n")
        assert probes.untouchable(repo) == []

    def test_a_word_in_prose_does_not_count_as_naming(self, tmp_path):
        """`out` must not be named by "without"."""
        repo = clean_repo(tmp_path)
        (repo / "vendor").mkdir()
        (repo / "AGENTS.md").write_text("# A\n\nWork without the vendor copy.\n")
        assert len(probes.untouchable(repo)) == 1

    def test_a_tracked_build_directory_is_source_not_output(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "build").mkdir()
        (repo / "build" / "release.sh").write_text("echo\n")
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        assert probes.untouchable(repo) == []

    def test_an_ignored_build_directory_is_output(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "dist").mkdir()
        (repo / ".gitignore").write_text("dist/\n")
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        found = probes.untouchable(repo)
        assert len(found) == 1 and "dist/" in found[0]["message"]

    def test_no_hub_no_finding(self, tmp_path):
        repo = tmp_path / "bare"
        (repo / "node_modules").mkdir(parents=True)
        assert probes.untouchable(repo) == []

    def test_a_directory_inside_a_vendored_one_is_not_walked(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / "node_modules" / "pkg" / "dist").mkdir(parents=True)
        found = probes.untouchable(repo)
        assert len(found) == 1 and "pkg" not in found[0]["message"]

    def test_a_nested_checkout_is_not_this_repos_output(self, tmp_path):
        repo = clean_repo(tmp_path)
        (repo / ".worktrees" / "feature" / "out").mkdir(parents=True)
        (repo / "sub" / "node_modules").mkdir(parents=True)
        (repo / "sub" / ".git").write_text("gitdir: elsewhere\n")
        assert probes.untouchable(repo) == []

    def test_a_long_list_is_capped_and_names_the_kinds(self, tmp_path):
        repo = clean_repo(tmp_path)
        for name in ("a", "b", "c", "d", "e", "f", "g", "h"):
            (repo / "packages" / name / "node_modules").mkdir(parents=True)
        message = probes.untouchable(repo)[0]["message"]
        assert "8 vendored" in message and "and 2 more (names: node_modules)" in message


def test_a_glob_target_is_not_a_missing_command(tmp_path):
    """`make deploy-*` names a family. The probe used to truncate it at the glob
    and report a high for a target called `make deploy-`."""
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n\n`make deploy-*` targets refuse.\n", encoding="utf-8")
    (tmp_path / "Makefile").write_text("deploy-staging:\n\t@echo ok\n", encoding="utf-8")
    assert probes.commands(tmp_path) == []
