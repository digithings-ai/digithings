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
