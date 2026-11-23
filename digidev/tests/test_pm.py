import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
LIB = ROOT / "lib"
sys.path.insert(0, str(LIB))

from importlib.machinery import SourceFileLoader  # noqa: E402

digidev_bin = SourceFileLoader("digidev_bin", str(BIN)).load_module()
main = digidev_bin.main


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("DIGIDEV_HOME", raising=False)
    monkeypatch.delenv("DIGIDEV_PM_STORE", raising=False)
    return h


def run(argv):
    return main(list(argv))


def test_create_read_roundtrip(home):
    import pm as pm_mod
    store_path = home / ".digidev" / "pm-store.json"
    rc = run(["pm", "add", "--title", "hello", "--project", "p", "--json"])
    assert rc == 0
    store = pm_mod.load_store(store_path)
    assert len(store["tasks"]) == 1
    assert store["tasks"][0]["title"] == "hello"
    tid = store["tasks"][0]["id"]
    rc = run(["pm", "show", tid, "--json"])
    assert rc == 0


def test_atomic_write_no_temp(home):
    store_path = home / ".digidev" / "pm-store.json"
    run(["pm", "add", "--title", "t", "--project", "p", "--json"])
    temps = list(store_path.parent.glob(".*.tmp"))
    assert temps == []
    assert store_path.exists()


def test_corrupt_file_fails_exit_4_not_overwritten(home):
    store_path = home / ".digidev" / "pm-store.json"
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text("{not json", encoding="utf-8")
    original = store_path.read_text()
    rc = run(["pm", "list", "--json"])
    assert rc == 4
    assert store_path.read_text() == original


def test_invalid_input_rejected(home):
    rc = run(["pm", "add", "--title", "", "--project", "p", "--json"])
    assert rc == 4
    rc = run(["pm", "move", "nope", "bogus", "--json"])
    assert rc in (2, 4)


def test_deterministic_list_ordering(home):
    run(["pm", "add", "--title", "b", "--project", "p", "--priority", "2", "--json"])
    run(["pm", "add", "--title", "a", "--project", "p", "--priority", "1", "--json"])
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(["pm", "list", "--json"])
    assert rc == 0
    data = json.loads(buf.getvalue())
    titles = [t["title"] for t in data["tasks"]]
    assert titles == ["a", "b"]


def test_cli_surface_exit_codes(home):
    rc = run(["pm", "list", "--json"])
    assert rc == 0
    rc = run(["pm", "show", "nope", "--json"])
    assert rc == 2
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(["pm", "add", "--title", "x", "--project", "p", "--json"])
    assert rc == 0
    import json as _j
    tid = _j.loads(buf.getvalue())["entity"]["id"]
    assert run(["pm", "move", tid, "later", "--json"]) == 0
    assert run(["pm", "rank", tid, "5", "--json"]) == 0
    assert run(["pm", "set-status", tid, "--status", "done", "--json"]) == 0
    assert run(["pm", "link-pr", tid, "https://example.com/pr/1", "--json"]) == 0
    assert run(["pm", "comment", tid, "hi", "--json"]) == 0


def test_lock_conflict(home):
    import pm as pm_mod
    p = pm_mod.store_path(None)
    p.parent.mkdir(parents=True, exist_ok=True)
    h = pm_mod._acquire_lock(pm_mod.lock_path(None))
    try:
        rc = run(["pm", "add", "--title", "x", "--project", "p", "--json"])
        assert rc == 3
    finally:
        pm_mod._release_lock(h)


def test_acceptance_add_rank_move_revision(home):
    run(["pm", "add", "--title", "t", "--project", "p", "--json"])
    import pm as pm_mod
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    r1 = store["revision"]
    run(["pm", "rank", tid, "3", "--json"])
    run(["pm", "move", tid, "now", "--json"])
    store2 = pm_mod.load_store(None)
    assert store2["revision"] == r1 + 2
    t = store2["tasks"][0]
    assert t["kanbanColumn"] == "now"
    assert t["priority"] == 3


def test_atomic_exit_codes_usage(home):
    rc = run(["pm"])
    assert rc == 1
    rc = run(["pm", "bogus-subcommand"])
    assert rc == 1
    rc = run(["pm", "show"])
    assert rc == 1
    rc = run(["pm", "show", "nope", "--json"])
    assert rc == 2


def test_audit_append_count_and_immutability(home):
    import pm as pm_mod
    store_path = home / ".digidev" / "pm-store.json"
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(store_path)
    tid = store["tasks"][0]["id"]
    run(["pm", "move", tid, "now", "--json"])
    run(["pm", "comment", tid, "hi", "--json"])
    store = pm_mod.load_store(store_path)
    assert len(store["audit"]) == 3
    again = pm_mod.load_store(store_path)
    assert again["audit"] == store["audit"]
    before = len(pm_mod.load_store(store_path)["audit"])
    pm_mod._mutate(None, "agent", lambda data, act: {
        "entityType": "task", "entityId": tid, "action": "updated",
        "before": None, "after": None, "entity": None,
    })
    after = len(pm_mod.load_store(store_path)["audit"])
    assert after == before + 1


