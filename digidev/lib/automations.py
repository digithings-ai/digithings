"""Host-neutral automation definitions, the apply engine and the CLI engine.

Contract: PM dashboard spec, sections 6.1-6.5. The workspace mode comes from
`mode.py` (read only: automations never write it) and the open ready-item count
comes from `pm.py`. Definitions live in their own file so the PM store holds
entities only (D9).

No URL, token or prompt body is ever stored, logged or printed: the applied
prompt is a template marker that the versioned overlay replaces in a later leaf.
"""

from __future__ import annotations

import copy
import fcntl
import hashlib
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

import mode as mode_mod
import pm as pm_mod

AUTOMATIONS_VERSION = "1.0.0"
FAST_MINUTES = 60
SLOW_MINUTES = 240
MIN_MINUTES = 15
MAX_MINUTES = 240
AUTO_THRESHOLD = 5

KINDS = ("scheduled-report", "scheduled-prompt", "webhook-prompt")
CREATABLE_KINDS = ("scheduled-report", "scheduled-prompt")
PACES = ("auto", "fast", "slow")
STATES = ("ok", "pending")
PACE_MINUTES = {"fast": FAST_MINUTES, "slow": SLOW_MINUTES}
READY_COLUMNS = ("now", "next")

DAILY_REPORT_SCHEDULE = {"type": "fixed_time", "timeOfDay": "18:00"}
WEBHOOK_SCHEDULE = {"type": "webhook"}



# --- errors ------------------------------------------------------------------


class AutomationError(Exception):
    """Base error. `exit_code` and `kind` follow the automations contract."""

    exit_code = 1
    kind = "error"


class AutomationUsageError(AutomationError):
    """Unknown definition id."""

    exit_code = 2
    kind = "usage"


class AutomationLockError(AutomationError):
    """Another writer holds the definitions lock, or the revision moved."""

    exit_code = 3
    kind = "lock"


class AutomationValidationError(AutomationError):
    """Invalid definitions file, invalid mode file or an out-of-bounds interval."""

    exit_code = 4
    kind = "validation"


class AutomationIOError(AutomationError):
    """The definitions file or its directory could not be read or written."""

    exit_code = 5
    kind = "io"


class AutomationHostError(AutomationError):
    """The scheduler host refused or could not answer."""

    exit_code = 6
    kind = "host"


# --- definitions store -------------------------------------------------------


def automations_path(path=None):
    """Definitions file: explicit path, then $DIGIDEV_AUTOMATIONS_FILE, then ~/.digidev."""
    if path is not None:
        return Path(path).expanduser()
    env = os.environ.get("DIGIDEV_AUTOMATIONS_FILE")
    if env:
        return Path(env).expanduser()
    return Path(os.path.expanduser("~/.digidev/automations.json"))


def default_actor(actor=None):
    return actor or os.environ.get("DIGIDEV_ACTOR") or "unknown"


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _definition(definition_id, kind, *, enabled, pace, template):
    return {
        "id": definition_id,
        "kind": kind,
        "enabled": enabled,
        "pace": pace,
        "template": {"name": template, "version": "1"},
        "schedule": None,
        "hosts": {},
        "state": "ok",
        "revision": 0,
        "updatedAt": None,
        "updatedBy": None,
    }


def _default_doc():
    return {
        "automationsVersion": AUTOMATIONS_VERSION,
        "revision": 0,
        "updatedAt": None,
        "updatedBy": None,
        "definitions": [
            _definition("daily-report", "scheduled-report", enabled=False, pace=None,
                        template="eod-report"),
            _definition("pm-pass", "scheduled-prompt", enabled=True, pace="auto",
                        template="pm-pass"),
            _definition("forgejo-merge", "webhook-prompt", enabled=True, pace=None,
                        template="forgejo-merge"),
        ],
    }


def _validate_binding(binding):
    if not isinstance(binding, dict):
        raise AutomationValidationError("hosts.t3 must be an object")
    task_id = binding.get("scheduledTaskId")
    if not isinstance(task_id, str) or not task_id.strip():
        raise AutomationValidationError("hosts.t3.scheduledTaskId must be a non-empty string")
    if binding.get("appliedHash") is not None and not isinstance(binding["appliedHash"], str):
        raise AutomationValidationError("hosts.t3.appliedHash must be a string or null")
    revision = binding.get("appliedRevision")
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)):
        raise AutomationValidationError("hosts.t3.appliedRevision must be an integer or null")


