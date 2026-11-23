"""Apply a plan the developer saw, and undo it. Built on the git store in `store.py`.

A plan is `{"actions": [...]}`. Four action types:

    write    {"path", "content", "why"}            replace or create one file
    move     {"from", "to", "why"}                 move a file or directory
    archive  {"from", "why"}                       move it to ~/.digidev/archive/<run>/
    answer   {"name", "value", "why", "repo"?}     record an answer in answers.json

Consent is the conversation. `apply --dry-run` prints one line per action and
stamps the plan with what it saw: each write target's sha256, and a digest of
the whole list. `apply` refuses a plan that was never dry-run, that changed
since, or whose targets changed since. The printed lines are the consent record.

The rules, in order: nothing is deleted (archive moves bytes somewhere you can
reach); undo never overwrites newer work; nothing that looks like a credential
is written, because writing it would also copy it into the store.
"""

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import probes
import store

TYPES = ("write", "move", "archive", "answer")
MAX_BYTES = 256 * 1024
MODES = ("orchestrator", "threads")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
# A path lands in a commit trailer, one per line, so a line break would forge one.
UNSAFE = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]| -> ")
# Global config and the places that run code at login. The playbook never edits
# them; the store refuses, so a plan cannot either.
DENIED = (
    ".ssh", ".gnupg", ".aws", ".netrc", ".gitconfig", ".config/git", "Library/LaunchAgents",
    ".zshrc", ".zshenv", ".zprofile", ".bashrc", ".bash_profile", ".profile", ".config/autostart",
    # Machine harness roots — plans print changes to these; they never land via apply.
    ".claude", ".cursor", ".codex", ".config/opencode", ".gemini", ".grok",
    ".agents", ".agent", "_agents", "_agent",
)


class ActionError(ValueError):
    """The plan is not safe, not well formed, or not the one that was shown."""


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _disk(path):
    """sha256 of the bytes at `path`, "absent", or None for a directory or unreadable file."""
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            return None
        return _sha(Path(path).read_bytes())
    except FileNotFoundError:
        return "absent"
    except OSError:
        return None


def _inside(child, parent):
    child, parent = os.path.abspath(child), os.path.abspath(parent)
    return child == parent or child.startswith(parent.rstrip(os.sep) + os.sep)


def show(path):
    """`~/x` for a path under $HOME, so a diffstat line fits on a screen."""
    try:
        return "~/" + store.rel(path).as_posix()
    except ValueError:
        return str(path)


# --- validation ---------------------------------------------------------------


def _denied(raw):
    """True when `raw` sits on a denied prefix. Compared case-insensitively (Darwin APFS)."""
    try:
        rel = Path(os.path.abspath(raw)).relative_to(store.user_home()).as_posix()
    except ValueError:
        return False
    folded = rel.casefold()
    for denied in DENIED:
        prefix = denied.casefold()
        if folded == prefix or folded.startswith(prefix + "/") or prefix.startswith(folded + "/"):
            return True
    return False


def _path(value, where, label, errors):
    """An absolute, normalised path under $HOME and outside the store, or None."""
    raw = str(value or "")
    if not raw:
        errors.append(f"{where}: no {label}")
    elif UNSAFE.search(raw) or not os.path.isabs(raw) or os.path.normpath(raw) != raw:
        errors.append(f"{where}: {label} must be absolute, normalised, with no control characters: {raw!r}")
    elif not _inside(raw, store.user_home()) or raw.rstrip(os.sep) == str(store.user_home()):
        errors.append(f"{where}: {label} is not inside $HOME: {raw}")
    elif _inside(raw, store.home()) or _inside(store.home(), raw):
        errors.append(f"{where}: {label} touches digidev's own state: {raw}")
    elif _denied(raw):
        errors.append(f"{where}: {label} is global config or a login file; print the change instead: {raw}")
    else:
        return os.path.normpath(raw)
    return None


def _through_symlink(path):
    """True when a directory between $HOME and `path` is a symlink."""
    current = Path(path).parent
    top = store.user_home()
    while _inside(current, top) and current != top:
        if current.is_symlink():
            return True
        current = current.parent
    return False


