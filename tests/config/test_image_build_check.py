"""Guards on the build-only image check (``.forgejo/workflows/image-build-check.yml``).

The workflow builds images inside the Forgejo runner, and the runner is a
2-slot aarch64 Lima VM whose job containers have no docker socket and no
CAP_SYS_ADMIN. That makes several mistakes expensive rather than obvious, so
each one is pinned here:

* a leg that pushes, logs in, or reads a secret — this check is ``--no-push`` by
  design, and a registry write from a pull request is not something a reviewer
  would notice in a YAML diff,
* a matrix entry naming a Dockerfile that is not in the tree (the whole leg then
  fails for a reason that has nothing to do with the change under review),
* a Dockerfile in ``ci/licence-gate/images.json`` that silently falls out of the
  check: every one must be built or excluded with a written reason,
* drift between the workflow's matrix and ``scripts/ci/image_build_check.py``,
  which owns the contract and the path filtering.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any  # score:allow untyped any — dynamically loaded module

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".forgejo" / "workflows" / "image-build-check.yml"
IMAGES_JSON = REPO_ROOT / "ci" / "licence-gate" / "images.json"
SCRIPT = REPO_ROOT / "scripts" / "ci" / "image_build_check.py"


def _load() -> Any:
    name = "image_build_check_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


check = _load()


def _workflow() -> dict[str, Any]:
    assert WORKFLOW.is_file(), f"missing {WORKFLOW.relative_to(REPO_ROOT)}"
    data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"{WORKFLOW}: expected a workflow mapping"
    return data


def _triggers() -> dict[str, Any]:
    data = _workflow()
    # PyYAML reads the bare key `on` as the boolean True.
    triggers = data.get("on") or data.get(True)
    assert isinstance(triggers, dict), f"{WORKFLOW}: expected an `on:` mapping"
    return triggers


def _matrix() -> list[dict[str, Any]]:
    jobs = _workflow()["jobs"]
    include = jobs["build"]["strategy"]["matrix"]["include"]
    assert isinstance(include, list) and include, "the build job has an empty matrix"
    return include


def test_workflow_exists_with_the_three_jobs() -> None:
    jobs = _workflow()["jobs"]
    assert set(jobs) == {"dockerfile-static", "affected", "build"}


def test_triggers_on_pull_request_and_develop_push() -> None:
    triggers = _triggers()
    assert "pull_request" in triggers, "the check must run on pull requests"

    # The pull_request side is deliberately unfiltered. A `paths:` filter makes
    # its contexts appear only on heads whose diff matches, which is harmless
    # while the check is advisory and fatal once it is required: a PR touching
    # no image path would never get the context and would sit pending forever.
    # Measured on digithings#552 — no contexts at one head, all eleven at another.
    pull_request = triggers["pull_request"] or {}
    for key in ("paths", "paths-ignore", "branches", "branches-ignore"):
        assert key not in pull_request, (
            f"the pull request trigger must not carry `{key}`: its contexts have to exist "
            "on every PR head, or requiring them would hang PRs the filter skips"
        )

    assert triggers["push"]["branches"] == ["develop"], (
        "the develop push trigger must name exactly develop"
    )
    # The push side keeps its filter: a merge that touches no build input has
    # nothing to build, and no required check hangs on the push event.
    paths = triggers["push"].get("paths")
    assert isinstance(paths, list) and paths, "the develop push needs a paths filter"
    for image in check.IMAGES + check.HEAVY_IMAGES:
        assert image.dockerfile in paths, (
            f"{image.dockerfile} is in the build contract but no push trigger path names it, "
            "so a develop merge that touches it would never run the build"
        )


def test_the_nine_build_legs_stay_gated_by_affected() -> None:
    """Unfiltered pull_request is only cheap while `affected` gates the builds.

    Without a trigger filter the workflow starts on every PR head, so the only
    thing standing between a docs-only PR and nine arm64 image builds is the
    build job's ``needs: affected`` plus its count guard. Dropping either would
    turn a 3 s check into a nine-image queue on every pull request.
    """
    jobs = _workflow()["jobs"]
    build = jobs["build"]
    assert build["needs"] == "affected", (
        "the build job must depend on `affected`; without it every PR head would build "
        "every image now that the pull request trigger is unfiltered"
    )
    # Matched in full, not by substring: an inverted `== '0'` still *contains* the
    # output name, and it would queue all nine legs on a head with nothing to
    # build while skipping them when there is. The expression is the contract.
    guard = str(build.get("if", "")).strip()
    assert re.fullmatch(r"needs\.affected\.outputs\.count\s*!=\s*['\"]?0['\"]?", guard), (
        "the build job's guard must be exactly `needs.affected.outputs.count != '0'`, "
        f"found: {guard!r}"
    )
    assert len(_matrix()) == len(check.IMAGES + check.HEAVY_IMAGES), (
        "every image in the build contract must appear exactly once in the gated matrix"
    )


def test_check_never_pushes_logs_in_or_reads_a_secret() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    for banned in ("docker/login-action", "secrets.", "packages: write", "registry-password"):
        assert banned not in text, f"{WORKFLOW.name} must not contain {banned!r}"
    # `--no-push` is the contract; a bare `--push` would write to a registry from
    # pull request code.
    assert "--no-push" in text, "the build step must pass --no-push"
    assert not re.search(r"(?<!no-)--push\b", text), "the build step must never pass --push"
    assert "contents: read" in text, "the workflow must stay read-only"


def test_every_matrix_dockerfile_exists() -> None:
    for entry in _matrix():
        dockerfile = REPO_ROOT / entry["dockerfile"]
        assert dockerfile.is_file(), (
            f"matrix image {entry['image']} names a missing {entry['dockerfile']}"
        )


def test_matrix_matches_the_script_contract() -> None:
    from_yaml = {entry["image"]: entry["dockerfile"] for entry in _matrix()}
    from_script = {image.name: image.dockerfile for image in check.IMAGES + check.HEAVY_IMAGES}
    assert from_yaml == from_script, (
        "the workflow matrix and scripts/ci/image_build_check.py disagree; the script owns "
        "the contract and the per-image path filtering"
    )


def test_every_images_json_dockerfile_is_built_or_excluded_with_a_reason() -> None:
    contracts = json.loads(IMAGES_JSON.read_text(encoding="utf-8"))["contracts"]
    built = {image.dockerfile for image in check.IMAGES + check.HEAVY_IMAGES}
    missing: list[str] = []
    for name, entry in contracts.items():
        path = str(entry.get("path", ""))
        if "Dockerfile" not in path:
            continue  # runner-download roles point at a workflow section, not an image
        if path in built:
            continue
        reason = check.EXCLUDED.get(path)
        if not reason:
            missing.append(f"{name} ({path})")
    assert not missing, (
        "these Dockerfiles are in ci/licence-gate/images.json but neither built by the image "
        "check nor excluded with a reason in scripts/ci/image_build_check.py EXCLUDED: "
        + ", ".join(missing)
    )


def test_mcp_dockerfiles_are_built_not_excluded() -> None:
    built = {image.dockerfile for image in check.IMAGES}
    assert {"digivault/Dockerfile.mcp", "digiquant/Dockerfile.mcp"} <= built


def test_published_image_role_is_covered() -> None:
    contracts = json.loads(IMAGES_JSON.read_text(encoding="utf-8"))["contracts"]
    published = {
        str(entry["path"]) for entry in contracts.values() if entry.get("role") == "published-image"
    }
    assert published, "no published-image role in images.json; this guard would be vacuous"
    covered = {image.dockerfile for image in check.IMAGES + check.HEAVY_IMAGES} | set(
        check.EXCLUDED
    )
    assert published <= covered, f"published images are unchecked: {published - covered}"


def test_static_check_is_green_on_the_tree() -> None:
    assert check.run_static(quiet=True) == 0, "a contract Dockerfile fails the static check"


def test_static_check_catches_a_missing_copy_source(tmp_path: Path) -> None:
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text(
        "FROM python:3.12-alpine\nCOPY no-such-package/pyproject.toml ./no-such-package/\n",
        encoding="utf-8",
    )
    problems = check.check_dockerfile(dockerfile)
    assert any("COPY source is missing" in problem for problem in problems), problems


def test_static_check_catches_a_floating_base(tmp_path: Path) -> None:
    dockerfile = tmp_path / "Dockerfile"
    dockerfile.write_text("FROM python:latest\n", encoding="utf-8")
    assert any("not pinned" in problem for problem in check.check_dockerfile(dockerfile))


def test_affected_selects_only_the_changed_image() -> None:
    selected, _ = check.affected(["digivault/Dockerfile.mcp", "docs/readme.md"])
    assert [image.name for image in selected] == ["digivault-mcp"]


def test_affected_treats_shared_workspace_inputs_as_everything() -> None:
    selected, _ = check.affected(["uv.lock"])
    assert [image.name for image in selected] == [image.name for image in check.IMAGES]


def test_heavy_images_are_opt_in() -> None:
    selected, skipped = check.affected(["digisearch/Dockerfile"])
    assert selected == []
    assert [image.name for image in skipped] == ["digisearch"]
    opted_in, _ = check.affected(["digisearch/Dockerfile"], include_heavy=True)
    assert [image.name for image in opted_in] == ["digisearch"]


def test_unrelated_change_selects_nothing() -> None:
    selected, skipped = check.affected(["docs/agents/PUBLIC_CI_SPLIT.md"])
    assert (selected, skipped) == ([], [])


def test_nested_package_pyproject_selects_every_image() -> None:
    selected, _ = check.affected(["digivault/pyproject.toml"])
    assert [image.name for image in selected] == [image.name for image in check.IMAGES]


def test_dot_prefixed_check_files_select_every_image() -> None:
    expected = [image.name for image in check.IMAGES]
    for path in (".forgejo/workflows/image-build-check.yml", "./scripts/ci/image_build_check.py"):
        selected, _ = check.affected([path])
        assert [image.name for image in selected] == expected, path


def test_leading_dot_slash_is_stripped_as_a_prefix_only() -> None:
    selected, _ = check.affected(["./digivault/Dockerfile.mcp"])
    assert [image.name for image in selected] == ["digivault-mcp"]


def test_kaniko_executor_is_pinned_by_digest() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    match = re.search(r"KANIKO_IMAGE:\s*(\S+)", text)
    assert match, "KANIKO_IMAGE is not set in the workflow"
    assert re.search(r"@sha256:[0-9a-f]{64}$", match.group(1)), match.group(1)