def test_atomic_write_mode_and_no_temp(home, monkeypatch):
    import os

    import pm as pm_mod
    store_path = home / ".digidev" / "pm-store.json"
    calls = {"n": 0}
    orig_fsync = os.fsync

    def fake_fsync(fd):
        calls["n"] += 1
        return orig_fsync(fd)

    monkeypatch.setattr(pm_mod.os, "fsync", fake_fsync)
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    assert (store_path.stat().st_mode & 0o777) == 0o600
    assert list(store_path.parent.glob(".*.tmp")) == []
    assert calls["n"] >= 1


def test_import_export_roundtrip_and_modes(home, tmp_path):
    import json

    import pm as pm_mod
    store_path = home / ".digidev" / "pm-store.json"
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(store_path)
    tid = store["tasks"][0]["id"]
    export_path = tmp_path / "export.json"
    res = pm_mod.export_store(None, out=str(export_path))
    assert res["ok"] is True
    assert export_path.exists()
    # dry-run default does not write
    store_path.unlink()
    dry = pm_mod.import_store(None, source=str(export_path))
    assert dry["dryRun"] is True
    assert dry["apply"] is False
    assert not store_path.exists()
    # apply commits
    applied = pm_mod.import_store(None, source=str(export_path), apply=True)
    assert applied["dryRun"] is False
    assert applied["apply"] is True
    store2 = pm_mod.load_store(store_path)
    assert len(store2["tasks"]) == 1
    assert store2["tasks"][0]["id"] == tid
    # conflict detection
    incoming = json.loads(export_path.read_text())
    incoming["tasks"].append({
        "id": "newtask", "title": "nt", "body": "", "kanbanColumn": "next",
        "priority": 0, "lane": "", "assignee": "", "status": "open",
        "projectId": "p", "goalId": None, "milestoneId": None, "dueDate": None,
        "blockers": [], "forgejoIssueUrl": None, "forgejoPrUrl": None, "version": 1,
    })
    conflict_path = tmp_path / "conflict.json"
    conflict_path.write_text(json.dumps(incoming))
    dry2 = pm_mod.import_store(None, source=str(conflict_path))
    assert tid in dry2["conflicts"]
    assert dry2["wouldImport"] == 1
    # replace mode overwrites
    base = pm_mod._default_store()
    base["tasks"] = [{
        "id": "only", "title": "o", "body": "", "kanbanColumn": "next",
        "priority": 0, "lane": "", "assignee": "", "status": "open",
        "projectId": "p", "goalId": None, "milestoneId": None, "dueDate": None,
        "blockers": [], "forgejoIssueUrl": None, "forgejoPrUrl": None, "version": 1,
    }]
    replace_path = tmp_path / "replace.json"
    replace_path.write_text(json.dumps(base))
    pm_mod.import_store(None, source=str(replace_path), merge=False, apply=True)
    store3 = pm_mod.load_store(store_path)
    assert [t["id"] for t in store3["tasks"]] == ["only"]


def test_lock_conflict_second_writer_exits_3_no_truncate(home):
    import pm as pm_mod
    store_path = home / ".digidev" / "pm-store.json"
    assert run(["pm", "add", "--title", "x", "--project", "p", "--json"]) == 0
    original = store_path.read_text()
    h = pm_mod._acquire_lock(pm_mod.lock_path(None))
    try:
        assert run(["pm", "add", "--title", "y", "--project", "p", "--json"]) == 3
    finally:
        pm_mod._release_lock(h)
    assert store_path.read_text() == original


def test_revision_bumps_once_per_write(home):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    r0 = store["revision"]
    cmds = [
        ["pm", "rank", tid, "3", "--json"],
        ["pm", "move", tid, "now", "--json"],
        ["pm", "set-status", tid, "--status", "done", "--json"],
        ["pm", "link-pr", tid, "https://example.com/pr/1", "--json"],
        ["pm", "comment", tid, "hi", "--json"],
    ]
    for cmd in cmds:
        before = pm_mod.load_store(None)["revision"]
        assert run(cmd) == 0
        after = pm_mod.load_store(None)["revision"]
        assert after == before + 1
    assert pm_mod.load_store(None)["revision"] == r0 + len(cmds)


def test_root_and_audit_updated(home):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    assert store["snapshotAt"] is not None
    assert "updatedAt" not in store
    assert "updatedBy" not in store
    assert len(store["audit"]) == 1
    ev = store["audit"][0]
    assert ev["actor"] == "agent"
    assert ev["timestamp"] is not None
    assert "updatedAt" not in ev
    assert "updatedBy" not in ev