def _validate_definition(definition, seen):
    if not isinstance(definition, dict):
        raise AutomationValidationError("each definition must be an object")
    definition_id = definition.get("id")
    if not isinstance(definition_id, str) or not definition_id.strip():
        raise AutomationValidationError("definition.id must be a non-empty string")
    if definition_id in seen:
        raise AutomationValidationError(f"duplicate definition id {definition_id!r}")
    seen.add(definition_id)
    if definition.get("kind") not in KINDS:
        raise AutomationValidationError(f"definition.kind must be one of {KINDS}")
    if not isinstance(definition.get("enabled"), bool):
        raise AutomationValidationError("definition.enabled must be a boolean")
    if definition.get("pace") is not None and definition.get("pace") not in PACES:
        raise AutomationValidationError(f"definition.pace must be one of {PACES} or null")
    template = definition.get("template")
    if not isinstance(template, dict):
        raise AutomationValidationError("definition.template must be an object")
    for key in ("name", "version"):
        if not isinstance(template.get(key), str) or not template[key].strip():
            raise AutomationValidationError(f"definition.template.{key} must be a string")
    schedule = definition.get("schedule")
    if schedule is not None and not isinstance(schedule, dict):
        raise AutomationValidationError("definition.schedule must be an object or null")
    hosts = definition.get("hosts")
    if not isinstance(hosts, dict):
        raise AutomationValidationError("definition.hosts must be an object")
    if "t3" in hosts:
        _validate_binding(hosts["t3"])
    if definition.get("state") not in STATES:
        raise AutomationValidationError(f"definition.state must be one of {STATES}")
    revision = definition.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise AutomationValidationError("definition.revision must be an integer")
    for key in ("updatedAt", "updatedBy"):
        if definition.get(key) is not None and not isinstance(definition.get(key), str):
            raise AutomationValidationError(f"definition.{key} must be a string or null")


def _validate_doc(data):
    if not isinstance(data, dict):
        raise AutomationValidationError("automations file must hold a JSON object")
    version = data.get("automationsVersion")
    if not isinstance(version, str) or not version.strip():
        raise AutomationValidationError("missing automationsVersion")
    revision = data.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int):
        raise AutomationValidationError("revision must be an integer")
    for key in ("updatedAt", "updatedBy"):
        if data.get(key) is not None and not isinstance(data.get(key), str):
            raise AutomationValidationError(f"{key} must be a string or null")
    definitions = data.get("definitions")
    if not isinstance(definitions, list):
        raise AutomationValidationError("definitions must be a list")
    seen = set()
    for definition in definitions:
        _validate_definition(definition, seen)


def load_doc(path=None):
    """Read the definitions. A missing file means the three defaults, read-only."""
    target = automations_path(path)
    try:
        if not target.exists():
            parent = target.parent
            if parent.exists() and not parent.is_dir():
                raise AutomationIOError(f"{parent} is not a directory")
            return _default_doc()
        raw = target.read_text(encoding="utf-8")
    except AutomationIOError:
        raise
    except UnicodeDecodeError as exc:
        raise AutomationValidationError(f"automations file is not UTF-8: {exc}") from exc
    except OSError as exc:
        raise AutomationIOError(str(exc)) from exc
    if not raw.strip():
        raise AutomationValidationError("empty automations file")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AutomationValidationError(f"unreadable JSON: {exc}") from exc
    _validate_doc(data)
    return data


