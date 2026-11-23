"""Local-first project-management store and the ``pm`` CLI engine."""

from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

STORE_VERSION = "1.0.0"
KANBAN_COLUMNS = ("now", "next", "later", "blocked")
GOAL_STATUSES = ("active", "done", "cancelled")
MILESTONE_STATUSES = ("open", "closed")


class PMError(Exception):
    code = 1


class PMUsageError(PMError):
    code = 1


class PMNotFoundError(PMError):
    code = 2


class PMLockError(PMError):
    code = 3


class PMValidationError(PMError):
    code = 4


class PMIOError(PMError):
    code = 5


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _uuid():
    return uuid.uuid4().hex


def store_path(path=None):
    if path is not None:
        return Path(path).expanduser()
    env = os.environ.get("DIGIDEV_PM_STORE")
    if env:
        return Path(env).expanduser()
    return Path(os.path.expanduser("~/.digidev/pm-store.json"))


def lock_path(path=None):
    return store_path(path).parent / "pm-store.lock"


def default_actor():
    return os.environ.get("DIGIDEV_ACTOR") or os.environ.get("DIGIDEV_PM_ACTOR") or "agent"


_EMPTY = {
    "storeVersion": STORE_VERSION,
    "revision": 0,
    "snapshotAt": None,
    "pivot": None,
    "projects": [],
    "goals": [],
    "milestones": [],
    "tasks": [],
    "comments": {},
    "audit": [],
}


def _default_store():
    import copy

    return copy.deepcopy(_EMPTY)


def _validate_store(data):
    if not isinstance(data, dict):
        raise PMValidationError("store must be a JSON object")
    sv = data.get("storeVersion")
    if not isinstance(sv, str) or not sv:
        raise PMValidationError("missing storeVersion")
    rev = data.get("revision")
    if isinstance(rev, bool) or not isinstance(rev, int):
        raise PMValidationError("revision must be an integer")
    for key in ("projects", "goals", "milestones", "tasks", "audit"):
        if not isinstance(data.get(key), list):
            raise PMValidationError(f"{key} must be a list")
    if not isinstance(data.get("comments"), dict):
        raise PMValidationError("comments must be an object")
    if data.get("pivot") is not None and not isinstance(data.get("pivot"), dict):
        raise PMValidationError("pivot must be an object or null")


def load_store(path=None):
    p = store_path(path)
    if not p.exists():
        return _default_store()
    try:
        raw = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise PMIOError(str(exc)) from exc
    if not raw.strip():
        raise PMValidationError("empty store file")
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        raise PMValidationError(f"corrupt store: {exc}") from exc
    _validate_store(data)
    for key, default in (("projects", []), ("goals", []), ("milestones", []), ("tasks", []), ("comments", {}), ("audit", [])):
        data.setdefault(key, default)
    data.setdefault("storeVersion", STORE_VERSION)
    data.setdefault("revision", 0)
    data.setdefault("snapshotAt", None)
    data.setdefault("pivot", None)
    return data


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True, default=str)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        raise


def _acquire_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "w")
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError):
        handle.close()
        raise PMLockError("pm store is locked")
    return handle


def _release_lock(handle):
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


@contextmanager
def locked(path=None):
    handle = _acquire_lock(lock_path(path))
    try:
        yield
    finally:
        _release_lock(handle)


def save_store(data, path=None):
    p = store_path(path)
    _validate_store(data)
    try:
        _atomic_write(p, data)
    except OSError as exc:
        raise PMIOError(str(exc)) from exc


