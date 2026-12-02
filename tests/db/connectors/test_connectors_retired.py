"""Regression guard: the Supabase connector and its vault publishers stay retired.

digithings#33 (Chris, card SX-1): ``digibase.connectors`` held only the Supabase
write client, and its last callers were the three Supabase vault publishers. All
of them are retired with no replacement; D1 (``scripts/d1_sync.py``) is the vault
publish path. The ``knowledge_notes`` / ``architecture_notes`` tables are not
dropped here. That waits for the Supabase-exit observation window.
"""

from __future__ import annotations

import importlib
import re
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]

RETIRED_SCRIPTS = (
    "scripts/seed_knowledge_vault.py",
    "scripts/sync_architecture_vault.py",
    "scripts/sync_onboard_vault.py",
)

# An import of the retired package or of a retired script module, in any form.
RETIRED_IMPORT = re.compile(
    r"^\s*(from|import)\s+("
    r"digibase\.connectors\b"
    r"|scripts\.(seed_knowledge_vault|sync_architecture_vault|sync_onboard_vault)\b"
    r")",
    re.MULTILINE,
)


def test_connectors_package_is_gone() -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("digibase.connectors")


@pytest.mark.parametrize("path", RETIRED_SCRIPTS)
def test_retired_vault_publisher_is_gone(path: str) -> None:
    assert not (REPO / path).exists(), f"{path} was retired (digithings#33) and must not return"


def test_no_tracked_python_imports_a_retired_module() -> None:
    tracked = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "*.py"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    offenders = [
        path
        for path in tracked
        if not path.startswith("projects/")
        and (REPO / path).is_file()
        and RETIRED_IMPORT.search((REPO / path).read_text(encoding="utf-8", errors="replace"))
    ]
    assert not offenders, f"retired modules are still imported by: {offenders}"
