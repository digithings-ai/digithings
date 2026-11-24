"""Guards on the public CI workflow and its path-filter source (#212, #402).

Two coverage holes prompted these tests:

* ``digifetch`` keeps its suite inside the component (``digifetch/tests``), so
  the ``pytest tests -m unit`` step never collected it, and the TUI job never
  ran ``packages/surface-config``, ``packages/ui`` or
  ``packages/durable-object-reconnect``.
* ``scripts/ci_paths.yaml`` pointed the ``digifetch`` filter at
  ``.github/workflows/test-digifetch.yml``, a workflow that does not exist in
  this repository.

A third (#402): ``scripts/check_doc_links.py`` had a Makefile target and two
workflow comments describing it, but no workflow ran it — the pre-split
``docs.yml`` was deleted and nothing replaced it, so six broken references sat
on develop until a human read them (#394).

The file is read as data, so the tests fail if a later edit drops one of the
steps or re-adds a dead workflow path instead of that going unnoticed.

Scope note on the workflow-reference check: this repository (the public R0
core) ships exactly one workflow, ``public-ci.yml``. ``ci_paths.yaml`` still
lists the ``test-<lane>.yml`` names of the retired monorepo lanes for other
filters; removing all of those is a separate cleanup. This test therefore
guards the filter #212 is about — ``digifetch`` — so that it cannot point at a
workflow file that is not in the tree.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "public-ci.yml"
LIGHT_WORKFLOW = REPO_ROOT / ".forgejo" / "workflows" / "public-ci-light.yml"
CI_PATHS = REPO_ROOT / "scripts" / "ci_paths.yaml"

# Package path -> the test runner the step must invoke. The two vitest
# packages declare ``"test": "vitest run"``; surface-config uses bun:test.
WORKSPACE_SUITES = {
    "packages/surface-config": "bun test",
    "packages/ui": "vitest run",
    "packages/durable-object-reconnect": "vitest run",
}


def _jobs() -> dict[str, object]:
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{WORKFLOW}: expected a workflow mapping"
    jobs = data.get("jobs")
    assert isinstance(jobs, dict), f"{WORKFLOW}: expected a jobs mapping"
    return jobs


def _run_steps(job: str) -> list[tuple[str, str]]:
    """Return ``(working-directory, run)`` for every run step in ``job``."""
    steps = _jobs()[job]["steps"]
    assert isinstance(steps, list)
    runs: list[tuple[str, str]] = []
    for step in steps:
        assert isinstance(step, dict)
        run = step.get("run")
        if isinstance(run, str):
            directory = str(step.get("working-directory", "")).removeprefix("./").rstrip("/")
            runs.append((directory, run))
    return runs


def test_unit_job_runs_the_digifetch_suite() -> None:
    # digifetch/tests is not under tests/, so the plain `pytest tests -m unit`
    # step cannot reach it: the job needs its own invocation.
    runs = [run for _, run in _run_steps("unit")]
    assert any("digifetch/tests" in run for run in runs), (
        "the unit job has no step running digifetch/tests, so its suite is dark in CI"
    )


@pytest.mark.parametrize("package, runner", sorted(WORKSPACE_SUITES.items()))
def test_tui_job_runs_workspace_suite(package: str, runner: str) -> None:
    matching = [
        run for directory, run in _run_steps("tui") if directory == package
    ]
    assert matching, (
        f"the tui job has no step with working-directory {package!r}, "
        f"so its suite is dark in CI"
    )
    assert any(runner in run for run in matching), (
        f"the tui job step for {package!r} does not run {runner!r}: {matching!r}"
    )


def test_digifetch_filter_names_no_missing_workflow() -> None:
    filters = yaml.safe_load(CI_PATHS.read_text(encoding="utf-8"))
    assert isinstance(filters, dict), f"{CI_PATHS}: expected a mapping at root"
    paths = filters["digifetch"]
    assert "digifetch/**" in paths, "the digifetch filter must still fire on digifetch/**"
    referenced = [
        str(path)
        for path in paths
        if str(path).startswith(".github/workflows/")
    ]
    missing = [
        path
        for path in referenced
        if not (REPO_ROOT / path).is_file()
    ]
    assert not missing, (
        f"the digifetch filter points at workflow files that do not exist: {missing}"
    )


@pytest.mark.parametrize(
    "workflow",
    [WORKFLOW, LIGHT_WORKFLOW],
    ids=["github-full", "forgejo-light"],
)
def test_lint_job_runs_the_doc_link_check(workflow: Path) -> None:
    # #402: the check, its Makefile target and two workflow *comments* existed;
    # no workflow ran it, so broken internal links reached develop unnoticed
    # (#394). A comment is not coverage, so this asserts on the run steps.
    data = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{workflow.name}: expected a workflow mapping"
    steps = data["jobs"]["lint"]["steps"]
    assert isinstance(steps, list), f"{workflow.name}: expected a lint step list"
    runs = [
        step["run"]
        for step in steps
        if isinstance(step, dict) and isinstance(step.get("run"), str)
    ]
    assert any("scripts/check_doc_links.py" in run for run in runs), (
        f"{workflow.name}: the lint job does not run scripts/check_doc_links.py, "
        "so a broken internal doc link reaches develop unnoticed"
    )


def test_the_light_lint_job_does_not_sync_the_workspace() -> None:
    # `lint` synced 113 packages (~9 s of a 24-37 s job) for one reason: to put
    # `ruff` on PATH. Ruff is a standalone wheel that reads its configuration
    # from the tree, so it now comes from `uv tool run`, pinned to the version
    # in `uv.lock` so the gate and a developer's own ruff cannot drift. The
    # invocation shape asserted below is a tripwire: if it is refactored, update
    # the assertion with it.
    data = yaml.safe_load(LIGHT_WORKFLOW.read_text(encoding="utf-8"))
    steps = data["jobs"]["lint"]["steps"]
    runs = [
        step["run"]
        for step in steps
        if isinstance(step, dict) and isinstance(step.get("run"), str)
    ]
    assert not any("uv sync" in run for run in runs), (
        "the light lint job syncs the workspace again; ruff does not need it, "
        "and the sync is ~9 s of the job"
    )
    ruff = next((run for run in runs if '"ruff==' in run), None)
    assert ruff is not None, "the light lint job no longer runs ruff"
    assert 'uv tool run "ruff==$pin"' in ruff, (
        "ruff must come from `uv tool run`, pinned to the lockfile version"
    )
    assert "uv.lock" in ruff, (
        "the ruff pin must be read from uv.lock instead of hardcoded here, "
        "or a lockfile bump leaves the gate on a different ruff than `make`"
    )
    lock = (REPO_ROOT / "uv.lock").read_text(encoding="utf-8")
    assert 'name = "ruff"\nversion = ' in lock, (
        "the pin the step greps for is no longer in uv.lock"
    )


def _makefile_recipe(target: str) -> str:
    lines = (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    start = lines.index(f"{target}:")
    recipe = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line.strip())
    return " ".join(recipe)


def test_secrets_scan_target_mirrors_the_ci_scan() -> None:
    # `make secrets-scan` exists to answer the question the `secrets` job asks
    # (#414): same scanner, same config, same commit range. If it drifts - a
    # different config, or the whole history instead of the pull-request range -
    # a green local run stops meaning anything.
    recipe = _makefile_recipe("secrets-scan")
    assert "--config .gitleaks.toml" in recipe, recipe
    data = yaml.safe_load(
        (REPO_ROOT / ".github/workflows/public-ci.yml").read_text(encoding="utf-8")
    )
    runs = [
        step["run"]
        for step in data["jobs"]["secrets"]["steps"]
        if isinstance(step, dict) and isinstance(step.get("run"), str)
    ]
    ci = next(run for run in runs if "gitleaks detect" in run)
    assert "--no-merges" in ci and "..HEAD" in ci, f"the CI PR lane is a range: {ci}"
    assert "--no-merges" in recipe and "..HEAD" in recipe, recipe


def test_secrets_scan_refuses_a_base_it_cannot_resolve() -> None:
    # Measured while writing #414: with an unparsable BASE, gitleaks logs
    # "stderr is not empty", scans 0 commits and exits 0, so the target printed
    # "no leaks found" for a typo. It has to resolve BASE itself and stop.
    recipe = _makefile_recipe("secrets-scan")
    assert "git rev-parse --verify" in recipe, recipe
    assert "exit 2" in recipe, recipe


def test_doc_check_target_runs_the_script_ci_runs() -> None:
    # The Makefile target and the CI steps must invoke the same script, or
    # `make doc-check` green stops meaning "CI will be green".
    lines = (REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    start = lines.index("doc-check:")
    recipe = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line.strip())
    assert any("scripts/check_doc_links.py" in line for line in recipe), (
        f"the doc-check recipe does not run scripts/check_doc_links.py: {recipe!r}"
    )