def _atomic_write(path, doc):
    """Temp file, fsync, then rename, 0600. Same pattern as pm and mode."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(doc, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def save_doc(doc, path=None):
    target = automations_path(path)
    _validate_doc(doc)
    try:
        _atomic_write(target, doc)
    except OSError as exc:
        raise AutomationIOError(str(exc)) from exc


@contextmanager
def _locked(path):
    lock = path.parent / f"{path.name}.lock"
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        raise AutomationIOError(str(exc)) from exc
    handle = os.fdopen(fd, "w")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise AutomationLockError("automations are locked by another writer") from exc
    except OSError as exc:
        handle.close()
        raise AutomationIOError(str(exc)) from exc
    try:
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _commit(doc, expected_revision, path):
    """Refuse to commit a binding when the file moved under us (exit 3)."""
    fresh = load_doc(path)
    if int(fresh.get("revision", 0)) != int(expected_revision):
        raise AutomationLockError(
            f"revision mismatch: expected {expected_revision}, "
            f"found {fresh.get('revision')}"
        )
    save_doc(doc, path)


# --- pace and schedule -------------------------------------------------------


def effective_pace(definition, *, mode_name, ready):
    """`fast`, `slow`, `paused`, or None when the definition carries no pace.

    A fixed pace overrides the mode table except travel, which always pauses
    (D14). `auto` follows the mode table and the open ready-item count.
    """
    pace = definition.get("pace")
    if pace is None:
        return None
    if mode_name == "travel":
        return "paused"
    if pace in PACE_MINUTES:
        return pace
    if mode_name == "full":
        return "fast"
    if mode_name in ("maintenance", "cheap"):
        return "slow"
    return "fast" if int(ready) >= AUTO_THRESHOLD else "slow"


def check_interval(minutes):
    if isinstance(minutes, bool) or not isinstance(minutes, int):
        raise AutomationValidationError("interval must be an integer number of minutes")
    if minutes < MIN_MINUTES or minutes > MAX_MINUTES:
        raise AutomationValidationError(
            f"interval {minutes} is outside the {MIN_MINUTES}-{MAX_MINUTES} minute bounds"
        )
    return minutes


def desired_schedule(definition, *, pace=None, interval=None):
    """The schedule a definition should have on the host right now."""
    kind = definition["kind"]
    if kind == "scheduled-report":
        return dict(DAILY_REPORT_SCHEDULE)
    if kind == "webhook-prompt":
        return dict(WEBHOOK_SCHEDULE)
    minutes = interval if interval is not None else PACE_MINUTES.get(pace, SLOW_MINUTES)
    check_interval(minutes)
    return {"type": "interval", "minutes": minutes}


def canonical_schedule(schedule):
    """Normalize a live schedule to the form the engine compares and writes.

    The adapter contract is canonical in both directions: an interval is
    ``{"type": "interval", "minutes": N}`` and a fixed time is
    ``{"type": "fixed_time", "timeOfDay": "HH:MM"}``. A real scheduler reports
    intervals as ``everyMs``, so an adapter that passes that shape through is
    read as minutes here instead of showing drift forever.
    """
    if not isinstance(schedule, dict):
        return schedule
    if schedule.get("type") != "interval":
        return dict(schedule)
    minutes = schedule.get("minutes")
    if isinstance(minutes, int) and not isinstance(minutes, bool):
        return {"type": "interval", "minutes": minutes}
    every_ms = schedule.get("everyMs")
    if isinstance(every_ms, (int, float)) and not isinstance(every_ms, bool) and every_ms > 0:
        return {"type": "interval", "minutes": int(every_ms // 60000)}
    return dict(schedule)


def ready_item_count(pm_path=None):
    """Open tasks in the `now` and `next` columns of the PM store."""
    total = 0
    for column in READY_COLUMNS:
        try:
            data = pm_mod.list_tasks(pm_path, column=column, status="open")
        except pm_mod.PMError as exc:
            raise AutomationValidationError(f"pm store is unusable: {exc}") from exc
        total += int(data.get("count", 0))
    return total


def _resolve_context(pm_path=None):
    try:
        mode_name = mode_mod.effective_mode()
    except mode_mod.ModeError as exc:
        raise AutomationValidationError(f"workspace mode is invalid: {exc}") from exc
    return mode_name, ready_item_count(pm_path)


def applied_hash(definition, schedule, enabled):
    """SHA-256 over canonical JSON of (template version, schedule, enabled)."""
    payload = {
        "templateVersion": definition["template"]["version"],
        "schedule": schedule,
        "enabled": bool(enabled),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def template_prompt(definition):
    """Prompt marker for this leaf; the versioned overlay supplies real text later."""
    template = definition["template"]
    return (
        f"Automation {definition['id']} "
        f"(template {template['name']} v{template['version']}). "
        "The prompt text is read from the versioned template overlay."
    )


# --- host port ---------------------------------------------------------------


class Host(Protocol):
    """Thin scheduler adapter. No scheduling logic lives here or there.

    Schedules cross this boundary in one canonical shape, in both directions:
    ``{"type": "interval", "minutes": N}`` or
    ``{"type": "fixed_time", "timeOfDay": "HH:MM"}``. An adapter whose host
    uses another wire form (for example an interval in milliseconds) must
    translate on write and normalize on read. Exceptions must not carry
    adapter text: the engine reports a fixed detail (spec 6.4 rule 2).
    """

    def list_tasks(self) -> list[dict]:
        """Live tasks: scheduledTaskId, title, enabled, schedule, prompt."""
        ...

    def create(self, *, title, prompt, schedule, enabled, client_request_id) -> dict:
        """Create one task and return it, including its scheduledTaskId."""
        ...

    def update(self, task_id, *, fields: dict) -> dict:
        """Update changed fields only, by stable host id."""
        ...


def call_host(fn, /, *args, **kwargs):
    """Run one adapter call, never letting adapter text cross the boundary.

    An exception raised by an adapter can quote the request: a webhook URL, a
    token or prompt text. The engine keeps the failure generic and drops the
    cause, so nothing untrusted can reach a log or a ``--json`` document.
    """
    try:
        return fn(*args, **kwargs)
    except AutomationHostError:
        raise AutomationHostError("host adapter reported a failure") from None
    except Exception as exc:
        raise AutomationHostError(
            f"host adapter raised {type(exc).__name__}"
        ) from None


def default_host():
    """No host adapter in this leaf (AUT-02 installs the real one)."""
    return None


def index_tasks(host):
    """Index one host listing by scheduledTaskId."""
    tasks = call_host(host.list_tasks)
    return {
        task.get("scheduledTaskId"): task
        for task in tasks
        if isinstance(task, dict) and task.get("scheduledTaskId")
    }


def create_definition(host, definition, *, schedule, enabled, prompt):
    """Create a task for a create-kind definition. Webhook prompts are refused."""
    if definition["kind"] not in CREATABLE_KINDS:
        raise AutomationHostError(
            f"{definition['kind']} is updated in place and is never created"
        )
    definition_id = definition["id"]
    return call_host(
        host.create,
        title=f"[digidev:{definition_id}] {definition['template']['name']}",
        prompt=prompt,
        schedule=schedule,
        enabled=bool(enabled),
        client_request_id=f"digidev:{definition_id}:"
        f"{applied_hash(definition, schedule, enabled)}",
    )


# --- planning ----------------------------------------------------------------


def _binding(definition):
    return (definition.get("hosts") or {}).get("t3") or {}


def _binding_doc(task_id, digest, revision):
    return {
        "t3": {
            "scheduledTaskId": task_id,
            "appliedHash": digest,
            "appliedRevision": revision,
        }
    }


def _select(doc, ids):
    if not ids:
        return list(doc["definitions"])
    known = {d["id"] for d in doc["definitions"]}
    unknown = sorted(i for i in ids if i not in known)
    if unknown:
        raise AutomationUsageError(f"unknown automation: {', '.join(unknown)}")
    wanted = set(ids)
    return [d for d in doc["definitions"] if d["id"] in wanted]


def _plan_one(definition, *, mode_name, ready, live_index, host_present):
    kind = definition["kind"]
    pace = effective_pace(definition, mode_name=mode_name, ready=ready)
    paused = pace == "paused"
    binding = _binding(definition)
    task_id = binding.get("scheduledTaskId")
    live = live_index.get(task_id) if task_id else None
    enabled = bool(definition["enabled"]) and not paused
    schedule = _desired_schedule_for(definition, pace=pace, live=live)
    prompt = template_prompt(definition)
    action = {
        "id": definition["id"],
        "kind": kind,
        "action": "none",
        "reason": "",
        "error": None,
        "enabled": enabled,
        "pace": pace,
        "schedule": schedule,
        "hash": applied_hash(definition, schedule, enabled),
        "task_id": task_id,
        "fields": {},
    }

    if not host_present:
        if task_id is not None:
            action.update(action="update", reason="no host adapter: live state unknown")
        elif kind in CREATABLE_KINDS:
            action.update(action="create", reason="unbound")
        else:
            action.update(
                action="skip", reason="webhook-prompt is updated in place, never created"
            )
        return action

    if task_id and live is None:
        # A bound task the host does not list is reported, never re-created:
        # a create here would duplicate scheduled work on a stale listing
        # (6.4 rule 1 limits create to definitions with no binding).
        action.update(
            action="update",
            reason="bound task missing",
            error=f"host reports no task {task_id}",
        )
        return action

    recovered = False
    if live is None and kind in CREATABLE_KINDS:
        # T5: a create that succeeded before the binding was written leaves a
        # task tagged `[digidev:<id>]`. Bind it instead of creating a second.
        orphan = _tagged_task(live_index, definition["id"])
        if orphan is not None:
            task_id = orphan["scheduledTaskId"]
            live = orphan
            action["task_id"] = task_id
            recovered = True

    if live is None:
        if kind in CREATABLE_KINDS:
            action.update(action="create", reason="unbound")
        else:
            action.update(
                action="skip", reason="webhook-prompt is updated in place, never created"
            )
        return action

    live_schedule = canonical_schedule(live.get("schedule"))
    fields = {}
    reasons = []
    if live_schedule != schedule:
        fields["schedule"] = schedule
        reasons.append("schedule differs")
    if bool(live.get("enabled")) != enabled:
        fields["enabled"] = enabled
        reasons.append("enabled differs")
    if live.get("prompt") != prompt:
        fields["prompt"] = prompt
        reasons.append("prompt drift")
    action["fields"] = fields
    if fields:
        action.update(action="update", reason=", ".join(reasons))
    elif recovered:
        action["reason"] = "bound tagged orphan"
    else:
        action["reason"] = "in sync"
    return action


def _tagged_task(live_index, definition_id):
    """The live task whose title carries this definition's `[digidev:<id>]` tag."""
    tag = f"[digidev:{definition_id}]"
    for task in live_index.values():
        title = task.get("title")
        if isinstance(title, str) and title.startswith(tag):
            return task
    return None