def _mutate(path, actor, fn, expect_revision=None):
    p = store_path(path)
    lp = lock_path(path)
    handle = _acquire_lock(lp)
    try:
        data = load_store(p)
        if expect_revision is not None:
            if isinstance(expect_revision, bool) or not isinstance(expect_revision, int):
                try:
                    expect_revision = int(expect_revision)
                except (TypeError, ValueError) as exc:
                    raise PMValidationError("expect_revision must be an integer") from exc
            if int(data.get("revision", 0)) != int(expect_revision):
                raise PMLockError(
                    f"revision mismatch: expected {expect_revision}, found {data.get('revision')}"
                )
        info = fn(data, actor)
        if not isinstance(info, dict):
            info = {"result": info}
        _validate_store(data)
        if info.get("noop"):
            result = {"ok": True, "revision": data.get("revision", 0), "entity": info.get("entity")}
            if info.get("extra"):
                result.update(info["extra"])
            return result, data
        data["revision"] = int(data.get("revision", 0)) + 1
        data["snapshotAt"] = _now()
        audit_entry = {
            "id": _uuid(),
            "entityType": info.get("entityType"),
            "entityId": info.get("entityId"),
            "action": info.get("action", "updated"),
            "actor": actor,
            "before": info.get("before"),
            "after": info.get("after"),
            "timestamp": _now(),
        }
        if info.get("correlationId") is not None:
            audit_entry["correlationId"] = info.get("correlationId")
        data.setdefault("audit", []).append(audit_entry)
        save_store(data, p)
        result = {"ok": True, "revision": data["revision"], "entity": info.get("entity")}
        if info.get("extra"):
            result.update(info["extra"])
        return result, data
    except PMError:
        raise
    except Exception as exc:
        if isinstance(exc, OSError):
            raise PMIOError(str(exc)) from exc
        raise
    finally:
        _release_lock(handle)


def _require_str(value, label):
    if not isinstance(value, str) or not value.strip():
        raise PMValidationError(f"{label} must be a non-empty string")
    return value.strip()


def _validate_task(task):
    if not isinstance(task, dict):
        raise PMValidationError("task must be an object")
    _require_str(task.get("id"), "task.id")
    _require_str(task.get("title"), "task.title")
    if not isinstance(task.get("body", ""), str):
        raise PMValidationError("task.body must be a string")
    if task.get("kanbanColumn") not in KANBAN_COLUMNS:
        raise PMValidationError(f"kanbanColumn must be one of {KANBAN_COLUMNS}")
    if isinstance(task.get("priority"), bool) or not isinstance(task.get("priority"), int):
        raise PMValidationError("task.priority must be an integer")
    for f in ("lane", "assignee", "status", "projectId"):
        if not isinstance(task.get(f, ""), str):
            raise PMValidationError(f"task.{f} must be a string")
    for f in ("goalId", "milestoneId", "dueDate", "forgejoIssueUrl", "forgejoPrUrl"):
        if task.get(f) is not None and not isinstance(task.get(f), str):
            raise PMValidationError(f"task.{f} must be string or null")
    if not isinstance(task.get("blockers", []), list):
        raise PMValidationError("task.blockers must be a list")
    if isinstance(task.get("version"), bool) or not isinstance(task.get("version"), int):
        raise PMValidationError("task.version must be an integer")


def _validate_project(p):
    if not isinstance(p, dict):
        raise PMValidationError("project must be an object")
    _require_str(p.get("id"), "project.id")
    _require_str(p.get("name"), "project.name")
    if not isinstance(p.get("description", ""), str):
        raise PMValidationError("project.description must be a string")


def _validate_goal(g):
    if not isinstance(g, dict):
        raise PMValidationError("goal must be an object")
    _require_str(g.get("id"), "goal.id")
    _require_str(g.get("projectId"), "goal.projectId")
    _require_str(g.get("lane"), "goal.lane")
    _require_str(g.get("title"), "goal.title")
    if g.get("status") not in GOAL_STATUSES:
        raise PMValidationError(f"goal.status must be one of {GOAL_STATUSES}")


def _validate_milestone(m):
    if not isinstance(m, dict):
        raise PMValidationError("milestone must be an object")
    _require_str(m.get("id"), "milestone.id")
    _require_str(m.get("projectId"), "milestone.projectId")
    _require_str(m.get("title"), "milestone.title")
    if m.get("dueDate") is not None and not isinstance(m.get("dueDate"), str):
        raise PMValidationError("milestone.dueDate must be string or null")
    if m.get("status") not in MILESTONE_STATUSES:
        raise PMValidationError(f"milestone.status must be one of {MILESTONE_STATUSES}")
    for f in ("openIssues", "closedIssues"):
        v = m.get(f, 0)
        if isinstance(v, bool) or not isinstance(v, int):
            raise PMValidationError(f"milestone.{f} must be an integer")
    if m.get("goalId") is not None and not isinstance(m.get("goalId"), str):
        raise PMValidationError("milestone.goalId must be string or null")
    if m.get("forgejoMilestoneUrl") is not None and not isinstance(m.get("forgejoMilestoneUrl"), str):
        raise PMValidationError("milestone.forgejoMilestoneUrl must be string or null")


