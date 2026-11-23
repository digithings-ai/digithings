"""The public test targets install the workspace before collecting tests.

A fresh clone used to run system pytest. pytest.ini puts digillm on
pythonpath, so collection imported openai without installing it.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
MAKEFILE = REPO_ROOT / "Makefile"
DIGILLM = REPO_ROOT / "digillm" / "pyproject.toml"


def _recipe(target: str) -> str:
    text = MAKEFILE.read_text(encoding="utf-8")
    marker = f"{target}:\n"
    assert marker in text, target
    return text.split(marker, 1)[1].split("\n\n", 1)[0]


def test_pytest_targets_install_the_workspace() -> None:
    for target in ("test", "test-unit", "test-baseline", "test-e2e"):
        recipe = _recipe(target)
        # The CUDA extras are excluded on macOS via a make variable, so allow an
        # optional $(VAR) between --all-packages and --all-extras.
        assert re.search(
            r"uv run --all-packages (?:\$\([A-Z0-9_]+\) )?--all-extras --frozen pytest",
            recipe,
        )
        assert "\n\tpytest " not in recipe


def test_digillm_declares_openai_and_a_dev_group() -> None:
    text = DIGILLM.read_text(encoding="utf-8")
    dependencies = text.split("[project]", 1)[1].split("[project.urls]", 1)[0]
    assert '"openai>=1.0"' in dependencies
    assert "[dependency-groups]" in text
    group = text.split("[dependency-groups]", 1)[1].split("[tool.setuptools.packages.find]", 1)[0]
    assert "pytest>=8,<10" in group
