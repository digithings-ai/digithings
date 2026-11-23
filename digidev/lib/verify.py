"""Re-check what digidev wrote, probe the repo, and say so in a few lines. Never a verdict.

For each file the store mirrors under this repo: present with the mirrored
bytes (`ok`), edited or replaced (`changed`), or gone (`missing`). Then the
probes, the review gate where it applies, and optionally a planted-fault run of
the gate. A clean run means "nothing moved since digidev wrote it", a fact about
bytes; whether the setup works is the cold read.

Every finding is `{check, state, detail, path}`. States: ok, changed, missing,
fail (a probe or the gate), skipped (does not apply here).

`verify` writes nothing into the repo. `gate_mutation` uses a scratch directory
under ~/.digidev/tmp, so it is off unless asked for.

`--record` baselines live under `~/.digidev/baselines/<sha256(abs repo)>.json`,
never inside the repo. Crash/gate findings are never baselined.
"""

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import gate
import probes
import store

OK, CHANGED, MISSING, FAIL, SKIPPED = "ok", "changed", "missing", "fail", "skipped"
ARTIFACT = "artifact"
_QUIET = (OK, SKIPPED)


class InstalledGateError(Exception):
    """An installed gate cannot be loaded or exercised. Not a bug: no traceback."""


def finding(check, state, detail, path=""):
    return {"check": check, "state": state, "detail": detail, "path": str(path)}


def _short(value):
    return (value or "unknown")[:12]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def is_repo(repo):
    return (Path(repo) / ".git").exists()


def digidev_moves():
    """Latest destination of each path a finished run moved, following later moves."""
    mapping = {}
    done = [row for row in store.runs() if row["state"] == "done"]
    for row in reversed(done):
        for line in store.trailers(row.get("run_body") or "", "Move"):
            if " -> " not in line:
                continue
            source, destination = line.split(" -> ", 1)
            mapping[source] = destination
    return mapping


def _follow_move(source, moves):
    seen = set()
    current = source
    while current in moves and current not in seen:
        seen.add(current)
        current = moves[current]
    return None if current == source else current


def check_artifact(path, moves=None):
    """One mirrored file, checked against the disk. Always exactly one finding."""
    path = Path(path)
    recorded = store.mirror(path).read_bytes()
    if path.is_dir():
        return finding(ARTIFACT, CHANGED, "a directory sits here now, not the file digidev wrote", path)
    try:
        actual = path.read_bytes()
        where = path
        moved = False
    except OSError:
        destination = _follow_move(str(path), {} if moves is None else moves)
        moved = destination is not None
        where = Path(destination) if moved else path
        try:
            actual = where.read_bytes() if moved else None
        except OSError:
            actual = None
        if actual is None:
            return finding(ARTIFACT, MISSING, "not present; moved or deleted since digidev wrote it", path)
    lines = len(actual.decode("utf-8", "replace").splitlines())
    if actual == recorded:
        if moved:
            return finding(ARTIFACT, OK, f"moved by digidev to {where} ({lines} lines, {len(actual)} bytes)", path)
        return finding(ARTIFACT, OK, f"unchanged ({lines} lines, {len(actual)} bytes)", path)
    if moved:
        return finding(
            ARTIFACT, CHANGED,
            f"moved by digidev to {where}, then edited ({_short(_sha(recorded))} -> {_short(_sha(actual))})",
            path,
        )
    return finding(ARTIFACT, CHANGED,
                   f"edited since digidev wrote it ({_short(_sha(recorded))} -> {_short(_sha(actual))})", path)


def _store_findings(repo):
    out = []
    for row in store.runs():
        if row["state"] == "crashed":
            out.append(finding("store", FAIL, f"run {row['run']} crashed; `digidev undo {row['run']}`", store.home()))
    files = store.mirrored(repo)
    answers = store.home() / store.ANSWERS
    if not files:
        # Informational: an untouched repo is the normal state, not a problem.
        out.append(finding("store", SKIPPED, f"digidev has written nothing under {repo}", store.home()))
    elif store.answer(repo, "working_mode") is None:
        out.append(finding("working_mode", MISSING,
                           f"no working mode recorded at {answers}; found should not start without one", answers))
    return out, files


def _gate(repo):
    """The gate, where it applies. A missing record is not a failure.

    The review record is written by a review and is keyed to HEAD, so a repo
    with no record is the normal state between reviews. Reporting that as a
    failure every time would train the developer to ignore the line.
    """
    record = Path(repo) / gate.RECORD
    if not is_repo(repo):
        return [finding("gate", SKIPPED, "not a git repository, so the gate has no HEAD", repo)]
    if not record.is_file():
        return [
            finding("gate", SKIPPED, f"no review record at {gate.RECORD}; nothing to check", record)
        ]
    code, message = gate.check(repo)
    return [finding("gate", OK if code == 0 else FAIL, message, record)]


