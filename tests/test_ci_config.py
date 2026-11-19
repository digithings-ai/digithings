"""Guards on the public CI workflow and its path-filter source (#212).

Two coverage holes prompted these tests:

* ``digifetch`` keeps its suite inside the component (``digifetch/tests``), so
  the ``pytest tests -m unit`` step never collected it, and the TUI job never
  ran ``packages/surface-config``, ``packages/ui`` or
  ``packages/durable-object-reconnect``.
* ``scripts/ci_paths.yaml`` pointed the ``digifetch`` filter at
  ``.github/workflows/test-digifetch.yml``, a workflow that does not exist in
  this repository.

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
