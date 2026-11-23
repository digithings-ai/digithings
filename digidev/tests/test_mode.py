"""Workspace-mode state (`digidev/lib/mode.py`) and the `digidev mode` CLI."""

import fcntl
import json
import logging
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "bin" / "digidev"
LIB = ROOT / "lib"
sys.path.insert(0, str(LIB))

import mode as mode_mod  # noqa: E402

MODES = ("auto", "full", "maintenance", "cheap", "travel")


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Point HOME at a temp dir and clear every env var the mode state reads."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.delenv("DIGIDEV_MODE_FILE", raising=False)
    monkeypatch.delenv("DIGIDEV_ACTOR", raising=False)
    mode_mod._warned_modes.clear()
    return h


@pytest.fixture
def state_file(home):
    return home / ".digidev" / "mode.json"


def cli(home, *args, env=None):
    """Run `digidev mode ...` in a subprocess with a clean environment."""
    base = {"PATH": os.environ.get("PATH", ""), "HOME": str(home)}
    base.update(env or {})
    return subprocess.run(
        [sys.executable, str(BIN), "mode", *args],
        env=base,
        capture_output=True,
        text=True,
    )


def write_raw(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def valid_doc(**overrides):
    doc = {
        "mode": "auto",
        "updatedAt": "2026-11-23T10:00:00Z",
        "updatedBy": "actor-1",
        "source": "file",
    }
    doc.update(overrides)
    return doc


# --- library: read_mode -------------------------------------------------------


def test_default_when_file_missing(state_file):
    st = mode_mod.read_mode()
    assert st == mode_mod.ModeState("auto", None, None, "default")
    assert mode_mod.DEFAULT_MODE == "auto"
    assert set(MODES) == set(mode_mod.MODES)


def test_read_mode_never_creates_file(state_file):
    mode_mod.read_mode()
    assert not state_file.parent.exists()


def test_set_then_read_roundtrip_all_modes(state_file):
    for name in MODES:
        mode_mod.write_mode(name, actor="actor-1")
        st = mode_mod.read_mode()
        assert st.mode == name
        assert st.source == "file"
        assert st.updated_by == "actor-1"
        assert st.updated_at is not None


def test_read_valid_file(state_file):
    write_raw(state_file, json.dumps(valid_doc(mode="cheap")))
    st = mode_mod.read_mode()
    assert st == mode_mod.ModeState("cheap", "2026-11-23T10:00:00Z", "actor-1", "file")


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        "",
        "   \n",
    ],
    ids=["corrupt-json", "empty", "blank"],
)
def test_unreadable_json_is_validation_error(state_file, text):
    write_raw(state_file, text)
    with pytest.raises(mode_mod.ModeValidationError) as exc:
        mode_mod.read_mode()
    assert exc.value.exit_code == 4
    assert exc.value.kind == "validation"


def test_non_utf8_is_validation_error(state_file):
    state_file.parent.mkdir(parents=True)
    state_file.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(mode_mod.ModeValidationError):
        mode_mod.read_mode()


def test_unknown_mode_in_file_is_validation_error(state_file):
    write_raw(state_file, json.dumps(valid_doc(mode="turbo")))
    with pytest.raises(mode_mod.ModeValidationError) as exc:
        mode_mod.read_mode()
    assert exc.value.exit_code == 4
    assert "turbo" in str(exc.value)


BAD_DOCS = [
    ("list-not-object", ["auto"]),
    ("mode-not-string", valid_doc(mode=3)),
    ("mode-uppercase-is-unknown", valid_doc(mode="Auto")),
    ("updated-at-null", valid_doc(updatedAt=None)),
    ("updated-at-number", valid_doc(updatedAt=1)),
    ("updated-by-null", valid_doc(updatedBy=None)),
    ("source-not-file", valid_doc(source="env")),
    ("source-number", valid_doc(source=7)),
    ("mode-bool", valid_doc(mode=True)),
    ("updated-by-bool", valid_doc(updatedBy=True)),
    ("missing-updated-at", {k: v for k, v in valid_doc().items() if k != "updatedAt"}),
    ("missing-updated-by", {k: v for k, v in valid_doc().items() if k != "updatedBy"}),
    ("missing-source", {k: v for k, v in valid_doc().items() if k != "source"}),
    ("missing-mode", {k: v for k, v in valid_doc().items() if k != "mode"}),
]