def sort_tasks(tasks):
    return sorted(tasks, key=lambda t: (t.get("priority", 0), t.get("createdAt") or "", t.get("id") or ""))


def sort_projects(projects):
    return sorted(projects, key=lambda p: (p.get("createdAt") or "", p.get("id") or ""))


def sort_goals(goals):
    return sorted(goals, key=lambda g: (g.get("createdAt") or "", g.get("id") or ""))


def sort_milestones(ms):
    return sorted(ms, key=lambda m: (m.get("createdAt") or "", m.get("id") or ""))


def list_tasks(path=None, **filters):
    data = load_store(path)
    tasks = list(data.get("tasks", []))
    if filters.get("project") is not None:
        tasks = [t for t in tasks if t.get("projectId") == filters["project"]]
    if filters.get("status") is not None:
        tasks = [t for t in tasks if t.get("status") == filters["status"]]
    if filters.get("column") is not None:
        tasks = [t for t in tasks if t.get("kanbanColumn") == filters["column"]]
    if filters.get("assignee") is not None:
        tasks = [t for t in tasks if t.get("assignee") == filters["assignee"]]
    tasks = sort_tasks(tasks)
    return {
        "storeVersion": data.get("storeVersion"),
        "revision": data.get("revision"),
        "tasks": tasks,
        "items": tasks,
        "count": len(tasks),
    }


def list_all(path=None):
    data = load_store(path)
    return {
        "storeVersion": data.get("storeVersion"),
        "revision": data.get("revision"),
        "projects": sort_projects(data.get("projects", [])),
        "goals": sort_goals(data.get("goals", [])),
        "milestones": sort_milestones(data.get("milestones", [])),
        "tasks": sort_tasks(data.get("tasks", [])),
        "comments": data.get("comments", {}),
        "audit": sorted(data.get("audit", []), key=lambda a: (a.get("timestamp") or "", a.get("id") or "")),
    }


def show_entity(path=None, entity_id=None):
    data = load_store(path)
    for t in data.get("tasks", []):
        if t.get("id") == entity_id:
            return t
    for p in data.get("projects", []):
        if p.get("id") == entity_id:
            return p
    for g in data.get("goals", []):
        if g.get("id") == entity_id:
            return g
    for m in data.get("milestones", []):
        if m.get("id") == entity_id:
            return m
    if entity_id in (data.get("comments") or {}):
        return {"taskId": entity_id, "comments": data["comments"][entity_id]}
    raise PMNotFoundError(f"not found: {entity_id}")


def _actor(actor):
    return actor if actor else default_actor()


