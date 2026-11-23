"""unit_affected path map — fail-closed."""

from __future__ import annotations

import importlib.util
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
    mode, paths, unmapped = ua.classify(["apps/mystery/widget.ts"])
    assert mode == "unmapped"
    assert paths == []
    assert unmapped == ["apps/mystery/widget.ts"]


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
    mode, paths, _ = ua.classify(["config/r0-export-toolchain.json"])
    assert mode == "affected"
    assert paths == ["tests/scripts"]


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