@pytest.mark.parametrize("doc", [d for _, d in BAD_DOCS], ids=[i for i, _ in BAD_DOCS])
def test_wrong_types_are_validation_error(state_file, doc):
    write_raw(state_file, json.dumps(doc))
    with pytest.raises(mode_mod.ModeValidationError):
        mode_mod.read_mode()


# --- library: write_mode ------------------------------------------------------


def test_written_file_is_0600_with_no_stray_temp_files(state_file):
    mode_mod.write_mode("full", actor="actor-1")
    assert stat.S_IMODE(os.stat(state_file).st_mode) == 0o600
    names = sorted(p.name for p in state_file.parent.iterdir())
    assert names == ["mode.json", "mode.json.lock"]
    doc = json.loads(state_file.read_text(encoding="utf-8"))
    assert doc["mode"] == "full"
    assert doc["source"] == "file"
    assert doc["updatedBy"] == "actor-1"


def test_write_document_shape(state_file):
    mode_mod.write_mode("travel", actor="actor-1")
    doc = json.loads(state_file.read_text(encoding="utf-8"))
    assert set(doc) == {"mode", "updatedAt", "updatedBy", "source"}


def test_failed_write_leaves_no_temp_file_and_maps_to_io(state_file, monkeypatch):
    def boom(fd):
        raise OSError("disk full")

    monkeypatch.setattr(mode_mod.os, "fsync", boom)
    with pytest.raises(mode_mod.ModeIOError) as exc:
        mode_mod.write_mode("cheap", actor="actor-1")
    assert exc.value.exit_code == 5
    assert not state_file.exists()
    assert [p.name for p in state_file.parent.iterdir()] == ["mode.json.lock"]


def test_write_rejects_unknown_name(state_file):
    with pytest.raises(mode_mod.ModeValidationError) as exc:
        mode_mod.write_mode("turbo", actor="actor-1")
    assert exc.value.exit_code == 4
    assert not state_file.exists()


def test_set_overwrites_corrupt_file(state_file):
    write_raw(state_file, "{broken")
    mode_mod.write_mode("maintenance", actor="actor-1")
    assert mode_mod.read_mode().mode == "maintenance"


def test_lock_conflict_is_exit_3(state_file):
    state_file.parent.mkdir(parents=True)
    handle = open(state_file.parent / "mode.json.lock", "w")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    try:
        with pytest.raises(mode_mod.ModeLockError) as exc:
            mode_mod.write_mode("cheap", actor="actor-1")
        assert exc.value.exit_code == 3
        assert not state_file.exists()
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def test_directory_as_state_path_is_io_error(home, monkeypatch, tmp_path):
    target = tmp_path / "is-a-dir"
    target.mkdir()
    monkeypatch.setenv("DIGIDEV_MODE_FILE", str(target))
    with pytest.raises(mode_mod.ModeIOError) as exc:
        mode_mod.read_mode()
    assert exc.value.exit_code == 5