def _check_write(action, where, errors):
    target = _path(action.get("path"), where, "path", errors)
    content = action.get("content")
    if not isinstance(content, str):
        errors.append(f"{where}: content must be a string")
        return target
    if target is None:
        return None
    if len(content.encode("utf-8")) > MAX_BYTES:
        errors.append(f"{where}: content is over {MAX_BYTES // 1024} KB")
    if os.path.islink(target) or _through_symlink(target):
        errors.append(f"{where}: refusing to write through a symlink: {target}")
        return target
    if os.path.isdir(target):
        errors.append(f"{where}: path is a directory: {target}")
        return target
    flagged = probes.credential(target, content)
    if os.path.isfile(target):
        if os.path.getsize(target) > MAX_BYTES:
            errors.append(f"{where}: {target} is over {MAX_BYTES // 1024} KB; it will not be mirrored")
        else:
            flagged = flagged or probes.credential(target, Path(target).read_bytes())
    if flagged:
        errors.append(f"{where}: {flagged}; a credential would be copied into ~/.digidev")
    return target


def _check_answer(action, where, errors):
    name, value = action.get("name"), action.get("value")
    if not isinstance(name, str) or not NAME.match(name):
        errors.append(f"{where}: answer name must be lower_snake_case")
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{where}: answer value must be a non-empty string")
    elif name == "working_mode" and value not in MODES:
        errors.append(f"{where}: working_mode is one of {', '.join(MODES)}, not {value!r}")
    if name == "profile_setup" and isinstance(value, str):
        import profiles
        try:
            profiles.render(json.loads(value))
        except ValueError as exc:
            errors.append(f"{where}: invalid profile_setup: {exc}")
        flagged = probes.credential("profile_setup.json", value)
        if flagged:
            errors.append(f"{where}: {flagged}; profile_setup must contain no credentials")
    if name == "accepted_findings" and isinstance(value, str):
        try:
            listed = json.loads(value)
        except ValueError as exc:
            errors.append(f"{where}: accepted_findings must be a JSON list of finding keys: {exc}")
            listed = None
        if listed is not None and (
                not isinstance(listed, list) or not listed
                or not all(isinstance(item, str) and item.strip() for item in listed)):
            errors.append(f"{where}: accepted_findings must be a non-empty JSON list of finding keys")
    if name == "run_state" and isinstance(value, str):
        import runboard
        try:
            runboard.validate(json.loads(value))
        except ValueError as exc:
            errors.append(f"{where}: invalid run_state: {exc}")
        flagged = probes.credential("run_state.json", value)
        if flagged:
            errors.append(f"{where}: {flagged}; run_state must contain no credentials")
    if action.get("repo") is not None:
        _path(action["repo"], where, "repo", errors)


def validate(actions):
    """Refuse anything unsafe before the disk is touched. Raises ActionError."""
    if not isinstance(actions, list) or not actions:
        raise ActionError("no actions")
    errors, sources, destinations, targets = [], [], [], []
    for index, action in enumerate(actions, 1):
        where = f"action {index}"
        if not isinstance(action, dict):
            errors.append(f"{where}: not an object")
            continue
        kind = action.get("type")
        if kind not in TYPES:
            errors.append(f"{where}: unknown type {kind!r}")
            continue
        if not str(action.get("why") or "").strip():
            errors.append(f"{where}: no reason given")
        if kind == "answer":
            _check_answer(action, where, errors)
            continue
        if kind == "write":
            target = _check_write(action, where, errors)
            if target:
                targets.append((index, target))
            continue
        source = _path(action.get("from"), where, "source", errors)
        if source and not os.path.lexists(source):
            errors.append(f"{where}: source does not exist: {source}")
        elif source and _through_symlink(source):
            errors.append(f"{where}: source is under a symlinked directory: {source}")
        if kind == "archive":
            if action.get("to"):
                errors.append(f"{where}: an archive has no destination; it goes to ~/.digidev/archive")
            if source:
                sources.append((index, source))
            continue
        destination = _path(action.get("to"), where, "destination", errors)
        if not source or not destination:
            continue
        if os.path.lexists(destination):
            errors.append(f"{where}: destination already exists: {destination}")
        if _inside(destination, source):
            errors.append(f"{where}: destination is the source or inside it")
        if _through_symlink(destination):
            errors.append(f"{where}: destination is under a symlinked directory: {destination}")
        sources.append((index, source))
        destinations.append((index, destination))

    def overlaps(left, right, same, nested):
        for i, a in left:
            for j, b in right:
                if i == j or (left is right and j <= i):
                    continue
                if a == b:
                    errors.append(f"action {i}: {same} action {j}")
                elif _inside(a, b) or _inside(b, a):
                    errors.append(f"action {i}: {nested} action {j}")

    overlaps(sources, sources, "same source as", "source overlaps the source of")
    overlaps(destinations, destinations, "same destination as", "destination overlaps the destination of")
    overlaps(destinations, sources, "destination is the source of", "destination overlaps the source of")
    overlaps(targets, targets, "same write path as", "write path overlaps the write path of")
    overlaps(targets, sources, "write path is the source of", "write path overlaps the source of")
    overlaps(targets, destinations, "write path is the destination of", "write path overlaps the destination of")
    if errors:
        raise ActionError("; ".join(dict.fromkeys(errors)))
    return True