def _desired_schedule_for(definition, *, pace, live):
    """Pausing never rewrites the interval: it is runtime state, not drift."""
    if definition["kind"] == "scheduled-prompt" and pace == "paused":
        schedule = (live or {}).get("schedule")
        if isinstance(schedule, dict):
            return canonical_schedule(schedule)
    resolved = pace if pace in PACE_MINUTES else None
    return desired_schedule(definition, pace=resolved)


def plan(doc, host=None, *, ids=None, pm_path=None):
    """What apply would do, per definition. Reads the host when there is one."""
    mode_name, ready = _resolve_context(pm_path)
    live_index = index_tasks(host) if host is not None else {}
    return [
        _plan_one(
            definition,
            mode_name=mode_name,
            ready=ready,
            live_index=live_index,
            host_present=host is not None,
        )
        for definition in _select(doc, ids)
    ]


# --- apply -------------------------------------------------------------------


def apply(host=None, *, ids=None, path=None, dry_run=False, actor=None, pm_path=None):
    """Reconcile the definitions with the host.

    Whole-run failures raise: no host (6), host unreachable (6), lock (3),
    invalid definitions or mode (4), IO (5). A failure on one definition marks
    it `pending`, leaves its binding untouched, and is reported in `errors` so
    the caller can exit 6 at the end.
    """
    target = automations_path(path)
    doc = load_doc(target)
    _select(doc, ids)
    if dry_run:
        actions = plan(doc, host, ids=ids, pm_path=pm_path)
        return {
            "ok": True,
            "dryRun": True,
            "revision": doc["revision"],
            "actions": actions,
            "errors": [],
        }
    if host is None:
        raise AutomationHostError("no host adapter configured")

    actor_name = default_actor(actor)
    with _locked(target):
        doc = load_doc(target)
        revision_before = int(doc.get("revision", 0))
        actions = plan(doc, host, ids=ids, pm_path=pm_path)
        errors = []
        dirty = False

        for action in actions:
            definition = next(d for d in doc["definitions"] if d["id"] == action["id"])
            snapshot = copy.deepcopy(definition)
            new_revision = int(snapshot.get("revision", 0)) + 1
            task_id = action["task_id"]
            digest = action["hash"]

            if action["error"] is not None:
                definition["state"] = "pending"
                errors.append({"id": definition["id"], "detail": action["error"]})
            elif action["action"] == "create":
                try:
                    created = create_definition(
                        host,
                        definition,
                        schedule=action["schedule"],
                        enabled=action["enabled"],
                        prompt=template_prompt(definition),
                    )
                except AutomationHostError as exc:
                    definition["state"] = "pending"
                    errors.append({"id": definition["id"], "detail": str(exc)})
                else:
                    created_id = (
                        created.get("scheduledTaskId")
                        if isinstance(created, dict)
                        else None
                    )
                    if not created_id:
                        definition["state"] = "pending"
                        errors.append(
                            {"id": definition["id"], "detail": "host returned no task id"}
                        )
                    else:
                        definition["hosts"] = _binding_doc(created_id, digest, new_revision)
                        definition["state"] = "ok"
            elif action["action"] == "update":
                if action["fields"]:
                    try:
                        # 6.4 rule 5: one update per field, so a pace change can
                        # never carry a prompt write with it.
                        for name in ("schedule", "enabled", "prompt"):
                            if name in action["fields"]:
                                call_host(
                                    host.update,
                                    task_id,
                                    fields={name: action["fields"][name]},
                                )
                    except AutomationHostError as exc:
                        definition["state"] = "pending"
                        errors.append({"id": definition["id"], "detail": str(exc)})
                    else:
                        definition["hosts"] = _binding_doc(task_id, digest, new_revision)
                        definition["state"] = "ok"
                else:
                    definition["hosts"] = _binding_doc(task_id, digest, new_revision)
                    definition["state"] = "ok"
            elif action["action"] == "none":
                current = _binding(definition)
                if (
                    current.get("scheduledTaskId") != task_id
                    or current.get("appliedHash") != digest
                    or current.get("appliedRevision") != snapshot.get("revision")
                ):
                    definition["hosts"] = _binding_doc(task_id, digest, new_revision)
                    definition["state"] = "ok"

            if definition != snapshot:
                definition["revision"] = new_revision
                definition["updatedAt"] = _now()
                definition["updatedBy"] = actor_name
                dirty = True

        if dirty:
            doc["revision"] = revision_before + 1
            doc["updatedAt"] = _now()
            doc["updatedBy"] = actor_name
            _commit(doc, revision_before, target)

        return {
            "ok": not errors,
            "dryRun": False,
            "revision": doc["revision"],
            "actions": actions,
            "errors": errors,
        }


