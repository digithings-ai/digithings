"""The repo-local copy of the review gate must stay identical to the kit's.

`make review-gate` runs `.digidev/gate.py`, a copy of `digidev/lib/gate.py` that
the kit also installs into repos which do not carry the kit itself. The copy went
stale once: it still read the record from `.agent-tmp/digidev/review.json` with no
fallback, so a record written at the current path, `.digidev/review.json`, was
invisible and the gate could never pass.

These tests fail if the copy drifts again, if the lookup stops preferring the
current path, or if the legacy fallback is dropped.
"""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
VENDORED = REPO / ".digidev" / "gate.py"
CANONICAL = REPO / "digidev" / "lib" / "gate.py"


def load_gate():
    """Import the vendored gate as a module, without adding it to sys.path."""
    spec = importlib.util.spec_from_file_location("vendored_gate", VENDORED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_record(root, rel):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"head": "abc123", "findings": []}', encoding="utf-8")
    return path


def test_the_vendored_copy_has_not_drifted_from_the_kit_module():
    assert VENDORED.is_file(), "make review-gate runs .digidev/gate.py"
    assert CANONICAL.is_file(), "digidev/lib/gate.py is the canonical copy"
    assert VENDORED.read_bytes() == CANONICAL.read_bytes(), (
        ".digidev/gate.py is a copy of digidev/lib/gate.py and has drifted; "
        "re-copy the canonical file rather than editing the copy"
    )


def test_the_lookup_prefers_the_current_path_and_keeps_the_old_one():
    gate = load_gate()
    assert gate.RECORD == ".digidev/review.json"
    assert gate.LEGACY_RECORD == ".agent-tmp/digidev/review.json"


def test_a_record_at_the_current_path_is_read(tmp_path):
    gate = load_gate()
    write_record(tmp_path, ".digidev/review.json")
    data, error = gate.load(tmp_path)
    assert error == ""
    assert data["head"] == "abc123"


def test_a_record_only_at_the_legacy_path_is_still_read(tmp_path):
    gate = load_gate()
    write_record(tmp_path, ".agent-tmp/digidev/review.json")
    data, error = gate.load(tmp_path)
    assert error == ""
    assert data["head"] == "abc123"


def test_the_current_path_wins_when_both_exist(tmp_path):
    gate = load_gate()
    write_record(tmp_path, ".agent-tmp/digidev/review.json")
    path = write_record(tmp_path, ".digidev/review.json")
    path.write_text('{"head": "current", "findings": []}', encoding="utf-8")
    data, error = gate.load(tmp_path)
    assert error == ""
    assert data["head"] == "current"


def test_the_missing_record_message_names_the_current_path(tmp_path):
    gate = load_gate()
    data, error = gate.load(tmp_path)
    assert data is None
    assert ".digidev/review.json" in error