# --- the plan and its dry run -------------------------------------------------


def load(path):
    """The plan file as `{"actions": [...]}`, or a readable refusal."""
    try:
        payload = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except OSError as exc:
        raise ActionError(f"cannot read plan {path}: {exc.strerror or exc}") from None
    except ValueError as exc:
        raise ActionError(f"{path} is not valid JSON: {exc}") from None
    if isinstance(payload, list):
        payload = {"actions": payload}
    if not isinstance(payload, dict) or not isinstance(payload.get("actions"), list):
        raise ActionError(f"{path}: a plan is a list of actions, or an object with an `actions` list")
    return payload


def digest(actions):
    return _sha(json.dumps(actions, sort_keys=True, separators=(",", ":")).encode())[:16]


def _cost(source):
    try:
        import survey

        count = len(survey.path_dependents(source))
    except Exception:
        return ""
    return f"  ({count} path-keyed reference(s) will break)" if count else ""


def diffstat(actions):
    """One line per action: the text the developer consents to."""
    lines = []
    for action in actions:
        kind = action["type"]
        if kind == "write":
            path = action["path"]
            try:
                old = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                old = []
            new = action["content"].splitlines()
            plus = minus = 0
            for line in difflib.unified_diff(old, new, lineterm="", n=0):
                if line.startswith("+") and not line.startswith("+++"):
                    plus += 1
                elif line.startswith("-") and not line.startswith("---"):
                    minus += 1
            lines.append(f"write {show(path)}  +{plus} -{minus}")
        elif kind == "move":
            lines.append(f"move {show(action['from'])} -> {show(action['to'])}{_cost(action['from'])}")
        elif kind == "archive":
            lines.append(f"move {show(action['from'])} -> ~/.digidev/archive/{_cost(action['from'])}")
        else:
            scope = f"  ({show(action['repo'])})" if action.get("repo") else ""
            lines.append(f"answer {action['name']} = {action['value']}{scope}")
    return lines


def dry_run(plan_path):
    """Validate, stamp the plan with what is on disk now, and return the diffstat."""
    plan = load(plan_path)
    actions = plan["actions"]
    validate(actions)
    for action in actions:
        if action["type"] == "write":
            action["expect"] = _disk(action["path"])
    plan["dry_run"] = digest(actions)
    _atomic(Path(plan_path).expanduser(), (json.dumps(plan, indent=2) + "\n").encode("utf-8"))
    return diffstat(actions)


def _shown(plan):
    """Refuse a plan that is not the one the developer was shown."""
    actions = plan["actions"]
    if not plan.get("dry_run"):
        raise ActionError("this plan was never dry-run; run `digidev apply PLAN --dry-run` and show the result")
    if plan["dry_run"] != digest(actions):
        raise ActionError("the plan changed since its dry run; dry-run it again and show the new result")
    for index, action in enumerate(actions, 1):
        if action["type"] == "write" and _disk(action["path"]) != action.get("expect"):
            raise ActionError(f"action {index}: {action['path']} changed since the dry run; dry-run again")


# --- apply --------------------------------------------------------------------