# --- list --------------------------------------------------------------------


def list_definitions(host=None, *, path=None, pm_path=None):
    doc = load_doc(path)
    mode_name, ready = _resolve_context(pm_path)
    live_index = index_tasks(host) if host is not None else {}
    rows = []
    for definition in doc["definitions"]:
        action = _plan_one(
            definition,
            mode_name=mode_name,
            ready=ready,
            live_index=live_index,
            host_present=host is not None,
        )
        fields = action["fields"]
        rows.append({
            "id": definition["id"],
            "kind": definition["kind"],
            "enabled": definition["enabled"],
            "pace": definition["pace"],
            "schedule": action["schedule"],
            "bound": bool(_binding(definition).get("scheduledTaskId")),
            "drift": None if host is None else ("prompt" in fields or "enabled" in fields),
            "schedule_differs": None if host is None else ("schedule" in fields),
            "state": definition.get("state", "ok"),
        })
    return {
        "automationsVersion": doc["automationsVersion"],
        "revision": doc["revision"],
        "host": "adapter" if host is not None else "none",
        "definitions": rows,
    }


# --- disable -----------------------------------------------------------------


def disable(definition_id, host=None, *, path=None, actor=None):
    """Write `enabled=false`, then pause the host task. Never deletes."""
    target = automations_path(path)
    actor_name = default_actor(actor)
    with _locked(target):
        doc = load_doc(target)
        known = [d["id"] for d in doc["definitions"]]
        if definition_id not in known:
            raise AutomationUsageError(f"unknown automation: {definition_id}")
        definition = next(d for d in doc["definitions"] if d["id"] == definition_id)
        snapshot = copy.deepcopy(definition)
        new_revision = int(snapshot.get("revision", 0)) + 1
        definition["enabled"] = False

        host_write = False
        error = None
        task_id = _binding(definition).get("scheduledTaskId")
        if host is not None and task_id:
            live = index_tasks(host).get(task_id)
            if live is None:
                if definition["kind"] == "webhook-prompt":
                    error = f"host reports no task {task_id}"
            elif bool(live.get("enabled")):
                try:
                    call_host(host.update, task_id, fields={"enabled": False})
                except AutomationHostError as exc:
                    error = str(exc)
                else:
                    host_write = True
        definition["state"] = "pending" if error is not None else "ok"

        if definition != snapshot:
            definition["revision"] = new_revision
            definition["updatedAt"] = _now()
            definition["updatedBy"] = actor_name
            doc["revision"] = int(doc.get("revision", 0)) + 1
            doc["updatedAt"] = _now()
            doc["updatedBy"] = actor_name
            save_doc(doc, target)

        if error is not None:
            raise AutomationHostError(error)
        return {
            "ok": True,
            "id": definition_id,
            "enabled": definition["enabled"],
            "state": definition["state"],
            "revision": doc["revision"],
            "hostWrite": host_write,
        }