def _git(repo, *args):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=digidev", "-c", "user.email=digidev@localhost", *args],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def installed_gate(repo):
    """The gate file named by DIGIDEV_GATE, when that file exists.

    A public checkout does not walk parent directories for a private
    workspace. An overlay that has its own gate sets DIGIDEV_GATE to that
    file. An empty repo, an unset variable, or a missing file means there
    is no installed gate, and the kit gate is used instead.
    """
    if not repo:
        return None
    raw = os.environ.get("DIGIDEV_GATE", "").strip()
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    if candidate.is_file():
        return candidate
    return None


def _load_gate(path):
    spec = importlib.util.spec_from_file_location("digidev_installed_gate", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _mutate_installed_gate(source):
    """Exercise a copy of the installed gate. The real overlay state is not touched."""
    scratch = Path(tempfile.mkdtemp(prefix="gate-mutation-", dir=_scratch_root()))
    try:
        tools = scratch / "overlay" / "tools"
        tools.mkdir(parents=True)
        shutil.copy(source, tools / "gate.py")
        repo = scratch / "repo"
        repo.mkdir()
        (repo / "README.md").write_text("# scratch\n", encoding="utf-8")
        if not (_git(repo, "init", "-q") and _git(repo, "add", ".") and _git(repo, "commit", "-qm", "scratch")):
            return finding("gate-mutation", SKIPPED, "could not make a scratch git repository", scratch)
        module = _load_gate(tools / "gate.py")
        head = module.git(repo, "rev-parse", "HEAD") if hasattr(module, "git") else gate.head_sha(repo)
        if not head:
            return finding("gate-mutation", SKIPPED, "the scratch repository has no HEAD", scratch)
        record = scratch / "overlay" / "state" / module.key(repo) / f"{head}.json"
        record.parent.mkdir(parents=True)

        def plant(payload):
            record.write_text(json.dumps(payload), encoding="utf-8")
            return module.check(repo, head)

        planted = plant({
            "head": head, "verdict": "approved", "reviewer": "mutation",
            "tests": ["planted fault"],
            "findings": [{"severity": "high", "disposition": f"fixed {head[:7]}"}],
        })
        if planted == 0:
            return finding(
                "gate-mutation", FAIL,
                "the installed gate exited 0 on a planted high; it cannot fail", source,
            )
        clean = plant({
            "head": head, "verdict": "approved", "reviewer": "mutation",
            "tests": ["clean record"], "findings": [],
        })
        if clean != 0:
            return finding(
                "gate-mutation", FAIL, "the installed gate rejected a clean record", source,
            )
        return finding(
            "gate-mutation", OK,
            "the installed gate rejected a planted high and passed a clean record", source,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def gate_mutation(repo=None):
    installed = installed_gate(repo)
    if installed is not None:
        try:
            return _mutate_installed_gate(installed)
        except (SyntaxError, ImportError, AttributeError, RuntimeError) as exc:
            raise InstalledGateError(f"installed gate {installed} is unusable: {exc}") from None
    return _mutate_kit_gate()


def _mutate_kit_gate():
    """Prove the gate can fail: plant an unresolved `high`, then resolve it.

    A gate that has never been seen to fail is a gate nobody knows the state of,
    so this plants the exact fault the rules name and checks both outcomes.

    It runs in a throwaway repository under $DIGIDEV_HOME, never in the
    developer's repo: verify must not write into a repo, and a real review
    record must never be overwritten to test the gate. That scratch directory is
    why this is opt-in rather than part of every `verify` call.
    """
    scratch = Path(tempfile.mkdtemp(prefix="gate-mutation-", dir=_scratch_root()))
    record = None
    try:
        repo = scratch / "repo"
        repo.mkdir()
        (repo / "README.md").write_text("# scratch\n", encoding="utf-8")
        if not (_git(repo, "init", "-q") and _git(repo, "add", ".") and _git(repo, "commit", "-qm", "scratch")):
            return finding(
                "gate-mutation",
                SKIPPED,
                "could not make a scratch git repository, so the gate was not exercised",
                scratch,
            )
        head = gate.head_sha(repo)
        if not head:
            return finding("gate-mutation", SKIPPED, "the scratch repository has no HEAD", scratch)

        record = repo / gate.RECORD
        record.parent.mkdir(parents=True)
        record.write_text(
            json.dumps({"head": head, "findings": [{"id": "m1", "severity": "high", "disposition": ""}]}),
            encoding="utf-8",
        )
        planted, _ = gate.check(repo)
        if planted == 0:
            return finding(
                "gate-mutation",
                FAIL,
                "the gate exited 0 on a planted unresolved `high`; it cannot fail",
                record,
            )

        record.write_text(
            json.dumps(
                {"head": head, "findings": [{"id": "m1", "severity": "high", "disposition": f"fixed {head[:7]}"}]}
            ),
            encoding="utf-8",
        )
        resolved, message = gate.check(repo)
        if resolved != 0:
            return finding(
                "gate-mutation", FAIL, f"the gate rejected a resolved record: {message}", record
            )
        return finding(
            "gate-mutation",
            OK,
            "a planted unresolved `high` exited 1; resolving it exited 0",
            record,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def _scratch_root():
    path = store.home() / "tmp"
    path.mkdir(parents=True, exist_ok=True)
    return path


def grade(answer, key):
    """Grade a cold-read answer where code can: the recorded test command, verbatim.

    The other four answers are judged by the agent; a regex over "where does work
    go" would be a guess wearing a verdict.
    """
    if not key:
        return [finding("cold-read", SKIPPED, "no test command recorded, so the definition of done cannot be checked")]
    text = str(answer or "")
    if not text.strip():
        return [finding("cold-read", FAIL, "the answer is empty")]
    if str(key).strip() not in text:
        return [finding("cold-read", FAIL, f"the answer does not contain the recorded test command verbatim: {key!r}")]
    return [finding("cold-read", OK, "the answer contains the recorded test command verbatim; the rest is the agent's call")]


def verify(repo, answer=None, mutation=False):
    """Every finding for one repo. Never raises on missing state."""
    repo = str(Path(repo).expanduser().absolute())
    out, files = _store_findings(repo)
    moves = digidev_moves()
    out.extend(check_artifact(path, moves) for path in files)
    for item in probes.run(repo):
        where = item["path"]
        located = f"{where}: " if where else ""
        out.append(finding(item["probe"], FAIL, f"{item['severity']}: {located}{item['message']}", where))
    out.extend(_gate(repo))
    if mutation:
        out.append(gate_mutation(repo))
    if answer is not None:
        out.extend(grade(answer, store.answer(repo, "test_command")))
    return out


# Baselines live under store.home()/baselines/<hash>.json — never in the repo.
NEVER_BASELINE = frozenset({"store", "gate", "gate-mutation", "working_mode"})


def _key(item):
    """A finding's identity: check, path, and the detail message."""
    return f"{item['check']}|{item['path']}|{item['detail']}"


def baseline_path(repo):
    """~/.digidev/baselines/<sha256 of absolute repo path>.json"""
    abs_repo = str(Path(repo).expanduser().absolute())
    digest = hashlib.sha256(abs_repo.encode()).hexdigest()
    return store.home() / "baselines" / f"{digest}.json"


def load_baseline(repo):
    """Findings that were already there before digidev touched the repo."""
    try:
        return set(json.loads(baseline_path(repo).read_text(encoding="utf-8")))
    except Exception:
        return set()


def save_baseline(repo, findings):
    """Record today's findings as the floor. Only what comes after is digidev's fault.

    Crash/gate/working_mode findings are never written: they must always fail.
    """
    path = baseline_path(repo)
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted({
        _key(item) for item in problems(findings) if item["check"] not in NEVER_BASELINE
    })
    path.write_text(json.dumps(keys, indent=2) + "\n", encoding="utf-8")
    return keys


def accepted_keys(repo, findings):
    """Finding keys the developer accepted on files digidev does not own.

    Artifact, crash, gate and working-mode findings cannot be accepted away.
    A probe on a file the mirror still holds cannot either: digidev wrote it.
    """
    raw = store.answer(repo, "accepted_findings")
    if not isinstance(raw, str) or not raw.strip():
        return set()
    try:
        listed = json.loads(raw)
    except ValueError:
        return set()
    if not isinstance(listed, list) or not all(isinstance(item, str) and item.strip() for item in listed):
        return set()
    owned = set(store.mirrored(repo))
    wanted = set(listed)
    return {
        _key(item) for item in findings
        if _key(item) in wanted
        and item["check"] not in NEVER_BASELINE
        and item["check"] != ARTIFACT
        and item["path"] not in owned
    }


def new_problems(findings, baseline):
    """Problems the repo did not already have when the baseline was taken.

    Findings whose check is in NEVER_BASELINE always surface, even if a baseline
    file somehow listed them.
    """
    out = []
    for item in problems(findings):
        if item["check"] in NEVER_BASELINE or _key(item) not in baseline:
            out.append(item)
    return out


def problems(findings):
    """The findings that are not `ok` or `skipped`. The caller decides what that is worth."""
    return [item for item in findings if item["state"] not in _QUIET]


def render(findings):
    """What a person reads. It may not say the setup is good: only counts, and what moved."""
    artifacts = [item for item in findings if item["check"] == ARTIFACT]
    counts = {state: sum(1 for item in artifacts if item["state"] == state) for state in (OK, CHANGED, MISSING)}
    lines = [f"digidev verify: {len(artifacts)} file(s) - "
             f"{counts[OK]} ok, {counts[CHANGED]} changed, {counts[MISSING]} missing"]
    for item in artifacts:
        lines.append(f"  {item['state']:<8} {item['path']}  {item['detail']}")
    checks = [item for item in findings if item["check"] != ARTIFACT]
    if checks:
        lines.append("checks:")
        for item in checks:
            lines.append(f"  {item['check']} [{item['state']}]: {item['detail']}".replace("\n", " "))
    return "\n".join(lines)