def add_task(path=None, *, title, project=None, body="", goal=None, milestone=None,
             priority=None, column=None, status=None, lane=None, assignee=None,
             actor=None, task_id=None, expect_revision=None, **kwargs):
    actor = _actor(actor)
    title = _require_str(title, "title")
    pid = project if project is not None else (kwargs.get("projectId") or kwargs.get("project_id") or "default")
    pid = _require_str(pid, "project")
    if priority is None:
        priority = 0
    if isinstance(priority, str):
        try:
            priority = int(priority)
        except ValueError:
            raise PMValidationError("priority must be an integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise PMValidationError("priority must be an integer")
    col = column if column is not None else "next"
    if col not in KANBAN_COLUMNS:
        raise PMValidationError(f"kanbanColumn must be one of {KANBAN_COLUMNS}")
    st = status if status is not None else "open"
    if not isinstance(st, str):
        raise PMValidationError("status must be a string")
    lane = "" if lane is None else lane
    assignee = "" if assignee is None else assignee
    if not isinstance(lane, str) or not isinstance(assignee, str) or not isinstance(body, str):
        raise PMValidationError("invalid string field")
    tid = task_id if task_id is not None else _uuid()
    task = {
        "id": tid,
        "title": title,
        "body": body,
        "kanbanColumn": col,
        "priority": priority,
        "lane": lane,
        "assignee": assignee,
        "status": st,
        "projectId": pid,
        "goalId": goal,
        "milestoneId": milestone,
        "dueDate": kwargs.get("dueDate") or kwargs.get("due_date"),
        "blockers": list(kwargs.get("blockers") or []),
        "forgejoIssueUrl": kwargs.get("forgejoIssueUrl") or kwargs.get("forgejo_issue_url"),
        "forgejoPrUrl": kwargs.get("forgejoPrUrl") or kwargs.get("forgejo_pr_url"),
        "version": 1,
    }
    _validate_task(task)

    def fn(data, act):
        data["tasks"].append(task)
        return {
            "entityType": "task",
            "entityId": task["id"],
            "action": "created",
            "before": None,
            "after": dict(task),
            "entity": dict(task),
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def move_task(path=None, *, task_id, column, actor=None, expect_revision=None):
    actor = _actor(actor)
    if column not in KANBAN_COLUMNS:
        raise PMValidationError(f"kanbanColumn must be one of {KANBAN_COLUMNS}")
    tid = _require_str(task_id, "task id")

    def fn(data, act):
        task = next((t for t in data["tasks"] if t.get("id") == tid), None)
        if task is None:
            raise PMNotFoundError(f"not found: {tid}")
        before = dict(task)
        task["kanbanColumn"] = column
        task["version"] = int(task.get("version", 1)) + 1
        after = dict(task)
        return {
            "entityType": "task",
            "entityId": tid,
            "action": "moved",
            "before": before,
            "after": after,
            "entity": dict(task),
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def rank_task(path=None, *, task_id, priority, project=None, actor=None, expect_revision=None):
    actor = _actor(actor)
    tid = _require_str(task_id, "task id")
    if isinstance(priority, str):
        try:
            priority = int(priority)
        except ValueError:
            raise PMValidationError("priority must be an integer")
    if isinstance(priority, bool) or not isinstance(priority, int):
        raise PMValidationError("priority must be an integer")

    def fn(data, act):
        task = next((t for t in data["tasks"] if t.get("id") == tid), None)
        if task is None:
            raise PMNotFoundError(f"not found: {tid}")
        before = dict(task)
        task["priority"] = priority
        task["version"] = int(task.get("version", 1)) + 1
        after = dict(task)
        return {
            "entityType": "task",
            "entityId": tid,
            "action": "ranked",
            "before": before,
            "after": after,
            "entity": dict(task),
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def set_status(path=None, *, task_id, status, actor=None, expect_revision=None):
    actor = _actor(actor)
    tid = _require_str(task_id, "task id")
    if not isinstance(status, str) or not status.strip():
        raise PMValidationError("status must be a non-empty string")
    status = status.strip()

    def fn(data, act):
        task = next((t for t in data["tasks"] if t.get("id") == tid), None)
        if task is None:
            raise PMNotFoundError(f"not found: {tid}")
        before = dict(task)
        task["status"] = status
        task["version"] = int(task.get("version", 1)) + 1
        after = dict(task)
        return {
            "entityType": "task",
            "entityId": tid,
            "action": "status-changed",
            "before": before,
            "after": after,
            "entity": dict(task),
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def link_pr(path=None, *, task_id, pr=None, issue=None, actor=None, expect_revision=None, **kwargs):
    actor = _actor(actor)
    tid = _require_str(task_id, "task id")
    pr_url = pr if pr is not None else kwargs.get("pr_url") or kwargs.get("url")
    issue_url = issue if issue is not None else kwargs.get("issue_url")

    def fn(data, act):
        task = next((t for t in data["tasks"] if t.get("id") == tid), None)
        if task is None:
            raise PMNotFoundError(f"not found: {tid}")
        before = dict(task)
        changed = False
        if pr_url is not None and task.get("forgejoPrUrl") != pr_url:
            task["forgejoPrUrl"] = pr_url
            changed = True
        if issue_url is not None and task.get("forgejoIssueUrl") != issue_url:
            task["forgejoIssueUrl"] = issue_url
            changed = True
        if not changed:
            return {
                "entityType": "task",
                "entityId": tid,
                "action": "linked",
                "before": before,
                "after": dict(task),
                "entity": dict(task),
                "noop": True,
            }
        task["version"] = int(task.get("version", 1)) + 1
        after = dict(task)
        return {
            "entityType": "task",
            "entityId": tid,
            "action": "linked",
            "before": before,
            "after": after,
            "entity": dict(task),
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def comment_task(path=None, *, task_id, text, author=None, actor=None, expect_revision=None):
    actor = _actor(actor)
    tid = _require_str(task_id, "task id")
    text = _require_str(text, "text")
    author = author if author is not None else actor

    def fn(data, act):
        task = next((t for t in data["tasks"] if t.get("id") == tid), None)
        if task is None:
            raise PMNotFoundError(f"not found: {tid}")
        before_task = dict(task)
        comments = data.setdefault("comments", {})
        lst = comments.setdefault(tid, [])
        c = {
            "id": _uuid(),
            "author": author,
            "at": _now(),
            "text": text,
        }
        lst.append(c)
        lst.sort(key=lambda x: (x.get("at") or "", x.get("id") or ""))
        task["version"] = int(task.get("version", 1)) + 1
        after_task = dict(task)
        return {
            "entityType": "task",
            "entityId": tid,
            "action": "commented",
            "before": before_task,
            "after": after_task,
            "entity": dict(task),
            "extra": {"comment": c},
        }

    result, data = _mutate(path, actor, fn, expect_revision=expect_revision)
    return result


def add_project(path=None, *, name, description="", project_id=None, actor=None):
    actor = _actor(actor)
    name = _require_str(name, "name")
    pid = project_id if project_id is not None else _uuid()
    proj = {
        "id": pid,
        "name": name,
        "description": description if isinstance(description, str) else "",
        "createdAt": _now(),
    }
    _validate_project(proj)

    def fn(data, act):
        data["projects"].append(proj)
        return {"entityType": "project", "entityId": pid, "action": "created",
                "before": None, "after": dict(proj), "entity": dict(proj)}

    result, data = _mutate(path, actor, fn)
    return result


def add_goal(path=None, *, project, title, lane="general", status="active", actor=None, goal_id=None):
    actor = _actor(actor)
    pid = _require_str(project, "project")
    title = _require_str(title, "title")
    lane = lane if isinstance(lane, str) else "general"
    if status not in GOAL_STATUSES:
        raise PMValidationError(f"status must be one of {GOAL_STATUSES}")
    gid = goal_id if goal_id is not None else _uuid()
    goal = {
        "id": gid,
        "projectId": pid,
        "lane": lane,
        "title": title,
        "status": status,
    }
    _validate_goal(goal)

    def fn(data, act):
        data["goals"].append(goal)
        return {"entityType": "goal", "entityId": gid, "action": "created",
                "before": None, "after": dict(goal), "entity": dict(goal)}

    result, data = _mutate(path, actor, fn)
    return result


def add_milestone(path=None, *, project, title, due_date=None, status="open", goal=None,
                  open_issues=0, closed_issues=0, forgejo_url=None, actor=None, milestone_id=None):
    actor = _actor(actor)
    pid = _require_str(project, "project")
    title = _require_str(title, "title")
    if status not in MILESTONE_STATUSES:
        raise PMValidationError(f"status must be one of {MILESTONE_STATUSES}")
    mid = milestone_id if milestone_id is not None else _uuid()
    ms = {
        "id": mid,
        "projectId": pid,
        "goalId": goal,
        "title": title,
        "dueDate": due_date,
        "status": status,
        "openIssues": int(open_issues or 0),
        "closedIssues": int(closed_issues or 0),
        "forgejoMilestoneUrl": forgejo_url,
    }
    _validate_milestone(ms)

    def fn(data, act):
        data["milestones"].append(ms)
        return {"entityType": "milestone", "entityId": mid, "action": "created",
                "before": None, "after": dict(ms), "entity": dict(ms)}

    result, data = _mutate(path, actor, fn)
    return result


def export_store(path=None, out=None):
    data = load_store(path)
    if out:
        outp = Path(out).expanduser()
        outp.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(outp, data)
        return {"ok": True, "path": str(outp), "revision": data.get("revision")}
    return {"ok": True, "store": data, "revision": data.get("revision")}


def import_store(path=None, *, source, merge=True, apply=False, actor=None):
    actor = _actor(actor)
    src_path = Path(source).expanduser()
    try:
        raw = src_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PMIOError(f"cannot read import file: {exc}") from exc
    try:
        incoming = json.loads(raw)
    except (json.JSONDecodeError, ValueError) as exc:
        raise PMValidationError(f"invalid import file: {exc}") from exc
    try:
        _validate_store(incoming)
    except PMValidationError:
        raise

    current = load_store(path)
    current_ids = {t.get("id") for t in current.get("tasks", [])}
    incoming_tasks = incoming.get("tasks", [])
    new_tasks = [t for t in incoming_tasks if t.get("id") not in current_ids]
    conflicts = [t.get("id") for t in incoming_tasks if t.get("id") in current_ids]

    if not apply:
        return {
            "ok": True,
            "dryRun": True,
            "apply": False,
            "wouldImport": len(new_tasks),
            "conflicts": conflicts,
            "revision": current.get("revision"),
        }

    if merge:
        def merge_list(key):
            existing = {e.get("id"): e for e in current.get(key, [])}
            for e in incoming.get(key, []):
                existing[e.get("id")] = e
            current[key] = list(existing.values())
        for key in ("projects", "goals", "milestones", "tasks"):
            merge_list(key)
        for k, v in (incoming.get("comments") or {}).items():
            current.setdefault("comments", {})[k] = v
        existing_audit_ids = {a.get("id") for a in current.get("audit", [])}
        for a in incoming.get("audit", []):
            if a.get("id") not in existing_audit_ids:
                current["audit"].append(a)
    else:
        current["projects"] = incoming.get("projects", [])
        current["goals"] = incoming.get("goals", [])
        current["milestones"] = incoming.get("milestones", [])
        current["tasks"] = incoming.get("tasks", [])
        current["comments"] = incoming.get("comments", {})
        current["audit"] = incoming.get("audit", [])

    current["storeVersion"] = STORE_VERSION
    handle = _acquire_lock(lock_path(path))
    try:
        data = load_store(path)
        data["projects"] = current["projects"]
        data["goals"] = current["goals"]
        data["milestones"] = current["milestones"]
        data["tasks"] = current["tasks"]
        data["comments"] = current["comments"]
        data["audit"] = current["audit"]
        data["storeVersion"] = STORE_VERSION
        data["revision"] = int(data.get("revision", 0)) + 1
        data["snapshotAt"] = _now()
        audit_entry = {
            "id": _uuid(),
            "entityType": "store",
            "entityId": "store",
            "action": "imported",
            "actor": actor,
            "before": None,
            "after": {"revision": data["revision"]},
            "timestamp": _now(),
        }
        data["audit"].append(audit_entry)
        save_store(data, path)
        return {"ok": True, "dryRun": False, "apply": True, "revision": data["revision"],
                "imported": len(incoming_tasks)}
    finally:
        _release_lock(handle)

# ---------- CLI helpers ----------

def _print(obj):
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def _store_arg(args):
    for attr in ("store", "path"):
        v = getattr(args, attr, None)
        if v is not None:
            return v
    return None


def cmd_pm_list(args):
    try:
        sp = _store_arg(args)
        filters = {}
        if getattr(args, "project", None) is not None:
            filters["project"] = args.project
        if getattr(args, "status", None) is not None:
            filters["status"] = args.status
        if getattr(args, "column", None) is not None:
            filters["column"] = args.column
        if getattr(args, "assignee", None) is not None:
            filters["assignee"] = args.assignee
        data = list_tasks(sp, **filters)
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(data)
    else:
        print(f"storeVersion {data['storeVersion']} revision {data['revision']}")
        for t in data["tasks"]:
            print(f"{t['id']}  {t.get('kanbanColumn')}  p{t.get('priority')}  {t.get('title')}")
    return 0


def cmd_pm_show(args):
    try:
        sp = _store_arg(args)
        ent = show_entity(sp, args.id)
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(ent)
    else:
        print(json.dumps(ent, indent=2, sort_keys=True, default=str))
    return 0


def cmd_pm_add(args):
    try:
        sp = _store_arg(args)
        priority = getattr(args, "priority", None)
        if priority is None:
            priority = getattr(args, "rank", None)
        result = add_task(
            sp,
            title=args.title,
            project=getattr(args, "project", None),
            body=getattr(args, "body", "") or "",
            goal=getattr(args, "goal", None),
            milestone=getattr(args, "milestone", None),
            priority=priority,
            column=getattr(args, "column", None),
            status=getattr(args, "status", None),
            lane=getattr(args, "lane", None),
            assignee=getattr(args, "assignee", None),
            actor=getattr(args, "actor", None),
            task_id=getattr(args, "id", None),
            expect_revision=getattr(args, "expect_revision", None),
        )
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"created {result['entity']['id']} (revision {result['revision']})")
    return 0


def cmd_pm_move(args):
    try:
        sp = _store_arg(args)
        column = getattr(args, "column", None)
        if column is None:
            column = getattr(args, "column_positional", None)
        result = move_task(sp, task_id=args.id, column=column, actor=getattr(args, "actor", None),
                          expect_revision=getattr(args, "expect_revision", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"moved {result['entity']['id']} -> {result['entity'].get('kanbanColumn')} (revision {result['revision']})")
    return 0


def cmd_pm_rank(args):
    try:
        sp = _store_arg(args)
        priority = getattr(args, "priority", None)
        if priority is None:
            priority = getattr(args, "rank", None)
        if priority is None:
            priority = getattr(args, "priority_positional", None)
        result = rank_task(sp, task_id=args.id, priority=priority, project=getattr(args, "project", None),
                          actor=getattr(args, "actor", None),
                          expect_revision=getattr(args, "expect_revision", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"ranked {result['entity']['id']} priority {result['entity'].get('priority')} (revision {result['revision']})")
    return 0


def cmd_pm_set_status(args):
    try:
        sp = _store_arg(args)
        result = set_status(sp, task_id=args.id, status=args.status, actor=getattr(args, "actor", None),
                           expect_revision=getattr(args, "expect_revision", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"status {result['entity']['id']} -> {result['entity'].get('status')} (revision {result['revision']})")
    return 0


def cmd_pm_link_pr(args):
    try:
        sp = _store_arg(args)
        pr = getattr(args, "pr", None)
        if pr is None:
            pr = getattr(args, "url_positional", None)
        issue = getattr(args, "issue", None)
        result = link_pr(sp, task_id=args.id, pr=pr, issue=issue, actor=getattr(args, "actor", None),
                        expect_revision=getattr(args, "expect_revision", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"linked {result['entity']['id']} (revision {result['revision']})")
    return 0


def cmd_pm_comment(args):
    try:
        sp = _store_arg(args)
        text = getattr(args, "text", None)
        if text is None:
            text = getattr(args, "text_positional", None)
        result = comment_task(sp, task_id=args.id, text=text, author=getattr(args, "author", None),
                             actor=getattr(args, "actor", None),
                             expect_revision=getattr(args, "expect_revision", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        print(f"commented {result['entity']['id']} (revision {result['revision']})")
    return 0


def cmd_pm_export(args):
    try:
        sp = _store_arg(args)
        out = getattr(args, "out", None)
        result = export_store(sp, out=out)
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False) or not out:
        _print(result)
    else:
        print(f"exported to {result.get('path')}")
    return 0


def cmd_pm_import(args):
    try:
        sp = _store_arg(args)
        source = getattr(args, "input", None)
        if source is None:
            source = getattr(args, "positional_input", None)
        merge = not getattr(args, "replace", False)
        apply_flag = getattr(args, "apply", False)
        result = import_store(sp, source=source, merge=merge, apply=apply_flag, actor=getattr(args, "actor", None))
    except PMError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    except (ValueError, TypeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 4
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 5
    if getattr(args, "json", False):
        _print(result)
    else:
        if result.get("dryRun"):
            print(f"dry-run: would import {result.get('wouldImport')} conflicts {result.get('conflicts')}")
        else:
            print(f"imported (revision {result.get('revision')})")
    return 0

def cmd_pm(args):
    sub = getattr(args, "pm_command", None)
    if sub is None:
        print("error: missing subcommand", file=sys.stderr)
        return 1
    return 0


def add_subcommands(subparsers):
    p = subparsers.add_parser("list", help="list tasks in the store")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--project", default=None)
    p.add_argument("--project-id", dest="project", default=None)
    p.add_argument("--status", default=None)
    p.add_argument("--column", default=None, dest="column")
    p.add_argument("--kanban-column", dest="column", default=None)
    p.add_argument("--assignee", default=None)
    p.add_argument("--json", action="store_true")
    p.add_argument("--actor", default=None)
    p.set_defaults(func=cmd_pm_list)

    p = subparsers.add_parser("show", help="show one entity")
    p.add_argument("id")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_show)

    p = subparsers.add_parser("add", help="add a task")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--title", required=True)
    p.add_argument("--project", default=None, dest="project")
    p.add_argument("--project-id", dest="project", default=None)
    p.add_argument("--body", default="")
    p.add_argument("--goal", default=None)
    p.add_argument("--goal-id", dest="goal", default=None)
    p.add_argument("--milestone", default=None)
    p.add_argument("--milestone-id", dest="milestone", default=None)
    p.add_argument("--priority", type=int, default=None)
    p.add_argument("--rank", type=int, default=None)
    p.add_argument("--column", default=None, dest="column")
    p.add_argument("--kanban-column", dest="column", default=None)
    p.add_argument("--status", default=None)
    p.add_argument("--lane", default=None)
    p.add_argument("--assignee", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--id", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_add)

    p = subparsers.add_parser("move", help="move a task to a column")
    p.add_argument("id")
    p.add_argument("column_positional", nargs="?", default=None)
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--column", default=None, dest="column")
    p.add_argument("--kanban-column", dest="column", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_move)

    p = subparsers.add_parser("rank", help="rank a task")
    p.add_argument("id")
    p.add_argument("priority_positional", nargs="?", type=int, default=None)
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--priority", type=int, default=None)
    p.add_argument("--rank", type=int, default=None)
    p.add_argument("--project", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_rank)

    p = subparsers.add_parser("set-status", help="set task status")
    p.add_argument("id")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--status", required=True)
    p.add_argument("--actor", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_set_status)

    p = subparsers.add_parser("link-pr", help="link a PR/issue to a task")
    p.add_argument("id")
    p.add_argument("url_positional", nargs="?", default=None)
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--pr", default=None)
    p.add_argument("--pr-url", dest="pr", default=None)
    p.add_argument("--url", dest="pr", default=None)
    p.add_argument("--issue", default=None)
    p.add_argument("--issue-url", dest="issue", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_link_pr)

    p = subparsers.add_parser("comment", help="comment on a task")
    p.add_argument("id")
    p.add_argument("text_positional", nargs="?", default=None)
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--text", default=None)
    p.add_argument("--comment", dest="text", default=None)
    p.add_argument("--author", default=None)
    p.add_argument("--actor", default=None)
    p.add_argument("--expect-revision", type=int, default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_comment)

    p = subparsers.add_parser("export", help="export the store")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--out", default=None)
    p.add_argument("--output", dest="out", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_export)

    p = subparsers.add_parser("import", help="import a store")
    p.add_argument("--store", default=None)
    p.add_argument("--path", default=None)
    p.add_argument("--in", dest="input", default=None)
    p.add_argument("--input", dest="input", default=None)
    p.add_argument("--file", dest="input", default=None)
    p.add_argument("positional_input", nargs="?", default=None)
    p.add_argument("--replace", action="store_true")
    p.add_argument("--apply", action="store_true")
    p.add_argument("--actor", default=None)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_pm_import)

    # wrappers handle positional aliases
    # (move/rank/link-pr/comment/import resolve positionals inside cmd functions)
    return