# --- mode hook ---------------------------------------------------------------


def install_mode_hook():
    """Register the pm-pass re-apply on the mode write path (idempotent)."""
    if mode_after_set_hook in mode_mod.AFTER_SET_HOOKS:
        return
    mode_mod.AFTER_SET_HOOKS.append(mode_after_set_hook)


def mode_after_set_hook(state):
    """Re-apply pm-pass after `mode set`. The mode file is already written.

    Spec 5.8: any failed re-apply is exit 6, with the mode file keeping the new
    value and the definition `pending`. Success is never reported while the
    consumer still runs the old interval.
    """
    host = default_host()
    if host is None:
        return
    try:
        result = apply(host, ids=["pm-pass"], actor="mode-set")
    except AutomationError as exc:
        raise mode_mod.AfterSetError(str(exc)) from exc
    if result["errors"]:
        detail = "; ".join(f"{e['id']}: {e['detail']}" for e in result["errors"])
        raise mode_mod.AfterSetError(detail)


# --- CLI ---------------------------------------------------------------------


def _report(exc, as_json):
    if as_json:
        print(json.dumps({"error": exc.kind, "detail": str(exc)}, sort_keys=True))
    else:
        print(f"error: {exc}", file=sys.stderr)
    return exc.exit_code


def _print_json(data):
    print(json.dumps(data, indent=2, sort_keys=True, default=str))


