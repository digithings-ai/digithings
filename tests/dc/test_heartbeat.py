"""Integration-style tests for digibot heartbeat (Phase 3)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


@pytest.mark.unit
def test_main_exits_nonzero_when_services_unhealthy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """main() returns 1 when health pings fail (REM-073)."""
    audit_path = tmp_path / "events.jsonl"
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_path))
    monkeypatch.setenv("DIGIGRAPH_URL", "http://127.0.0.1:9")  # likely closed port
    monkeypatch.setenv("DIGIQUANT_URL", "http://127.0.0.1:9")
    from digibot.heartbeat_runner import main

    assert main() == 1


@pytest.mark.unit
def test_heartbeat_checklist_finds_digibot_docs_path() -> None:
    from digibot.heartbeat_runner import _heartbeat_checklist_path

    path = _heartbeat_checklist_path()
    assert path is not None
    assert path.name == "HEARTBEAT.md"
    assert path.is_file()


@pytest.mark.unit
def test_heartbeat_checklist_respects_digi_workspace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """REM-072: Docker mounts repo at DIGI_WORKSPACE=/workspace."""
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[2]
    monkeypatch.setenv("DIGI_WORKSPACE", str(repo_root))
    from digibot.heartbeat_runner import _heartbeat_checklist_path

    path = _heartbeat_checklist_path()
    assert path is not None
    assert path == repo_root / "digibot" / "src" / "digibot" / "data" / "HEARTBEAT.md"


@pytest.mark.unit
def test_run_heartbeat_writes_heartbeat_event_to_audit(tmp_path: Path) -> None:
    """run_heartbeat writes a heartbeat event to AUDIT_LOG_PATH with digigraph_ok and digiquant_ok."""
    audit_path = tmp_path / "events.jsonl"
    os.environ["AUDIT_LOG_PATH"] = str(audit_path)
    os.environ["DIGIGRAPH_URL"] = "http://127.0.0.1:8000"
    os.environ["DIGIQUANT_URL"] = "http://127.0.0.1:8001"
    try:
        from digibot.heartbeat_runner import run_heartbeat

        run_heartbeat()
        assert audit_path.exists()
        lines = audit_path.read_text().strip().split("\n")
        assert len(lines) >= 1
        data = json.loads(lines[-1])
        assert data["event_type"] == "heartbeat"
        assert data["agent_id"] == "heartbeat_runner"
        assert "digigraph_ok" in data["payload"]
        assert "digiquant_ok" in data["payload"]
    finally:
        os.environ.pop("AUDIT_LOG_PATH", None)
        os.environ.pop("DIGIGRAPH_URL", None)
        os.environ.pop("DIGIQUANT_URL", None)