def test_parent_that_is_a_file_is_io_error(home, monkeypatch, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    monkeypatch.setenv("DIGIDEV_MODE_FILE", str(blocker / "mode.json"))
    with pytest.raises(mode_mod.ModeIOError):
        mode_mod.write_mode("cheap", actor="actor-1")


def test_path_override_env(home, monkeypatch, tmp_path, state_file):
    custom = tmp_path / "elsewhere" / "state.json"
    monkeypatch.setenv("DIGIDEV_MODE_FILE", str(custom))
    mode_mod.write_mode("full", actor="actor-1")
    assert custom.exists()
    assert not state_file.exists()
    assert mode_mod.read_mode().mode == "full"


def test_explicit_path_wins_over_env(home, monkeypatch, tmp_path):
    env_path = tmp_path / "env.json"
    arg_path = tmp_path / "arg.json"
    monkeypatch.setenv("DIGIDEV_MODE_FILE", str(env_path))
    mode_mod.write_mode("cheap", actor="actor-1", path=arg_path)
    assert arg_path.exists()
    assert not env_path.exists()


def test_default_path_is_home_digidev(home, state_file):
    assert mode_mod.mode_path() == state_file


def test_actor_default_is_unknown(state_file):
    st = mode_mod.write_mode("auto")
    assert st.updated_by == "unknown"


def test_actor_from_env_then_flag_overrides(state_file, monkeypatch):
    monkeypatch.setenv("DIGIDEV_ACTOR", "actor-7")
    assert mode_mod.write_mode("auto").updated_by == "actor-7"
    assert mode_mod.write_mode("auto", actor="actor-1").updated_by == "actor-1"


def test_after_set_hooks_run_after_write_with_new_state(state_file, monkeypatch):
    seen = []

    def hook(st):
        # The file already holds the new value when a hook runs.
        seen.append((st.mode, mode_mod.read_mode().mode))

    monkeypatch.setattr(mode_mod, "AFTER_SET_HOOKS", [hook])
    mode_mod.write_mode("cheap", actor="actor-1")
    assert seen == [("cheap", "cheap")]


def test_failing_after_set_hook_propagates_after_the_write(state_file, monkeypatch):
    def hook(_st):
        raise RuntimeError("boom")

    monkeypatch.setattr(mode_mod, "AFTER_SET_HOOKS", [hook])
    with pytest.raises(RuntimeError, match="boom"):
        mode_mod.write_mode("full", actor="actor-1")
    # The value stays written; a later leaf maps the failure to its own exit code.
    assert mode_mod.read_mode().mode == "full"


def test_lock_file_sits_beside_the_env_override_path(tmp_path, monkeypatch):
    target = tmp_path / "custom" / "state.json"
    monkeypatch.setenv("DIGIDEV_MODE_FILE", str(target))
    mode_mod.write_mode("cheap", actor="actor-1")
    assert sorted(p.name for p in target.parent.iterdir()) == ["state.json", "state.json.lock"]


def test_no_after_set_hooks_by_default():
    assert mode_mod.AFTER_SET_HOOKS == []


# --- library: effective_mode (consumer view) ----------------------------------


def test_effective_mode_missing_is_auto(state_file):
    assert mode_mod.effective_mode() == "auto"


def test_effective_mode_known_value(state_file):
    mode_mod.write_mode("travel", actor="actor-1")
    assert mode_mod.effective_mode() == "travel"


def test_effective_mode_unknown_future_mode_is_auto_and_logs_once(state_file, caplog):
    write_raw(state_file, json.dumps(valid_doc(mode="hyperdrive")))
    with caplog.at_level(logging.WARNING, logger="digidev.mode"):
        assert mode_mod.effective_mode() == "auto"
        assert mode_mod.effective_mode() == "auto"
    warnings = [r for r in caplog.records if r.name == "digidev.mode"]
    assert len(warnings) == 1
    assert "hyperdrive" in warnings[0].getMessage()


def test_effective_mode_still_rejects_wrong_types(state_file):
    write_raw(state_file, json.dumps(valid_doc(updatedBy=None)))
    with pytest.raises(mode_mod.ModeValidationError):
        mode_mod.effective_mode()


# --- CLI: exit codes and output through bin/digidev ---------------------------


def test_cli_get_missing_is_default_exit_0_and_creates_nothing(home):
    res = cli(home, "get", "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout) == {
        "mode": "auto",
        "updatedAt": None,
        "updatedBy": None,
        "source": "default",
    }
    assert not (home / ".digidev").exists()


def test_cli_get_text_output_exit_0(home):
    res = cli(home, "get")
    assert res.returncode == 0, res.stderr
    assert res.stdout.startswith("auto")


def test_cli_set_then_get_roundtrip_all_modes(home):
    for name in MODES:
        res = cli(home, "set", name, "--by", "actor-1", "--json")
        assert res.returncode == 0, res.stderr
        assert json.loads(res.stdout)["mode"] == name
        got = cli(home, "get", "--json")
        assert got.returncode == 0
        doc = json.loads(got.stdout)
        assert isinstance(doc["updatedAt"], str) and doc["updatedAt"].endswith("Z")
        assert doc["updatedAt"] == json.loads(res.stdout)["updatedAt"]
        assert doc == {
            "mode": name,
            "updatedAt": doc["updatedAt"],
            "updatedBy": "actor-1",
            "source": "file",
        }


def test_cli_set_prints_new_doc(home):
    res = cli(home, "set", "cheap", "--by", "actor-1", "--json")
    doc = json.loads(res.stdout)
    assert doc["mode"] == "cheap"
    assert doc["source"] == "file"
    assert doc["updatedBy"] == "actor-1"


def test_cli_set_actor_from_env(home):
    res = cli(home, "set", "full", "--json", env={"DIGIDEV_ACTOR": "actor-3"})
    assert json.loads(res.stdout)["updatedBy"] == "actor-3"


def test_cli_set_without_actor_is_unknown(home):
    res = cli(home, "set", "full", "--json")
    assert json.loads(res.stdout)["updatedBy"] == "unknown"


def test_cli_set_invalid_name_exit_4_and_writes_nothing(home):
    res = cli(home, "set", "turbo", "--json")
    assert res.returncode == 4
    assert json.loads(res.stdout)["error"] == "validation"
    assert not (home / ".digidev" / "mode.json").exists()


def test_cli_set_invalid_name_text_exit_4_on_stderr(home):
    res = cli(home, "set", "turbo")
    assert res.returncode == 4
    assert "turbo" in res.stderr


@pytest.mark.parametrize("as_json", [True, False], ids=["json", "text"])
def test_cli_corrupt_file_get_exit_4(home, state_file, as_json):
    write_raw(state_file, "{oops")
    args = ["get", "--json"] if as_json else ["get"]
    res = cli(home, *args)
    assert res.returncode == 4
    if as_json:
        body = json.loads(res.stdout)
        assert body["error"] == "validation"
        assert isinstance(body["detail"], str) and body["detail"]
    else:
        assert "error:" in res.stderr


def test_cli_unknown_mode_in_file_get_exit_4(home, state_file):
    write_raw(state_file, json.dumps(valid_doc(mode="turbo")))
    res = cli(home, "get", "--json")
    assert res.returncode == 4
    assert json.loads(res.stdout)["error"] == "validation"


def test_cli_wrong_types_get_exit_4(home, state_file):
    write_raw(state_file, json.dumps(valid_doc(updatedAt=5)))
    res = cli(home, "get", "--json")
    assert res.returncode == 4


def test_cli_set_repairs_corrupt_file(home, state_file):
    write_raw(state_file, "{oops")
    res = cli(home, "set", "maintenance", "--json")
    assert res.returncode == 0, res.stderr
    assert cli(home, "get", "--json").returncode == 0


def test_cli_lock_conflict_set_exit_3(home, state_file):
    state_file.parent.mkdir(parents=True)
    handle = open(state_file.parent / "mode.json.lock", "w")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    try:
        res = cli(home, "set", "cheap", "--json")
        assert res.returncode == 3
        assert json.loads(res.stdout)["error"] == "lock"
        assert not state_file.exists()
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def test_cli_io_error_exit_5(home, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    env = {"DIGIDEV_MODE_FILE": str(blocker / "mode.json")}
    res = cli(home, "set", "cheap", "--json", env=env)
    assert res.returncode == 5
    assert json.loads(res.stdout)["error"] == "io"


def test_cli_get_directory_state_path_exit_5(home, tmp_path):
    target = tmp_path / "dir"
    target.mkdir()
    res = cli(home, "get", "--json", env={"DIGIDEV_MODE_FILE": str(target)})
    assert res.returncode == 5


def test_cli_override_env_routes_get_and_set(home, tmp_path):
    custom = tmp_path / "custom" / "mode.json"
    env = {"DIGIDEV_MODE_FILE": str(custom)}
    assert cli(home, "set", "full", "--json", env=env).returncode == 0
    assert custom.exists()
    assert not (home / ".digidev" / "mode.json").exists()
    res = cli(home, "get", "--json", env=env)
    assert json.loads(res.stdout)["mode"] == "full"


def test_cli_mode_without_subcommand_is_usage_exit_1(home):
    res = cli(home)
    assert res.returncode == 1
