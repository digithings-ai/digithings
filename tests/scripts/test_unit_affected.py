"""unit_affected path map — fail-closed."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "unit_affected",
    ROOT / "scripts" / "ci" / "unit_affected.py",
)
assert SPEC and SPEC.loader
ua = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ua)


def test_docs_only_skips_unit():
    mode, paths, unmapped = ua.classify(["docs/agents/CI_CONVENTIONS.md", "ONBOARDING.md"])
    assert mode == "docs"
    assert paths == []
    assert unmapped == []


def test_mapped_digisearch():
    mode, paths, unmapped = ua.classify(["digisearch/src/digisearch/foo.py"])
    assert mode == "affected"
    assert paths == ["tests/ds"]
    assert unmapped == []


def test_mapped_digidev():
    mode, paths, _ = ua.classify(["digidev/dashboard/theme/tokens.css"])
    assert mode == "affected"
    assert "digidev/tests" in paths


def test_unmapped_fail_closed():
    mode, paths, unmapped = ua.classify(["mystery/widget.ts"])
    assert mode == "unmapped"
    assert paths == []
    assert unmapped == ["mystery/widget.ts"]


def test_workflow_changes_are_docs_for_unit():
    mode, paths, unmapped = ua.classify(
        [".forgejo/workflows/public-ci-light.yml", ".github/workflows/public-ci.yml"]
    )
    assert mode == "docs"
    assert paths == []
    assert unmapped == []


def test_scripts_ci_maps_to_tests_scripts():
    mode, paths, _ = ua.classify(["scripts/ci/unit_affected.py"])
    assert mode == "affected"
    assert paths == ["tests/scripts"]


def test_config_maps_to_tests_scripts():
    """R0 export pins live under config/; the scope gate must not fail closed."""
    for path in (
        "config/r0-export-toolchain.json",
        "config/r0-export-members.json",
        "config/provider-probes.json",
        "config/provider-key-checks.json",
        "config/byok-providers.json",
        "config/model_modes.yaml",
        "config/litellm.yaml",
        "config/litellm.dev.yaml",
        "config/litellm.omniroute.yaml",
        "config/contract/generated/compose.env",
    ):
        mode, paths, _ = ua.classify([path])
        assert mode == "affected", path
        assert paths == ["tests/scripts"], path


def test_other_config_paths_map_to_tests_config():
    """tests/config is unit-marked and reads the catalog, exemptions and contract.

    A config/ path with no dedicated entry must still run that suite instead of
    fail-closing the light CI scope job (PR #302 review, medium finding).
    """
    for path in (
        "config/model-catalog.json",
        "config/model-catalog-exemptions.json",
        "config/model-policy.json",
        "config/mcp_servers.yaml",
    ):
        mode, paths, _ = ua.classify([path])
        assert mode == "affected", path
        assert paths == ["tests/config"], path


def test_root_makefile_maps_to_tests_scripts():
    """The root Makefile's test targets are guarded by tests/scripts (#280)."""
    mode, paths, unmapped = ua.classify(["Makefile"])
    assert mode == "affected"
    assert paths == ["tests/scripts"]
    assert unmapped == []


def test_root_gitignore_maps_to_tests_scripts():
    """test_gitignore_knowledge_policy.py asserts .gitignore, so it is not docs-only."""
    mode, paths, unmapped = ua.classify([".gitignore"])
    assert mode == "affected"
    assert paths == ["tests/scripts"]
    assert unmapped == []


def test_root_ruff_config_needs_lint_not_unit():
    """ruff.toml is read by the lint job, which runs on every PR, and by no pytest suite.

    Unmapped it fails `scope` closed, so a ruff-config-only change could not open a
    pull request at all (#281).
    """
    mode, paths, unmapped = ua.classify(["ruff.toml"])
    assert mode == "docs"
    assert paths == []
    assert unmapped == []


def test_root_packaging_config_runs_the_root_suite():
    """A dependency or source-table change breaks imports first (#411).

    The root suite is what the full workflow's `unit` job runs, so the light lane
    runs the same thing rather than skipping unit entirely.
    """
    mode, paths, unmapped = ua.classify(["pyproject.toml"])
    assert mode == "affected"
    assert paths == ["tests"]
    assert unmapped == []


def test_root_lock_maps_to_the_suites_that_parse_it():
    """A pin change runs the readers of the root lock, not all of tests/scripts.

    `tests/baseline` guards that it is the only lock. Two scripts tests parse
    its packages and pins, `tests/test_ci_config.py` reads the ruff pin the
    light lint step greps out of the lock, and one `test_r0_export_wheels`
    node ID exports the real frozen lock through `scripts/r0_export/wheels.py`
    (a node ID rather than the file, because the rest of that file does not
    read the lock). `ci/licence-gate/test_product_gate.py` hashes `uv.lock`
    against the inventory's `candidate_sha`/`lock_sha256`, so a lock-only
    change must run that suite too: without it 50fd176aaa changed the lock
    without rebinding and the gate exits 2 on every branch, a non-verdict that
    masks any real package finding. The rest of tests/scripts does not open the
    lock.
    """
    mode, paths, unmapped = ua.classify(["uv.lock"])
    assert mode == "affected"
    assert paths == [
        "tests/baseline",
        "tests/scripts/test_digisearch_published_extras.py",
        "tests/scripts/test_r0_export_toolchain.py",
        "tests/scripts/test_r0_export_wheels.py::test_exports_the_real_workspace_lock",
        "tests/test_ci_config.py",
        "ci/licence-gate",
    ]
    assert unmapped == []


def test_a_lock_only_change_reaches_the_licence_gate_unittest_branch():
    """The workflow runs `ci/licence-gate` as unittest only when the map asks for it.

    The dispatch is a `case` on `${marked} ${plain}`, so the selector has to
    arrive in one of those lists — `marked` here, since the suite carries no
    pytest markers. This pins the two halves together: the map entry, and the
    workflow branch that turns it into `unittest discover -s ci/licence-gate`.
    """
    _, paths, _ = ua.classify(["uv.lock"])
    marked, plain = ua.split_marked(paths)
    assert "ci/licence-gate" in marked
    assert "ci/licence-gate" not in plain

    text = (ROOT / ".forgejo" / "workflows" / "public-ci-light.yml").read_text()
    assert '*" ci/licence-gate "*' in text


def test_pytest_configuration_runs_the_root_suite():
    """pytest.ini and the root conftest change collection for the whole root tree."""
    for path in ("pytest.ini", "conftest.py"):
        mode, paths, unmapped = ua.classify([path])
        assert mode == "affected", path
        assert paths == ["tests"], path
        assert unmapped == [], path


def test_agent_manifest_and_sources_run_the_agents_suite():
    """tests/agents/test_agents_init_profiles.py reads the real agents.yml (#411)."""
    for path in ("agents.yml", "agents/sources/organisation.md"):
        mode, paths, unmapped = ua.classify([path])
        assert mode == "affected", path
        assert paths == ["tests/agents"], path
        assert unmapped == [], path


def test_generated_agent_surfaces_and_codeowners_need_no_unit():
    """`make agents-init` output and the ownership file are read by no pytest suite."""
    for path in (".claude/skills/review/SKILL.md", ".cursor/rules/digithings.mdc", "CODEOWNERS"):
        mode, paths, unmapped = ua.classify([path])
        assert mode == "docs", path
        assert paths == [], path
        assert unmapped == [], path


def test_digidev_tests_carry_no_unit_markers_and_are_split_out():
    """digidev/tests has no @pytest.mark.unit, so `-m unit` selects nothing (exit 5).

    The light workflow must therefore run that path without the marker, and
    every other mapped path with it.
    """
    mode, paths, _ = ua.classify(["digidev/lib/config.py"])
    assert mode == "affected"
    marked, plain = ua.split_marked(paths)
    assert plain == ["digidev/tests"]
    assert marked == []

    mode, paths, _ = ua.classify(["tests/db/test_x.py", "digidev/lib/config.py"])
    assert mode == "affected"
    marked, plain = ua.split_marked(paths)
    assert "tests/db" in marked
    assert "digidev/tests" in plain


def test_the_light_workflow_uses_the_split_outputs():
    text = (ROOT / ".forgejo" / "workflows" / "public-ci-light.yml").read_text()
    assert "pytest_paths_marked" in text
    assert "pytest_paths_plain" in text


def test_the_light_workflow_keeps_the_licence_gate_unittest_branch():
    text = (ROOT / ".forgejo" / "workflows" / "public-ci-light.yml").read_text()
    assert "unittest discover -s ci/licence-gate" in text


def test_js_apps_packages_and_clients_need_no_python_unit():
    """CI hygiene: JS and TUI trees are covered by their own lanes.

    apps/, packages/, clients/ and docker-compose.yml map to NO pytest
    selectors, so a PR touching only them is docs-like for unit-affected.
    config/ maps to tests/scripts since #293 (the export pins). Any other
    unmapped path stays fail-closed.
    """
    for path in (
        "apps/digichat/src/lib/x.ts",
        "packages/ui/src/button.tsx",
        "clients/digichat-tui/src/write.ts",
        "docker-compose.yml",
    ):
        mode, paths, unmapped = ua.classify([path])
        assert mode == "docs", path
        assert paths == [], path
        assert unmapped == [], path


def test_digivoice_config_runs_its_consumer_suite_with_code():
    mode, paths, unmapped = ua.classify(
        ["config/digivoice-rewrite-models.json", "digidev/lib/config.py"]
    )
    assert mode == "affected"
    assert unmapped == []
    assert paths == ["tests/dvo", "digidev/tests"]


def test_openspec_specs_are_docs_for_unit():
    """Spec prose has no Python suite; #332: it failed closed and skipped the whole light job."""
    mode, paths, unmapped = ua.classify(
        ["openspec/specs/digikey/api/spec.md", "openspec/changes/add-route/specs/x/spec.md"]
    )
    assert mode == "docs"
    assert paths == []
    assert unmapped == []

    # The trailing slash is the map's contract: a lookalike prefix stays fail-closed.
    mode, paths, unmapped = ua.classify(["openspecish/notes.md"])
    assert (mode, paths, unmapped) == ("unmapped", [], ["openspecish/notes.md"])


def test_other_unmapped_paths_stay_fail_closed():
    mode, paths, unmapped = ua.classify(["mystery/widget.ts"])
    assert mode == "unmapped"
    assert paths == []
    assert unmapped == ["mystery/widget.ts"]


def test_digillm_maps_to_its_real_suite():
    """Review note on #289: digillm/ was unmapped and failed closed; it has its own tests."""
    mode, paths, unmapped = ua.classify(["digillm/src/digillm/llm.py"])
    assert mode == "affected"
    assert paths == ["digillm/tests"]
    assert unmapped == []


def test_self_host_compose_runs_the_ghcr_publish_guard():
    """#520: infra/self-host/ was unmapped, so `scope` failed closed on the PR.

    `tests/config/test_compose_ghcr_publish.py` is unit-marked and reads
    `infra/self-host/compose.ghcr.yml`, so tests/config is the lane; the mapping
    is only honest while that guard exists, hence the file assertion.
    """
    guard = ROOT / "tests" / "config" / "test_compose_ghcr_publish.py"
    assert guard.is_file()

    mode, paths, unmapped = ua.classify(["infra/self-host/compose.ghcr.yml"])
    assert mode == "affected"
    assert paths == ["tests/config"]
    assert unmapped == []

    # The real #520 diff: workflow (docs), compose (tests/config), guard (tests).
    mode, paths, unmapped = ua.classify(
        [
            ".github/workflows/publish-ghcr-images.yml",
            "infra/self-host/compose.ghcr.yml",
            "tests/config/test_compose_ghcr_publish.py",
        ]
    )
    assert mode == "affected"
    assert paths == ["tests/config", "tests"]
    assert unmapped == []


def test_clients_maps_to_no_unit_selectors():
    """DigiWeb TUI changes under clients/ are covered by their own CI (#310)."""
    mode, paths, unmapped = ua.classify(["clients/digichat-tui/src/write.ts"])
    assert mode == "docs"
    assert paths == []
    assert unmapped == []

    mode, paths, unmapped = ua.classify(
        ["clients/digichat-tui/src/write.ts", "tests/db/test_x.py"]
    )
    assert mode == "affected"
    assert paths == ["tests/db"]
    assert unmapped == []


# --- merge pushes skip `lint` (2026-11-24) ---------------------------------
#
# The `scope` job marks a push of a merge commit so the `lint` job can skip it:
# the pull request already linted that tree. The discriminator has to be the
# commit's parent count, because the message is not a fact — a squash or rebase
# merge of a branch whose tip says "Merge pull request …" has one parent and
# must still be linted.

MERGE_PUSH_PROBE = "git rev-parse --verify -q HEAD^2 >/dev/null"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout


def _has_second_parent(cwd: Path) -> bool:
    return subprocess.run(
        ["sh", "-c", MERGE_PUSH_PROBE], cwd=cwd, capture_output=True
    ).returncode == 0


def test_the_light_workflow_skips_lint_on_a_merge_push():
    text = (ROOT / ".forgejo" / "workflows" / "public-ci-light.yml").read_text()
    # The probe the scope job runs, and the output it sets, are the ones tested below.
    assert MERGE_PUSH_PROBE in text
    assert "merge_push: ${{ steps.scope.outputs.merge_push }}" in text
    lint = text.split("\n  lint:", 1)[1].split("\n  unit-affected:", 1)[0]
    assert "needs.scope.outputs.merge_push != 'true'" in lint
    # The protected context is the aggregate, so `gate` must still name `lint`:
    # a job left out of `gate` is a job whose failure cannot block a merge.
    gate = text.split("\n  gate:", 1)[1]
    assert "lint:${{ needs.lint.result }}" in gate
    assert "success|skipped)" in gate


def test_a_merge_commit_has_two_parents(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "ci@example.test")
    _git(repo, "config", "user.name", "ci")
    (repo / "a.txt").write_text("1\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-qm", "base")
    _git(repo, "checkout", "-q", "-b", "side")
    (repo / "b.txt").write_text("2\n")
    _git(repo, "add", "b.txt")
    _git(repo, "commit", "-qm", "side")
    _git(repo, "checkout", "-q", "main")
    _git(repo, "merge", "-q", "--no-ff", "-m", "Merge branch 'side'", "side")

    assert _has_second_parent(repo)


def test_a_single_parent_commit_is_not_a_merge_even_with_a_merge_message(tmp_path):
    """A squash merge has one parent, and its message can still open 'Merge pull request'."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "ci@example.test")
    _git(repo, "config", "user.name", "ci")
    (repo / "a.txt").write_text("1\n")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-qm", "base")
    (repo / "b.txt").write_text("2\n")
    _git(repo, "add", "b.txt")
    _git(repo, "commit", "-qm", "Merge pull request 'x: local change' (#1) from change/x into develop")

    assert not _has_second_parent(repo)
