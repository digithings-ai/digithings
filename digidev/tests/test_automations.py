"""Automation definitions, the apply engine and the `digidev automations` CLI.

Contract: PM dashboard spec, sections 5.8, 6.1-6.5 and 6.9 (T1-T4, T6, T9-T13,
T20, T22, T23). No host adapter exists in this leaf, so every host call is made
against a fake that records what it was asked to do.
"""

import fcntl
import json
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

import automations  # noqa: E402
import mode as mode_mod  # noqa: E402
import pm  # noqa: E402


class FakeHost:
    """In-memory stand-in for the scheduler adapter (AUT-02 supplies the real one)."""

    def __init__(self, tasks=None, fail_on=None, schedules=None):
        self.tasks = {t["scheduledTaskId"]: dict(t) for t in (tasks or [])}
        self.writes = []
        self.calls = []
        self.fail_on = set(fail_on or ())
        self.after_update = None
        self._seq = 0

    def list_tasks(self):
        self.calls.append("list")
        if "list" in self.fail_on:
            raise automations.AutomationHostError("host is unreachable")
        return [dict(t) for t in self.tasks.values()]

    def create(self, *, title, prompt, schedule, enabled, client_request_id):
        self.calls.append("create")
        if "create" in self.fail_on:
            raise automations.AutomationHostError("host refused the create")
        self._seq += 1
        task_id = f"task-{self._seq}"
        self.tasks[task_id] = {
            "scheduledTaskId": task_id,
            "title": title,
            "prompt": prompt,
            "schedule": schedule,
            "enabled": enabled,
        }
        self.writes.append({
            "op": "create",
            "scheduledTaskId": task_id,
            "title": title,
            "client_request_id": client_request_id,
            "fields": {"schedule": schedule, "enabled": enabled, "prompt": prompt},
        })
        return dict(self.tasks[task_id])

    def update(self, task_id, *, fields):
        self.calls.append("update")
        if "update" in self.fail_on:
            raise automations.AutomationHostError("host refused the update")
        if task_id not in self.tasks:
            raise automations.AutomationHostError(f"no task {task_id}")
        self.tasks[task_id].update(fields)
        self.writes.append({"op": "update", "scheduledTaskId": task_id, "fields": dict(fields)})
        if self.after_update is not None:
            self.after_update(task_id, dict(fields))
        return dict(self.tasks[task_id])


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    for name in (
        "DIGIDEV_AUTOMATIONS_FILE",
        "DIGIDEV_MODE_FILE",
        "DIGIDEV_PM_STORE",
        "DIGIDEV_ACTOR",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(mode_mod, "_warned_modes", set())
    return h


@pytest.fixture(autouse=True)
def clean_hooks(monkeypatch):
    """Every test gets a fresh hook list, so `install_mode_hook` cannot leak."""
    monkeypatch.setattr(mode_mod, "AFTER_SET_HOOKS", [])


@pytest.fixture
def store_file(home):
    return home / ".digidev" / "automations.json"


@pytest.fixture
def pm_store(home):
    return home / ".digidev" / "pm-store.json"


def cli(home, *args, env=None):
    base = {"PATH": os.environ.get("PATH", ""), "HOME": str(home)}
    base.update(env or {})
    return subprocess.run(
        [sys.executable, str(BIN), *args],
        env=base,
        capture_output=True,
        text=True,
    )


def find_def(doc, definition_id):
    return next(d for d in doc["definitions"] if d["id"] == definition_id)


def add_ready_items(path, count, column="now"):
    for index in range(count):
        pm.add_task(str(path), title=f"ready {index}", column=column, status="open")


# --- store -------------------------------------------------------------------


def test_store_defaults_when_missing(store_file):
    doc = automations.load_doc()
    assert doc["automationsVersion"] == "1.0.0"
    assert doc["revision"] == 0
    assert [d["id"] for d in doc["definitions"]] == [
        "daily-report",
        "pm-pass",
        "forgejo-merge",
    ]
    daily = find_def(doc, "daily-report")
    assert daily["kind"] == "scheduled-report"
    assert daily["enabled"] is False
    assert daily["pace"] is None
    assert daily["template"] == {"name": "eod-report", "version": "1"}
    assert daily["hosts"] == {}
    assert daily["state"] == "ok"
    pass_def = find_def(doc, "pm-pass")
    assert pass_def["kind"] == "scheduled-prompt"
    assert pass_def["enabled"] is True
    assert pass_def["pace"] == "auto"
    hook = find_def(doc, "forgejo-merge")
    assert hook["kind"] == "webhook-prompt"
    assert hook["enabled"] is True
    assert hook["pace"] is None


def test_store_read_never_creates_the_file(store_file):
    automations.load_doc()
    automations.list_definitions()
    assert not store_file.parent.exists()


@pytest.mark.parametrize("text", ["{not json", "", "   \n"], ids=["corrupt", "empty", "blank"])
def test_store_invalid_json_is_exit_4_with_zero_writes(store_file, text):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(text, encoding="utf-8")
    with pytest.raises(automations.AutomationValidationError) as exc:
        automations.load_doc()
    assert exc.value.exit_code == 4
    assert exc.value.kind == "validation"
    assert store_file.read_text(encoding="utf-8") == text


def test_store_wrong_shape_is_exit_4(store_file):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(json.dumps({"definitions": []}), encoding="utf-8")
    with pytest.raises(automations.AutomationValidationError):
        automations.load_doc()


def test_store_unknown_kind_is_exit_4(store_file):
    doc = automations.load_doc()
    find_def(doc, "pm-pass")["kind"] = "scheduled-cron"
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(automations.AutomationValidationError):
        automations.load_doc()


def test_store_write_is_atomic_0600_and_leaves_no_temp(store_file):
    automations.save_doc(automations.load_doc())
    assert stat.S_IMODE(os.stat(store_file).st_mode) == 0o600
    names = sorted(p.name for p in store_file.parent.iterdir())
    assert names == ["automations.json"]
    json.loads(store_file.read_text(encoding="utf-8"))
    # The lock file sits beside the store once a write command runs.
    automations.disable("pm-pass", FakeHost())
    names = sorted(p.name for p in store_file.parent.iterdir())
    assert names == ["automations.json", "automations.json.lock"]


def test_store_env_override(home, monkeypatch, tmp_path, store_file):
    custom = tmp_path / "elsewhere" / "automations.json"
    monkeypatch.setenv("DIGIDEV_AUTOMATIONS_FILE", str(custom))
    automations.save_doc(automations.load_doc())
    assert custom.exists()
    assert not store_file.exists()
    assert automations.automations_path() == custom


def test_store_explicit_path_wins_over_env(monkeypatch, tmp_path):
    env_path = tmp_path / "env.json"
    arg_path = tmp_path / "arg.json"
    monkeypatch.setenv("DIGIDEV_AUTOMATIONS_FILE", str(env_path))
    automations.save_doc(automations.load_doc(), arg_path)
    assert arg_path.exists()
    assert not env_path.exists()


def test_store_default_path_is_under_digidev(home, store_file):
    assert automations.automations_path() == store_file


def test_store_lock_conflict_is_exit_3(store_file, pm_store):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    handle = open(store_file.parent / "automations.json.lock", "w")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    try:
        host = FakeHost()
        with pytest.raises(automations.AutomationLockError) as exc:
            automations.apply(host)
        assert exc.value.exit_code == 3
        assert exc.value.kind == "lock"
        assert host.writes == []
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()


def test_store_directory_as_path_is_io_error(home, monkeypatch, tmp_path):
    target = tmp_path / "is-a-dir"
    target.mkdir()
    monkeypatch.setenv("DIGIDEV_AUTOMATIONS_FILE", str(target))
    with pytest.raises(automations.AutomationIOError) as exc:
        automations.load_doc()
    assert exc.value.exit_code == 5


# --- T1: defaults and no secrets in output -----------------------------------


def test_t1_missing_store_lists_three_defaults_no_url(home):
    res = cli(home, "automations", "list", "--json")
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    rows = {row["id"]: row for row in doc["definitions"]}
    assert [row["id"] for row in doc["definitions"]] == [
        "daily-report",
        "pm-pass",
        "forgejo-merge",
    ]
    assert rows["daily-report"]["kind"] == "scheduled-report"
    assert rows["daily-report"]["enabled"] is False
    assert rows["pm-pass"]["kind"] == "scheduled-prompt"
    assert rows["pm-pass"]["enabled"] is True
    assert rows["pm-pass"]["pace"] == "auto"
    assert rows["forgejo-merge"]["kind"] == "webhook-prompt"
    assert rows["daily-report"]["schedule"] == {"type": "fixed_time", "timeOfDay": "18:00"}
    assert rows["pm-pass"]["schedule"] == {"type": "interval", "minutes": 240}
    assert rows["forgejo-merge"]["schedule"] == {"type": "webhook"}
    assert rows["pm-pass"]["bound"] is False
    assert rows["pm-pass"]["drift"] is None
    assert rows["pm-pass"]["schedule_differs"] is None
    assert "://" not in res.stdout
    assert not (home / ".digidev").exists()


def test_t1_list_text_output_names_every_definition(home):
    res = cli(home, "automations", "list")
    assert res.returncode == 0, res.stderr
    for name in ("daily-report", "pm-pass", "forgejo-merge"):
        assert name in res.stdout
    assert "://" not in res.stdout


# --- T2: dry-run makes no write ----------------------------------------------


def test_t2_dry_run_plans_writes_and_makes_none(store_file, pm_store):
    host = FakeHost()
    result = automations.apply(host, dry_run=True)
    assert host.writes == []
    assert host.calls == ["list"]
    assert [(a["id"], a["action"]) for a in result["actions"]] == [
        ("daily-report", "create"),
        ("pm-pass", "create"),
        ("forgejo-merge", "skip"),
    ]
    assert not store_file.exists()


def test_t2_cli_dry_run_without_host_still_plans(home):
    res = cli(home, "automations", "apply", "--dry-run", "--json")
    assert res.returncode == 0, res.stderr
    doc = json.loads(res.stdout)
    actions = [(a["id"], a["action"]) for a in doc["actions"]]
    assert actions == [
        ("daily-report", "create"),
        ("pm-pass", "create"),
        ("forgejo-merge", "skip"),
    ]
    assert doc["dryRun"] is True
    assert not (home / ".digidev").exists()
    assert "://" not in res.stdout


def test_apply_real_without_host_is_exit_6(store_file, pm_store):
    res = cli(store_file.parents[0].parents[0], "automations", "apply", "--json")
    assert res.returncode == 6
    body = json.loads(res.stdout)
    assert body == {"error": "host", "detail": "no host adapter configured"}
    assert not store_file.exists()


# --- T3: create once, then idempotent ----------------------------------------


def test_t3_unbound_creates_once_then_no_writes(store_file, pm_store):
    host = FakeHost()
    first = automations.apply(host)
    assert first["ok"] is True
    assert [(a["id"], a["action"]) for a in first["actions"]] == [
        ("daily-report", "create"),
        ("pm-pass", "create"),
        ("forgejo-merge", "skip"),
    ]
    assert [w["op"] for w in host.writes] == ["create", "create"]
    daily_write, pass_write = host.writes
    assert daily_write["title"].startswith("[digidev:daily-report]")
    assert pass_write["title"].startswith("[digidev:pm-pass]")
    assert pass_write["client_request_id"].startswith("digidev:pm-pass:")

    doc = automations.load_doc()
    pass_def = find_def(doc, "pm-pass")
    bound_id = pass_def["hosts"]["t3"]["scheduledTaskId"]
    bound_hash = pass_def["hosts"]["t3"]["appliedHash"]
    assert host.tasks[bound_id]["schedule"] == {"type": "interval", "minutes": 240}

    second = automations.apply(host)
    assert second["ok"] is True
    assert [a["action"] for a in second["actions"]] == ["none", "none", "skip"]
    assert len(host.writes) == 2
    again = find_def(automations.load_doc(), "pm-pass")
    assert again["hosts"]["t3"]["scheduledTaskId"] == bound_id
    assert again["hosts"]["t3"]["appliedHash"] == bound_hash


def test_t3_apply_scoped_to_one_definition(store_file, pm_store):
    host = FakeHost()
    result = automations.apply(host, ids=["pm-pass"])
    assert [a["id"] for a in result["actions"]] == ["pm-pass"]
    assert len(host.writes) == 1


def test_t3_unknown_id_is_exit_2(store_file, pm_store):
    host = FakeHost()
    with pytest.raises(automations.AutomationUsageError) as exc:
        automations.apply(host, ids=["nope"])
    assert exc.value.exit_code == 2
    assert host.writes == []


# --- T4: two concurrent applies ----------------------------------------------


def test_t4_second_apply_exits_3_without_interleaved_writes(store_file, pm_store):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    handle = open(store_file.parent / "automations.json.lock", "w")
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
    try:
        host = FakeHost()
        with pytest.raises(automations.AutomationLockError) as exc:
            automations.apply(host)
        assert exc.value.exit_code == 3
        assert host.writes == []
        assert not store_file.exists()
    finally:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()
    # The winner of the race then applies cleanly.
    result = automations.apply(host)
    assert result["ok"] is True
    assert len(host.writes) == 2


# --- T6: webhook is update-in-place only -------------------------------------


def test_t6_bound_webhook_task_missing_is_exit_6_pending(store_file, pm_store):
    doc = automations.load_doc()
    find_def(doc, "forgejo-merge")["hosts"] = {
        "t3": {"scheduledTaskId": "gone", "appliedHash": "keep", "appliedRevision": 0}
    }
    automations.save_doc(doc)

    host = FakeHost()
    result = automations.apply(host)
    assert result["ok"] is False
    assert [e["id"] for e in result["errors"]] == ["forgejo-merge"]
    assert not any(
        "forgejo-merge" in (w.get("title") or "") for w in host.writes
    )
    assert len(host.writes) == 2

    hook = find_def(automations.load_doc(), "forgejo-merge")
    assert hook["state"] == "pending"
    assert hook["hosts"]["t3"]["scheduledTaskId"] == "gone"
    assert hook["hosts"]["t3"]["appliedHash"] == "keep"


def test_t6_unbound_webhook_is_skipped_never_created(store_file, pm_store):
    host = FakeHost()
    result = automations.apply(host)
    hook = next(a for a in result["actions"] if a["id"] == "forgejo-merge")
    assert hook["action"] == "skip"
    assert not any("forgejo-merge" in (w.get("title") or "") for w in host.writes)
    assert len(host.writes) == 2


def test_t6_create_for_webhook_prompt_is_refused(store_file, pm_store):
    host = FakeHost()
    definition = find_def(automations.load_doc(), "forgejo-merge")
    with pytest.raises(automations.AutomationHostError) as exc:
        automations.create_definition(
            host,
            definition,
            schedule={"type": "webhook"},
            enabled=True,
            prompt="placeholder",
        )
    assert exc.value.exit_code == 6
    assert host.writes == []


# --- T9: pace change is one schedule field, no prompt write ------------------


def test_t9_pace_fast_to_slow_is_one_schedule_write(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    doc = automations.load_doc()
    find_def(doc, "pm-pass")["pace"] = "fast"
    automations.save_doc(doc)

    seen = len(host.writes)
    result = automations.apply(host)
    assert result["ok"] is True
    new_writes = host.writes[seen:]
    assert len(new_writes) == 1
    assert new_writes[0]["op"] == "update"
    assert list(new_writes[0]["fields"]) == ["schedule"]
    assert new_writes[0]["fields"]["schedule"] == {"type": "interval", "minutes": 60}
    assert not any("prompt" in w["fields"] for w in new_writes)


# --- T10: disable pauses on the host, never deletes -------------------------


def test_t10_disable_sets_host_enabled_false_and_never_deletes(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    seen = len(host.writes)

    result = automations.disable("pm-pass", host)
    assert result["enabled"] is False
    new_writes = host.writes[seen:]
    assert len(new_writes) == 1
    assert new_writes[0]["op"] == "update"
    assert new_writes[0]["fields"] == {"enabled": False}
    assert not hasattr(host, "delete")
    assert not any(w["op"] == "delete" for w in host.writes)
    assert find_def(automations.load_doc(), "pm-pass")["enabled"] is False

    seen = len(host.writes)
    again = automations.disable("pm-pass", host)
    assert again["enabled"] is False
    assert host.writes[seen:] == []


def test_t10_disable_unknown_id_is_exit_2(store_file, pm_store):
    with pytest.raises(automations.AutomationUsageError) as exc:
        automations.disable("nope", FakeHost())
    assert exc.value.exit_code == 2


# --- T11: stale revision refuses the binding ---------------------------------


def test_t11_stale_revision_refuses_binding_then_rerun_applies(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)

    doc = automations.load_doc()
    find_def(doc, "pm-pass")["pace"] = "fast"
    automations.save_doc(doc)
    revision_before = automations.load_doc()["revision"]
    bound_before = find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]

    def dashboard_write(_task_id, _fields):
        latest = automations.load_doc()
        latest["revision"] = int(latest["revision"]) + 1
        automations.save_doc(latest)

    host.after_update = dashboard_write
    with pytest.raises(automations.AutomationLockError) as exc:
        automations.apply(host)
    assert exc.value.exit_code == 3
    bound = find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]
    assert bound == bound_before
    assert automations.load_doc()["revision"] == revision_before + 1

    host.after_update = None
    retry = automations.apply(host)
    assert retry["ok"] is True
    after = find_def(automations.load_doc(), "pm-pass")
    assert after["state"] == "ok"
    assert after["hosts"]["t3"]["appliedHash"] != bound_before["appliedHash"]


# --- T13: the mode table -----------------------------------------------------


@pytest.mark.parametrize(
    "name,expected",
    [("full", "fast"), ("cheap", "slow"), ("maintenance", "slow")],
)
def test_t13_mode_table_fixed_rows(store_file, pm_store, name, expected):
    definition = find_def(automations.load_doc(), "pm-pass")
    assert automations.effective_pace(definition, mode_name=name, ready=0) == expected


def test_t13_auto_threshold_is_five_ready_items(store_file, pm_store):
    definition = find_def(automations.load_doc(), "pm-pass")
    assert automations.AUTO_THRESHOLD == 5
    assert automations.effective_pace(definition, mode_name="auto", ready=4) == "slow"
    assert automations.effective_pace(definition, mode_name="auto", ready=5) == "fast"


def test_t13_travel_pauses_whatever_the_pace(store_file, pm_store):
    doc = automations.load_doc()
    assert automations.effective_pace(find_def(doc, "pm-pass"), mode_name="travel", ready=0) == (
        "paused"
    )
    find_def(doc, "pm-pass")["pace"] = "fast"
    assert automations.effective_pace(find_def(doc, "pm-pass"), mode_name="travel", ready=9) == (
        "paused"
    )


def test_t13_fixed_pace_overrides_the_mode_table(store_file, pm_store):
    doc = automations.load_doc()
    definition = find_def(doc, "pm-pass")
    definition["pace"] = "slow"
    assert automations.effective_pace(definition, mode_name="full", ready=9) == "slow"
    definition["pace"] = "fast"
    assert automations.effective_pace(definition, mode_name="cheap", ready=0) == "fast"


def test_t13_unknown_mode_is_treated_as_auto(store_file, pm_store):
    mode_mod.mode_path().parent.mkdir(parents=True, exist_ok=True)
    mode_mod.mode_path().write_text(
        json.dumps(
            {
                "mode": "hyperdrive",
                "updatedAt": "2026-11-23T10:00:00Z",
                "updatedBy": "actor-1",
                "source": "file",
            }
        ),
        encoding="utf-8",
    )
    assert mode_mod.effective_mode() == "auto"
    host = FakeHost()
    automations.apply(host)
    assert host.writes[1]["fields"]["schedule"] == {"type": "interval", "minutes": 240}
    assert host.writes[1]["fields"]["enabled"] is True


def test_t13_invalid_mode_file_is_exit_4_with_zero_host_writes(store_file, pm_store):
    mode_mod.mode_path().parent.mkdir(parents=True, exist_ok=True)
    mode_mod.mode_path().write_text("{oops", encoding="utf-8")
    host = FakeHost()
    with pytest.raises(automations.AutomationValidationError) as exc:
        automations.apply(host)
    assert exc.value.exit_code == 4
    assert host.writes == []
    assert not store_file.exists()


def test_t13_travel_apply_pauses_pm_pass_in_one_write(store_file, pm_store):
    mode_mod.write_mode("travel", actor="tester")
    host = FakeHost()
    automations.apply(host)
    pass_create = next(w for w in host.writes if w["title"].startswith("[digidev:pm-pass]"))
    assert pass_create["fields"]["enabled"] is False


def test_interval_outside_bounds_is_exit_4_before_any_host_call(store_file, pm_store):
    definition = find_def(automations.load_doc(), "pm-pass")
    assert (automations.MIN_MINUTES, automations.MAX_MINUTES) == (15, 240)
    for minutes in (10, 0, 241):
        with pytest.raises(automations.AutomationValidationError) as exc:
            automations.desired_schedule(definition, interval=minutes)
        assert exc.value.exit_code == 4
    assert automations.desired_schedule(definition, pace="fast") == {
        "type": "interval",
        "minutes": 60,
    }
    assert automations.desired_schedule(definition, pace="slow") == {
        "type": "interval",
        "minutes": 240,
    }


def test_ready_items_count_now_and_next_open_only(store_file, pm_store):
    add_ready_items(pm_store, 3, column="now")
    add_ready_items(pm_store, 2, column="next")
    pm.add_task(str(pm_store), title="later one", column="later", status="open")
    pm.add_task(str(pm_store), title="done one", column="now", status="done")
    assert automations.ready_item_count() == 5
    definition = find_def(automations.load_doc(), "pm-pass")
    assert automations.effective_pace(definition, mode_name="auto", ready=5) == "fast"
    host = FakeHost()
    automations.apply(host)
    assert host.writes[1]["fields"]["schedule"] == {"type": "interval", "minutes": 60}


# --- T20: host unreachable ---------------------------------------------------


def test_t20_host_unreachable_is_exit_6_and_changes_nothing(store_file, pm_store):
    host = FakeHost(fail_on={"list"})
    with pytest.raises(automations.AutomationHostError) as exc:
        automations.apply(host)
    assert exc.value.exit_code == 6
    assert exc.value.kind == "host"
    assert host.writes == []
    assert not store_file.exists()


def test_t20_create_failure_is_exit_6_pending_and_other_definitions_continue(
    store_file, pm_store
):
    host = FakeHost(fail_on={"create"})
    result = automations.apply(host)
    assert result["ok"] is False
    assert sorted(e["id"] for e in result["errors"]) == ["daily-report", "pm-pass"]
    doc = automations.load_doc()
    assert find_def(doc, "daily-report")["state"] == "pending"
    assert find_def(doc, "pm-pass")["state"] == "pending"
    assert find_def(doc, "daily-report")["hosts"] == {}
    assert find_def(doc, "pm-pass")["hosts"] == {}


# --- T22: mode set re-applies pm-pass ---------------------------------------


def test_t22_mode_set_full_changes_interval_in_one_write(store_file, pm_store, monkeypatch):
    mode_mod.write_mode("auto", actor="tester")
    host = FakeHost()
    automations.apply(host)
    monkeypatch.setattr(automations, "default_host", lambda: host)
    automations.install_mode_hook()

    seen = len(host.writes)
    mode_mod.write_mode("full", actor="tester")
    assert mode_mod.read_mode().mode == "full"
    new_writes = host.writes[seen:]
    assert len(new_writes) == 1
    assert new_writes[0]["fields"] == {"schedule": {"type": "interval", "minutes": 60}}


def test_t22_mode_set_travel_pauses_in_one_write(store_file, pm_store, monkeypatch):
    mode_mod.write_mode("auto", actor="tester")
    host = FakeHost()
    automations.apply(host)
    monkeypatch.setattr(automations, "default_host", lambda: host)
    automations.install_mode_hook()

    seen = len(host.writes)
    mode_mod.write_mode("travel", actor="tester")
    new_writes = host.writes[seen:]
    assert len(new_writes) == 1
    assert new_writes[0]["fields"] == {"enabled": False}


def test_t22_mode_set_host_failure_keeps_mode_and_marks_pending(
    store_file, pm_store, monkeypatch
):
    mode_mod.write_mode("auto", actor="tester")
    host = FakeHost()
    automations.apply(host)
    monkeypatch.setattr(automations, "default_host", lambda: host)
    automations.install_mode_hook()
    host.fail_on = {"update"}

    with pytest.raises(mode_mod.AfterSetError) as exc:
        mode_mod.write_mode("full", actor="tester")
    assert exc.value.exit_code == 6
    assert exc.value.kind == "host"
    assert mode_mod.read_mode().mode == "full"
    assert find_def(automations.load_doc(), "pm-pass")["state"] == "pending"


def test_t22_mode_set_without_host_still_works(home):
    res = cli(home, "mode", "set", "full", "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["mode"] == "full"
    assert not (home / ".digidev" / "automations.json").exists()


def test_mode_hook_is_installed_once():
    automations.install_mode_hook()
    automations.install_mode_hook()
    assert mode_mod.AFTER_SET_HOOKS == [automations.mode_after_set_hook]


def test_mode_hook_with_invalid_store_is_exit_6_and_keeps_mode(
    store_file, pm_store, monkeypatch
):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text("{oops", encoding="utf-8")
    monkeypatch.setattr(automations, "default_host", lambda: FakeHost())
    automations.install_mode_hook()
    with pytest.raises(mode_mod.AfterSetError) as exc:
        mode_mod.write_mode("cheap", actor="tester")
    assert exc.value.exit_code == 6
    assert exc.value.kind == "host"
    assert mode_mod.read_mode().mode == "cheap"


# --- T5: a crashed create is bound, never duplicated --------------------------


def test_t5_crash_after_create_binds_tagged_orphan_without_second_create(
    store_file, pm_store
):
    host = FakeHost()
    automations.apply(host, ids=["pm-pass"])
    doc = automations.load_doc()
    orphan_id = find_def(doc, "pm-pass")["hosts"]["t3"]["scheduledTaskId"]
    find_def(doc, "pm-pass")["hosts"] = {}
    automations.save_doc(doc)

    result = automations.apply(host, ids=["pm-pass"])
    action = result["actions"][0]
    assert action["action"] == "none"
    assert action["task_id"] == orphan_id
    assert action["reason"] == "bound tagged orphan"
    assert [w["op"] for w in host.writes] == ["create"]
    bound = find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]
    assert bound["scheduledTaskId"] == orphan_id
    assert bound["appliedHash"] == action["hash"]


def test_bound_scheduled_task_missing_is_pending_and_never_recreated(
    store_file, pm_store
):
    host = FakeHost()
    automations.apply(host)
    before_doc = automations.load_doc()
    bound = find_def(before_doc, "pm-pass")["hosts"]["t3"]
    host.tasks.pop(bound["scheduledTaskId"])
    before = len(host.writes)

    result = automations.apply(host, ids=["pm-pass"])
    assert result["ok"] is False
    assert [e["id"] for e in result["errors"]] == ["pm-pass"]
    assert [w["op"] for w in host.writes[before:]] == []
    after = find_def(automations.load_doc(), "pm-pass")
    assert after["state"] == "pending"
    assert after["hosts"]["t3"]["scheduledTaskId"] == bound["scheduledTaskId"]
    assert after["hosts"]["t3"]["appliedHash"] == bound["appliedHash"]


# --- canonical schedule shape ------------------------------------------------


def test_live_every_ms_interval_is_read_as_minutes(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    doc = automations.load_doc()
    bound_id = find_def(doc, "pm-pass")["hosts"]["t3"]["scheduledTaskId"]
    host.tasks[bound_id]["schedule"] = {"type": "interval", "everyMs": 240 * 60 * 1000}

    listed = automations.list_definitions(host)
    row = next(r for r in listed["definitions"] if r["id"] == "pm-pass")
    assert row["schedule_differs"] is False
    assert row["drift"] is False

    before = len(host.writes)
    result = automations.apply(host)
    assert result["ok"] is True
    assert len(host.writes) == before


def test_changed_fields_are_written_one_update_each(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    doc = automations.load_doc()
    bound_id = find_def(doc, "pm-pass")["hosts"]["t3"]["scheduledTaskId"]
    host.tasks[bound_id]["schedule"] = {"type": "interval", "minutes": 60}
    host.tasks[bound_id]["enabled"] = False
    host.tasks[bound_id]["prompt"] = "edited in the UI"
    before = len(host.writes)

    result = automations.apply(host, ids=["pm-pass"])
    assert result["ok"] is True
    assert [list(w["fields"]) for w in host.writes[before:]] == [
        ["schedule"],
        ["enabled"],
        ["prompt"],
    ]


# --- adapter failures stay generic -------------------------------------------


def test_adapter_exception_is_normalized_at_the_host_boundary():
    def leaky():
        raise ValueError("http" + "s://hooks.example/x tok" + "en=abc")

    with pytest.raises(automations.AutomationHostError) as exc:
        automations.call_host(leaky)
    assert exc.value.exit_code == 6
    assert "http" + "s://" not in str(exc.value)
    assert "tok" + "en" not in str(exc.value)
    assert "abc" not in str(exc.value)


def test_generic_adapter_exception_on_list_is_exit_6_with_zero_writes(store_file):
    class BrokenList(FakeHost):
        def list_tasks(self):
            raise RuntimeError("http" + "s://hooks.example/x tok" + "en=abc")

    host = BrokenList()
    with pytest.raises(automations.AutomationHostError) as exc:
        automations.apply(host)
    assert exc.value.exit_code == 6
    assert host.writes == []
    assert not store_file.exists()


def test_generic_adapter_exception_on_create_is_pending_and_safe(store_file, pm_store):
    class BrokenCreate(FakeHost):
        def create(self, **kwargs):
            raise RuntimeError("tok" + "en=abc prompt text")

    result = automations.apply(BrokenCreate())
    assert result["ok"] is False
    dumped = json.dumps(result)
    assert "abc" not in dumped
    assert "prompt text" not in dumped
    assert find_def(automations.load_doc(), "pm-pass")["state"] == "pending"


# --- T23: a schedule write is not drift -------------------------------------

def test_t23_schedule_only_write_leaves_no_drift_and_no_prompt_write(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    after_first = len(host.writes)
    doc = automations.load_doc()
    find_def(doc, "pm-pass")["pace"] = "fast"
    automations.save_doc(doc)
    automations.apply(host)

    rows = {row["id"]: row for row in automations.list_definitions(host)["definitions"]}
    assert rows["pm-pass"]["drift"] is False
    assert rows["pm-pass"]["schedule_differs"] is False
    assert rows["pm-pass"]["bound"] is True

    bound_hash = find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]["appliedHash"]
    seen = len(host.writes)
    result = automations.apply(host)
    assert result["ok"] is True
    assert host.writes[seen:] == []
    assert find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]["appliedHash"] == bound_hash
    assert not any("prompt" in w["fields"] for w in host.writes[after_first:])


def test_t23_drift_is_reported_and_restored(store_file, pm_store):
    host = FakeHost()
    automations.apply(host)
    bound_id = find_def(automations.load_doc(), "pm-pass")["hosts"]["t3"]["scheduledTaskId"]
    host.tasks[bound_id]["prompt"] = "edited in the scheduler UI"

    row = next(
        r for r in automations.list_definitions(host)["definitions"] if r["id"] == "pm-pass"
    )
    assert row["drift"] is True
    assert row["schedule_differs"] is False

    seen = len(host.writes)
    automations.apply(host)
    restored = host.writes[seen:]
    assert len(restored) == 1
    assert restored[0]["op"] == "update"
    assert list(restored[0]["fields"]) == ["prompt"]
    assert restored[0]["fields"]["prompt"] != "edited in the scheduler UI"
    assert next(
        r for r in automations.list_definitions(host)["definitions"] if r["id"] == "pm-pass"
    )["drift"] is False


# --- CLI: exits and JSON -----------------------------------------------------


def test_cli_list_invalid_file_exit_4(home, store_file):
    store_file.parent.mkdir(parents=True, exist_ok=True)
    store_file.write_text("{oops", encoding="utf-8")
    res = cli(home, "automations", "list", "--json")
    assert res.returncode == 4
    assert json.loads(res.stdout)["error"] == "validation"


def test_cli_apply_unknown_id_exit_2(home):
    res = cli(home, "automations", "apply", "--id", "nope", "--json")
    assert res.returncode == 2
    assert json.loads(res.stdout)["error"] == "usage"


def test_cli_disable_unknown_id_exit_2(home):
    res = cli(home, "automations", "disable", "nope", "--json")
    assert res.returncode == 2
    assert json.loads(res.stdout)["error"] == "usage"


def test_cli_disable_writes_definition_without_host(home, store_file):
    res = cli(home, "automations", "disable", "pm-pass", "--json")
    assert res.returncode == 0, res.stderr
    body = json.loads(res.stdout)
    assert body["enabled"] is False
    assert body["hostWrite"] is False
    doc = json.loads(store_file.read_text(encoding="utf-8"))
    assert find_def(doc, "pm-pass")["enabled"] is False
    assert find_def(doc, "pm-pass")["revision"] == 1
    assert doc["revision"] == 1


def test_cli_io_error_exit_5(home, tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("x", encoding="utf-8")
    env = {"DIGIDEV_AUTOMATIONS_FILE": str(blocker / "automations.json")}
    res = cli(home, "automations", "list", "--json", env=env)
    assert res.returncode == 5
    assert json.loads(res.stdout)["error"] == "io"


def test_cli_automations_without_subcommand_is_usage_exit_1(home):
    res = cli(home, "automations")
    assert res.returncode == 1


# --- content and secrecy -----------------------------------------------------


def _banned_tokens():
    return [
        "/Users" + "/",
        "private" + "/lanes",
        "apo" + "llo",
        "ga" + "ia",
        "ze" + "us",
        "data" + "tap",
        "deep" + "seek",
        "gl" + "m-",
        "clau" + "de",
        "gp" + "t-",
        "son" + "net",
        "http" + "://",
        "http" + "s://",
        "webhook" + "Url",
        "gh" + "p_",
        "bearer" + " ",
    ]


def test_de_personalisation_and_no_secrets_in_sources():
    targets = [LIB / "automations.py", Path(__file__)]
    for target in targets:
        text = target.read_text(encoding="utf-8")
        for token in _banned_tokens():
            assert token not in text, f"{token!r} must not appear in {target.name}"


def test_automations_module_default_path_is_house_local():
    text = (LIB / "automations.py").read_text(encoding="utf-8")
    assert "~/.digidev" in text
