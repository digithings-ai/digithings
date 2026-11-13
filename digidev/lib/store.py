"""~/.digidev as a git repository: the receipt for every file digidev writes.

    ~/.digidev/
      files/<path relative to $HOME>   mirror of every file a run wrote
      answers.json                     working mode, test command, cold-read answers
      archive/<run>/                   moved-out and undone bytes; ignored by git

A run is two commits. `pre <run>` holds the bytes on disk before anything is
written, with the plan in its message; `run <run>` holds the bytes written, with
`Mode:`, `Move:`, `Inode:` and `Created-dir:` trailers. `undo <run>` is a third.
A `pre` with no `run` is a crashed run.

Moves are not mirrored: a repo with `.git` and `node_modules` does not belong in
git. A move is a `Move:` trailer, and an archive's bytes go to `archive/`.

Git runs with signing and hooks off, no global or system config, and a local
identity, so the developer's own git setup can neither break a run nor see one.
"""

import fcntl
import json
import os
import subprocess
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

GIT = ("git", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
       "-c", "user.name=digidev", "-c", "user.email=digidev@localhost")
IGNORED = "archive/\nbaselines/\nlock\ntmp/\n"
ANSWERS = "answers.json"
# Env vars that would redirect digidev's store git into a developer's checkout.
_GIT_REDIRECT = (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)


class StoreError(RuntimeError):
    """The store cannot do what was asked. Nothing was half done."""


def home():
    return Path(os.path.abspath(os.path.expanduser(os.environ.get("DIGIDEV_HOME") or "~/.digidev")))


def user_home():
    return Path(os.path.abspath(os.path.expanduser("~")))


def rel(path):
    """The path relative to $HOME. ValueError for a path outside it."""
    return Path(os.path.abspath(path)).relative_to(user_home())


def mirror(path):
    return home() / "files" / rel(path)


def archive_dir(run):
    return home() / "archive" / run


def new_run_id():
    """Sortable, and unique within a second."""
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:6]


def git(*args, data=None):
    env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    for key in _GIT_REDIRECT:
        env.pop(key, None)
    result = subprocess.run([*GIT, "-C", str(home()), *args], input=data,
                            capture_output=True, env=env, timeout=60)
    if result.returncode:
        raise StoreError(f"git {args[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def ensure():
    """Make the store a repository. Idempotent, and never touches an existing history."""
    root = home()
    if (root / ".git").is_dir():
        (root / ".gitignore").write_text(IGNORED, encoding="utf-8")
        return root
    root.mkdir(parents=True, exist_ok=True)
    git("init", "-q")
    (root / ".gitignore").write_text(IGNORED, encoding="utf-8")
    if not (root / ANSWERS).exists():
        (root / ANSWERS).write_text("{}\n", encoding="utf-8")
    git("add", "-A")
    git("commit", "-q", "--allow-empty", "-m", "init")
    return root


@contextmanager
def locked():
    """One writer at a time: two runs must not interleave on the same paths."""
    home().mkdir(parents=True, exist_ok=True)
    with open(home() / "lock", "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            ensure()
            # A crash can leave the working tree ahead of HEAD; HEAD is the truth.
            git("reset", "-q", "--hard")
            git("clean", "-qfd", "--", "files")
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def commit(message):
    git("add", "-A")
    git("commit", "-q", "--allow-empty", "-F", "-", data=message.encode("utf-8"))
    return git("rev-parse", "HEAD").decode().strip()


def message(subject, trailers):
    """A commit message: subject, blank line, one `Key: value` per trailer."""
    lines = [f"{key}: {value}" for key, value in trailers]
    return subject + ("\n\n" + "\n".join(lines) if lines else "") + "\n"


def trailers(body, key):
    prefix = f"{key}: "
    return [line[len(prefix):] for line in body.splitlines() if line.startswith(prefix)]


def history():
    """Every commit, newest first, as (sha, unix time, subject, body)."""
    if not (home() / ".git").is_dir():
        return []
    out = git("log", "--format=%H%x00%ct%x00%B%x1e").decode("utf-8", "replace")
    rows = []
    for record in out.split("\x1e"):
        record = record.strip("\n")
        if not record:
            continue
        sha, stamp, body = record.split("\x00", 2)
        rows.append((sha, int(stamp), body.split("\n", 1)[0], body))
    return rows


def runs():
    """Every run, newest first: {run, pre, run_commit, undos, time, state}.

    state is `crashed` (a pre with no run), `undone` (a full undo with nothing
    blocked), or `done`. A partial undo (`--path`, or blocked paths) leaves the
    run `done`, so a later undo finishes the job.
    """
    found = {}
    for order, (sha, stamp, subject, body) in enumerate(reversed(history())):
        verb, _, run = subject.partition(" ")
        if verb not in ("pre", "run", "undo") or not run:
            continue
        row = found.setdefault(run, {"run": run, "pre": None, "run_commit": None,
                                     "undos": [], "time": stamp, "order": order})
        if verb == "pre":
            row["pre"], row["pre_body"] = sha, body
        elif verb == "run":
            row["run_commit"], row["run_body"] = sha, body
        else:
            row["undos"].append((sha, body))
    for row in found.values():
        full = any(not trailers(body, "Path") and not trailers(body, "Blocked") for _, body in row["undos"])
        row["state"] = "undone" if full else ("done" if row["run_commit"] else "crashed")
    return sorted(found.values(), key=lambda row: row["order"], reverse=True)


def find(run):
    return next((row for row in runs() if row["run"] == run), None)


def blob(commit_sha, path):
    """The bytes a commit holds for a mirrored path, or None if it holds none."""
    try:
        return git("show", f"{commit_sha}:files/{rel(path).as_posix()}")
    except StoreError:
        return None


def changed(pre, after):
    """Mirrored paths (absolute) whose bytes differ between two commits."""
    out = git("diff", "--name-only", "-z", "--no-renames", pre, after, "--", "files").decode()
    return [str(user_home() / name[len("files/"):]) for name in out.split("\0") if name]


def answers(commit_sha=None):
    if commit_sha:
        try:
            return json.loads(git("show", f"{commit_sha}:{ANSWERS}") or b"{}")
        except (StoreError, ValueError):
            return {}
    try:
        return json.loads((home() / ANSWERS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def answer(repo, name):
    """A recorded answer: the repo's own wins over the machine's. None if never asked."""
    data = answers()
    if repo:
        value = (data.get("repos") or {}).get(os.path.abspath(repo), {}).get(name)
        if value is not None:
            return value
    return (data.get("machine") or {}).get(name)


def set_answers(data):
    (home() / ANSWERS).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def mirrored(repo=None):
    """Every file the mirror holds now, as absolute paths, optionally under one repo."""
    base = home() / "files"
    if not base.is_dir():
        return []
    out = sorted(str(user_home() / path.relative_to(base)) for path in base.rglob("*") if path.is_file())
    if repo:
        prefix = os.path.abspath(repo) + os.sep
        out = [path for path in out if path.startswith(prefix)]
    return out
