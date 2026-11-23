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