def _schedule_text(schedule):
    if not schedule:
        return "-"
    if schedule.get("type") == "interval":
        return f"every {schedule.get('minutes')} min"
    if schedule.get("type") == "fixed_time":
        return f"daily at {schedule.get('timeOfDay')}"
    return str(schedule.get("type"))


def cmd_automations_list(args):
    try:
        data = list_definitions(default_host())
    except AutomationError as exc:
        return _report(exc, args.json)
    if args.json:
        _print_json(data)
        return 0
    print(f"automations {data['automationsVersion']} revision {data['revision']}")
    for row in data["definitions"]:
        pace = row["pace"] or "-"
        print(
            f"  {row['id']:<14} {row['kind']:<17} "
            f"{'on' if row['enabled'] else 'off':<4} pace {pace:<5} "
            f"{_schedule_text(row['schedule']):<16} "
            f"{'bound' if row['bound'] else 'unbound':<8} {row['state']}"
        )
    return 0


def cmd_automations_apply(args):
    try:
        result = apply(
            default_host(),
            ids=[args.id] if args.id else None,
            dry_run=args.dry_run,
            actor=args.actor,
        )
    except AutomationError as exc:
        return _report(exc, args.json)
    if args.json:
        _print_json(result)
    else:
        prefix = "plan" if result["dryRun"] else "apply"
        for action in result["actions"]:
            print(f"{prefix} {action['action']:<7} {action['id']:<14} {action['reason']}")
        for error in result["errors"]:
            print(f"failed {error['id']}: {error['detail']}", file=sys.stderr)
    return 0 if result["ok"] else 6


def cmd_automations_disable(args):
    try:
        result = disable(args.id, default_host(), actor=args.actor)
    except AutomationError as exc:
        return _report(exc, args.json)
    if args.json:
        _print_json(result)
    else:
        print(f"disabled {result['id']} (revision {result['revision']})")
    return 0


def add_subcommands(subparsers):
    p = subparsers.add_parser("list", help="what each automation should do and whether it drifts")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_automations_list)

    p = subparsers.add_parser("apply", help="reconcile definitions with the host (syncs)")
    p.add_argument("--id", default=None, metavar="ID", help="only this definition")
    p.add_argument("--dry-run", action="store_true", help="print the plan; write nothing")
    p.add_argument("--actor", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_automations_apply)

    p = subparsers.add_parser("disable", help="disable one automation and pause it on the host")
    p.add_argument("id", metavar="ID")
    p.add_argument("--actor", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_automations_disable)
    return