def test_sort_tie_break_createdat_then_id(home):
    import pm as pm_mod
    tasks = [
        {"priority": 1, "createdAt": "2026-01-02T00:00:00Z", "id": "b"},
        {"priority": 1, "createdAt": "2026-01-01T00:00:00Z", "id": "a2"},
        {"priority": 1, "createdAt": "2026-01-01T00:00:00Z", "id": "a1"},
        {"priority": 2, "createdAt": "2026-01-01T00:00:00Z", "id": "z"},
    ]
    ordered = pm_mod.sort_tasks(tasks)
    assert [t["id"] for t in ordered] == ["a1", "a2", "b", "z"]


def test_show_project_goal_milestone_comments(home):
    import pm as pm_mod
    res = pm_mod.add_project(None, name="proj")
    pid = res["entity"]["id"]
    assert run(["pm", "show", pid, "--json"]) == 0
    gres = pm_mod.add_goal(None, project=pid, title="g")
    gid = gres["entity"]["id"]
    mres = pm_mod.add_milestone(None, project=pid, title="m", due_date="2026-01-01")
    mid = mres["entity"]["id"]
    assert run(["pm", "show", gid, "--json"]) == 0
    assert run(["pm", "show", mid, "--json"]) == 0
    # comments branch
    store = pm_mod.load_store(None)
    store.setdefault("comments", {})["orphan"] = [
        {"id": "c1", "author": "a", "at": "2026-01-01T00:00:00Z", "text": "hi"}
    ]
    pm_mod.save_store(store, None)
    shown = pm_mod.show_entity(None, "orphan")
    assert shown["taskId"] == "orphan"
    assert shown["comments"][0]["id"] == "c1"


def test_default_actor_resolution(home, monkeypatch):
    import pm as pm_mod
    monkeypatch.delenv("DIGIDEV_ACTOR", raising=False)
    monkeypatch.delenv("DIGIDEV_PM_ACTOR", raising=False)
    assert pm_mod.default_actor() == "agent"
    monkeypatch.setenv("DIGIDEV_ACTOR", "alice")
    assert pm_mod.default_actor() == "alice"
    monkeypatch.delenv("DIGIDEV_ACTOR")
    monkeypatch.setenv("DIGIDEV_PM_ACTOR", "bob")
    assert pm_mod.default_actor() == "bob"


def test_empty_store_list_json(home):
    import contextlib
    import io
    import json
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = run(["pm", "list", "--json"])
    assert rc == 0
    data = json.loads(buf.getvalue())
    assert data["storeVersion"] == "1.0.0"
    assert data["revision"] == 0


def test_validation_exit_4(home):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    assert run(["pm", "move", tid, "bogus", "--json"]) == 4
    assert run(["pm", "set-status", tid, "--status", "", "--json"]) == 4
    with pytest.raises(pm_mod.PMValidationError):
        pm_mod.add_task(None, title="x", project="p", priority="abc")
    with pytest.raises(pm_mod.PMValidationError):
        pm_mod.move_task(None, task_id=tid, column="bogus")
    with pytest.raises(pm_mod.PMValidationError):
        pm_mod.set_status(None, task_id=tid, status=123)


def test_io_exit_5(home, monkeypatch, tmp_path):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    monkeypatch.setattr(pm_mod.os, "replace", lambda *a, **k: (_ for _ in ()).throw(OSError("boom")))
    assert run(["pm", "move", tid, "now", "--json"]) == 5
    monkeypatch.undo()
    # reading a missing source file is IO (5), not validation (4)
    missing = tmp_path / "nope.json"
    assert run(["pm", "import", str(missing), "--apply", "--json"]) == 5


def test_expect_revision_match_and_mismatch(home):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    rev = store["revision"]
    # mismatch exits 3 and does not write
    before = pm_mod.load_store(None)["revision"]
    assert run(["pm", "move", tid, "now", "--expect-revision", str(rev + 999), "--json"]) == 3
    assert pm_mod.load_store(None)["revision"] == before
    # match succeeds
    assert run(["pm", "move", tid, "now", "--expect-revision", str(rev), "--json"]) == 0
    assert pm_mod.load_store(None)["revision"] == rev + 1


def test_link_pr_idempotent_no_bump(home):
    import pm as pm_mod
    assert run(["pm", "add", "--title", "t", "--project", "p", "--json"]) == 0
    store = pm_mod.load_store(None)
    tid = store["tasks"][0]["id"]
    assert run(["pm", "link-pr", tid, "https://example.com/pr/1", "--json"]) == 0
    rev1 = pm_mod.load_store(None)["revision"]
    audit1 = len(pm_mod.load_store(None)["audit"])
    # same link again is no-op
    assert run(["pm", "link-pr", tid, "https://example.com/pr/1", "--json"]) == 0
    rev2 = pm_mod.load_store(None)["revision"]
    audit2 = len(pm_mod.load_store(None)["audit"])
    assert rev2 == rev1
    assert audit2 == audit1