def _atomic(path, data, mode=None):
    """Bytes land all at once or not at all: temp file, fsync, one rename."""
    path = Path(path)
    temp = path.with_name(f".{path.name}.digidev-{os.getpid()}.tmp")
    try:
        with open(temp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _mkdirs(directory, created):
    """Make missing parents, recording each one made (shallowest first)."""
    missing = []
    current = Path(directory)
    while not current.exists():
        missing.append(current)
        current = current.parent
    for path in reversed(missing):
        path.mkdir()
        created.append(str(path))


def _set_mirror(path, data):
    target = store.mirror(path)
    if data is None:
        if target.is_file():
            target.unlink()
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def _archived(run, source):
    return store.archive_dir(run) / store.rel(source)


def _main_checkout(repo):
    """A linked worktree shares its parent's .git. Return the parent, or None."""
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    common = Path(out.stdout.strip())
    if not common.is_absolute():
        common = (Path(repo) / common).resolve()
    if common == (Path(repo) / ".git").resolve():
        return None
    return common.parent


def apply(plan_path):
    """Perform a dry-run plan. Returns the run id. Two commits: `pre`, then `run`."""
    plan = load(plan_path)
    actions = plan["actions"]
    with store.locked():
        crashed = next((row["run"] for row in store.runs() if row["state"] == "crashed"), None)
        if crashed:
            raise ActionError(f"run {crashed} crashed before it finished; `digidev undo {crashed}` first")
        validate(actions)
        for repo in sorted({a["repo"] for a in actions if a.get("repo")}):
            parent = _main_checkout(repo)
            if parent:
                raise ActionError(
                    f"{repo} is a linked worktree of {parent}; "
                    "apply to the main checkout, which owns the hub"
                )
        _shown(plan)
        run = store.new_run_id()

        plan_lines, modes = [], []
        for action in actions:
            if action["type"] == "write":
                path = action["path"]
                before = Path(path).read_bytes() if os.path.isfile(path) else None
                _set_mirror(path, before)
                if before is not None:
                    modes.append(("Mode", f"{path} {os.stat(path).st_mode & 0o777:04o}"))
                plan_lines.append(("Write", f"{path} {_sha(action['content'].encode('utf-8'))}"))
            elif action["type"] in ("move", "archive"):
                to = action.get("to") or str(_archived(run, action["from"]))
                plan_lines.append(("Move", f"{action['from']} -> {to}"))
        store.commit(store.message(f"pre {run}", plan_lines + modes))

        done, created, stopped = [], [], ""
        try:
            for action in actions:
                _perform(action, run, done, created)
        except (OSError, ActionError) as exc:
            stopped = str(exc)
        trailers = modes + done + [("Created-dir", path) for path in created]
        if stopped:
            trailers.append(("Stopped", stopped.replace("\n", " ")))
        store.commit(store.message(f"run {run}", trailers))
        if stopped:
            raise ActionError(f"stopped part way: {stopped}. What was done is recorded; `digidev undo {run}`")
    return run


def _perform(action, run, done, created):
    kind = action["type"]
    if kind == "answer":
        data = store.answers()
        scope = data.setdefault("repos", {}).setdefault(action["repo"], {}) if action.get("repo") \
            else data.setdefault("machine", {})
        scope[action["name"]] = action["value"]
        store.set_answers(data)
        done.append(("Answer", f"{action['name']} {action.get('repo') or 'machine'}"))
        return
    if kind == "write":
        path = action["path"]
        if _disk(path) != action.get("expect"):
            raise ActionError(f"{path} changed while the run was in progress")
        data = action["content"].encode("utf-8")
        mode = os.stat(path).st_mode & 0o777 if os.path.isfile(path) else None
        _mkdirs(Path(path).parent, created)
        _atomic(path, data, mode)
        _set_mirror(path, data)
        return
    source = action["from"]
    destination = action.get("to") or str(_archived(run, source))
    if os.path.lexists(destination):
        raise ActionError(f"{destination} appeared while the run was in progress")
    parent_created = [] if kind == "archive" else created
    _mkdirs(Path(destination).parent, parent_created)
    shutil.move(source, destination)
    stat = os.lstat(destination)
    done.append(("Move", f"{source} -> {destination}"))
    done.append(("Inode", f"{destination} {stat.st_dev}:{stat.st_ino}"))


# --- undo ---------------------------------------------------------------------


def _moves(body):
    out = []
    inodes = dict(line.rsplit(" ", 1) for line in store.trailers(body, "Inode"))
    for line in store.trailers(body, "Move"):
        source, destination = line.split(" -> ", 1)
        out.append((source, destination, inodes.get(destination)))
    return out


def _writes(row):
    """(path, sha256 of what the run wrote) for every file the run wrote."""
    if row["run_commit"]:
        paths = store.changed(row["pre"], row["run_commit"])
        return [(path, _sha(store.blob(row["run_commit"], path) or b"")) for path in paths]
    return [tuple(line.rsplit(" ", 1)) for line in store.trailers(row["pre_body"], "Write")]


def touched(row):
    return [path for path, _ in _writes(row)] + [m[0] for m in _moves(row.get("run_body") or row["pre_body"])]


def _undo_move(source, destination, inode, result, crashed=False):
    if os.path.lexists(source) and not os.path.lexists(destination):
        return
    if not inode and not crashed:
        result["blocked"].append(f"{source} (the run recorded no inode for {destination})")
        return
    if not os.path.lexists(destination) or os.path.lexists(source):
        result["blocked"].append(f"{source} (expected the move at {destination})")
        return
    if inode:
        stat = os.lstat(destination)
        if f"{stat.st_dev}:{stat.st_ino}" != inode:
            result["blocked"].append(f"{source} (something else is at {destination})")
            return
    os.makedirs(os.path.dirname(source), exist_ok=True)
    shutil.move(destination, source)
    result["restored"].append(source)


def _undo_write(row, path, after, modes, result):
    before = store.blob(row["pre"], path)
    now = _disk(path)
    if now == after:
        if before is None:
            target = store.archive_dir(row["run"]) / "undo" / store.rel(path)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(path, target)
            result["archived"].append(path)
        else:
            mode = int(modes[path], 8) if path in modes else None
            _atomic(path, before, mode)
            result["restored"].append(path)
        _set_mirror(path, before)
    elif now != ("absent" if before is None else _sha(before)):
        result["blocked"].append(f"{path} (edited since run {row['run']})")


def undo(run=None, path=None):
    """Reverse one run, or one path of it. Never overwrites: a mismatch is reported as blocked."""
    path = os.path.abspath(os.path.expanduser(path)) if path else None
    with store.locked():
        rows = [row for row in store.runs() if row["state"] != "undone"]
        if run:
            row = store.find(run)
            if row is None:
                raise ActionError(f"no run named {run!r} in {store.home()}")
        elif path:
            row = next((r for r in rows if path in touched(r)), None)
            if row is None:
                raise ActionError(f"no run that is not undone touched {path}")
        else:
            row = rows[0] if rows else None
        result = {"run": row["run"] if row else None, "restored": [], "archived": [], "blocked": []}
        if row is None or row["state"] == "undone":
            return result
        if path and path not in touched(row):
            raise ActionError(f"run {row['run']} did not touch {path}")

        body = row.get("run_body") or row["pre_body"]
        modes = dict(line.rsplit(" ", 1) for line in store.trailers(row["pre_body"], "Mode"))
        for source, destination, inode in reversed(_moves(body)):
            if path in (None, source):
                _undo_move(source, destination, inode, result, crashed=not row["run_commit"])
        for target, after in _writes(row):
            if path in (None, target):
                _undo_write(row, target, after, modes, result)
        if path is None:
            for directory in reversed(store.trailers(row.get("run_body") or "", "Created-dir")):
                try:
                    os.rmdir(directory)
                except OSError:
                    pass
            if row["run_commit"]:
                before, after = store.answers(row["pre"]), store.answers(row["run_commit"])
                if before != after:
                    if store.answers() == after:
                        store.set_answers(before)
                        result["restored"].append("answers.json")
                    else:
                        result["blocked"].append("answers.json (changed by a later run)")

        trailers = [("Restored", p) for p in result["restored"]]
        trailers += [("Archived", p) for p in result["archived"]]
        trailers += [("Blocked", p) for p in result["blocked"]]
        if path:
            trailers.append(("Path", path))
        store.commit(store.message(f"undo {row['run']}", trailers))
    return result


def undo_all():
    """Undo every run, newest first, stopping at the first that is blocked."""
    results = []
    while True:
        pending = [row for row in store.runs() if row["state"] != "undone"]
        if not pending:
            return results
        result = undo(pending[0]["run"])
        results.append(result)
        if result["blocked"]:
            return results
