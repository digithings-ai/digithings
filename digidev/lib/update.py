"""The `update` verb: re-derive everything generated, and re-sync the upstream.

Two jobs, one exit contract. Derived files (project projections, lane-brief
shared sections and anything declared as `render_from`) are recomputed from
their source of truth and compared byte for byte; the workspace is also
compared with its configured upstream. Nothing is written unless `--apply` is
asked for, and `--apply` writes only through an injected writer and pulls only
through an injected runner.

Exit codes: `0` clean, `1` behind or drifted, `2` the check could not run. A
failed fetch is `2`, never a false clean: not knowing is reported as not
knowing.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tomllib
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

TOML_NAME = "digidev.toml"
PROJECTION = ".digidev-project.md"

DEFAULTS = {
    "remote": None,
    "base": None,
    "state_dir": ".digidev",
    "projects_dir": "projects",
    "repos_dir": ".",
    "project_allowlist": [],
    "lane_brief_dir": None,
    "brief_sections": None,
    "render": [],
}

# Paths that must stay inside the workspace. `repos_dir` is exempt: repos are
# commonly siblings of the workspace, so a `..` there is a configuration
# choice, not an escape.
RELATIVE_KEYS = ("state_dir", "projects_dir", "lane_brief_dir", "brief_sections")
PATH_KEYS = (*RELATIVE_KEYS, "repos_dir")

SECTION_PAIR = re.compile(
    r"(<!--\s*digidev:section\s+"
    r"(?P<name>[A-Za-z0-9_.-]+(?:\s+[A-Za-z0-9_.-]+)*)\s*-->)"
    r"(?P<body>.*?)"
    r"(<!--\s*/digidev:section\s+(?P=name)\s*-->)",
    re.S,
)

UPSTREAM_KEYS = ("remote", "base", "ref", "state", "behind", "reason")


class UpdateError(Exception):
    """The verb cannot proceed. `status` says which exit code it earns."""

    def __init__(self, message, status="refused"):
        super().__init__(message)
        self.status = status


class WriteRefused(UpdateError):
    """A write or a git command aimed somewhere it is not allowed to go."""


@dataclass(frozen=True)
class Run:
    """One finished command: enough to decide, not a stream."""

    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self):
        return self.returncode == 0


# --- settings ---------------------------------------------------------------


def _toml_update(root):
    path = root / TOML_NAME
    if not path.is_file():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        raise UpdateError(f"{path}: cannot be read: {exc}") from None
    table = data.get("update", {})
    if not isinstance(table, dict):
        raise UpdateError(f"{TOML_NAME}: [update] must be a table, got {type(table).__name__}")
    return table


def _marker_update(cfg):
    marker = getattr(cfg, "workspace", None) or {}
    if not isinstance(marker, dict):
        return {}
    table = marker.get("update")
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise UpdateError(f"{TOML_NAME}: marker 'update' must be an object")
    return table


def _relative_path(value, key, root, allow_parent=False):
    if not isinstance(value, str):
        raise UpdateError(f"{TOML_NAME}: {key} must be a relative path, got {value!r}")
    path = Path(value)
    if path.is_absolute() or value.startswith("~"):
        raise UpdateError(
            f"{TOML_NAME}: {key} must be a relative path inside {root}, got {value!r}"
        )
    resolved = (root / path).resolve()
    if not allow_parent and not resolved.is_relative_to(root):
        raise UpdateError(
            f"{TOML_NAME}: {key} must be a relative path inside {root}, got {value!r}"
        )
    return value


def settings(cfg):
    """The `[update]` table, merged over defaults, every path validated."""
    root = cfg.root.resolve()
    data = dict(_marker_update(cfg))
    data.update(_toml_update(root))

    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise UpdateError(
            f"{TOML_NAME}: unknown [update] key(s) {', '.join(unknown)}; "
            f"known: {', '.join(sorted(DEFAULTS))}"
        )

    merged = dict(DEFAULTS)
    merged.update(data)

    for key in PATH_KEYS:
        if merged[key] is None:
            continue
        merged[key] = _relative_path(merged[key], key, root, allow_parent=key == "repos_dir")

    allowlist = merged["project_allowlist"]
    if not isinstance(allowlist, list) or not all(isinstance(item, str) for item in allowlist):
        raise UpdateError(f"{TOML_NAME}: project_allowlist must be a list of repo names")
    for repo in allowlist:
        if not repo or "/" in repo or repo in {".", ".."}:
            raise UpdateError(f"{TOML_NAME}: project_allowlist entry {repo!r} is not a repo name")

    render = merged["render"]
    if not isinstance(render, list):
        raise UpdateError(f"{TOML_NAME}: render must be a list of {{target, source}} tables")
    entries = []
    for item in render:
        if not isinstance(item, dict):
            raise UpdateError(f"{TOML_NAME}: each render entry must be a table")
        entry = {}
        for key in ("target", "source"):
            value = item.get(key)
            if not isinstance(value, str):
                raise UpdateError(f"{TOML_NAME}: render wants a {key}")
            if Path(value).is_absolute() or value.startswith("~") or ".." in Path(value).parts:
                raise UpdateError(
                    f"{TOML_NAME}: render {key} must be a relative path inside {root}, "
                    f"got {value!r}"
                )
            entry[key] = value
        entries.append(entry)
    merged["render"] = entries

    for key in ("remote", "base"):
        if merged[key] is not None and not isinstance(merged[key], str):
            raise UpdateError(f"{TOML_NAME}: {key} must be a string")
    return merged


# --- the injected runner ----------------------------------------------------


def _safe_argv(argv):
    """Only `git`, with no argument that can point outside the workspace."""
    argv = [str(item) for item in argv]
    if not argv or argv[0] != "git":
        raise WriteRefused(f"refused command: only git is run here, got {argv[:1]!r}")
    for item in argv[1:]:
        if item == "-C":
            raise WriteRefused(f"refused git argument {item!r}: it can leave the workspace")
        if item.startswith(("--git-dir=", "--work-tree=", "--exec-path=")):
            raise WriteRefused(f"refused git argument {item!r}: it can leave the workspace")
        if item.startswith(("/", "~")) or item == ".." or item.startswith("../"):
            raise WriteRefused(f"refused git argument {item!r}: outside the workspace")
        if "/../" in item or item.endswith("/.."):
            raise WriteRefused(f"refused git argument {item!r}: outside the workspace")
    return argv


def subprocess_runner(cfg, timeout=120):
    """The default runner: git, in the workspace root, never prompting."""
    root = cfg.root.resolve()

    def run(argv):
        args = _safe_argv(argv)
        try:
            completed = subprocess.run(
                args,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=timeout,
                env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "/bin/true"},
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return Run(2, "", f"cannot run git: {exc}")
        return Run(completed.returncode, completed.stdout, completed.stderr)

    return run


def _why(run):
    detail = (run.stderr or run.stdout).strip().splitlines()
    return detail[0] if detail else f"git exited {run.returncode}"


def _state(status, remote=None, base=None, ref=None, behind=0, reason=None):
    return {
        "remote": remote,
        "base": base,
        "ref": ref,
        "state": status,
        "behind": behind,
        "reason": reason,
    }


def upstream(cfg, runner=None, resolved=None):
    """Compare the workspace with its configured upstream. Read-only."""
    resolved = resolved or settings(cfg)
    runner = runner or subprocess_runner(cfg)

    probe = runner(["git", "rev-parse", "--git-dir"])
    if not probe.ok:
        return _state("cannot-check", reason=f"not a git repository: {_why(probe)}")

    remote = resolved.get("remote")
    base = resolved.get("base")
    ref = f"{remote}/{base}" if remote and base else None
    if ref is None:
        track = runner(
            ["git", "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"]
        )
        tracked = track.stdout.strip()
        if not track.ok or "/" not in tracked:
            return _state("cannot-check", reason=f"no upstream configured: {_why(track)}")
        ref = tracked
        remote, base = tracked.split("/", 1)

    fetched = runner(["git", "fetch", "--quiet", remote, base])
    if not fetched.ok:
        return _state("cannot-check", remote, base, ref, reason=_why(fetched))

    count = runner(["git", "rev-list", "--count", f"HEAD..{ref}"])
    if not count.ok:
        return _state("cannot-check", remote, base, ref, reason=_why(count))
    try:
        behind = int(count.stdout.strip() or "0")
    except ValueError:
        return _state(
            "cannot-check", remote, base, ref, reason=f"unreadable commit count: {count.stdout!r}"
        )
    if behind:
        return _state("behind", remote, base, ref, behind)
    return _state("up-to-date", remote, base, ref, 0)


# --- derived files ----------------------------------------------------------


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise UpdateError(f"cannot read {path}: {exc}") from None


def _display(path, root):
    """Workspace-relative for a path inside it, absolute for one outside."""
    resolved = Path(path).resolve()
    try:
        return resolved.relative_to(root).as_posix()
    except ValueError:
        return str(resolved)


def _sections(text):
    return {match.group("name"): match.group("body").strip("\n") for match in SECTION_PAIR.finditer(text)}


def _splice(text, sections):
    """Replace each marked region; everything outside the markers is untouched."""
    unknown = []

    def replace(match):
        name = match.group("name")
        body = sections.get(name)
        if body is None:
            unknown.append(name)
            return match.group(0)
        return f"{match.group(1)}\n{body}\n{match.group(4)}"

    return SECTION_PAIR.sub(replace, text), unknown


def _derive(cfg, resolved):
    """`(findings, writes, skipped)` for every generated file."""
    root = cfg.root.resolve()
    findings, writes, skipped = [], {}, []

    def drift(kind, path, message):
        findings.append({"kind": kind, "file": _display(path, root), "message": message})

    projects_dir = root / resolved["projects_dir"]
    repos_dir = (root / resolved["repos_dir"]).resolve()
    for repo in resolved["project_allowlist"]:
        repo_dir = repos_dir / repo
        if not (repo_dir / ".git").exists():
            skipped.append({"file": _display(repo_dir, root), "reason": "repo not present"})
            continue
        source = projects_dir / f"{repo}.md"
        if not source.is_file():
            skipped.append({"file": _display(source, root), "reason": "no project source"})
            continue
        text = _read(source)
        target = repo_dir / PROJECTION
        if not target.is_file() or _read(target) != text:
            drift("projection", target, f"out of date with {_display(source, root)}")
            writes[target] = text
        git_dir = repo_dir / ".git"
        if git_dir.is_dir():
            exclude = git_dir / "info" / "exclude"
            current = _read(exclude) if exclude.is_file() else ""
            listed = [line.strip() for line in current.splitlines()]
            if PROJECTION not in listed:
                drift("exclude", exclude, f"{PROJECTION} is not in .git/info/exclude")
                separator = "" if not current or current.endswith("\n") else "\n"
                writes[exclude] = f"{current}{separator}{PROJECTION}\n"

    lane_dir = resolved["lane_brief_dir"]
    sections_path = resolved["brief_sections"]
    if lane_dir and sections_path:
        source = root / sections_path
        if not source.is_file():
            raise UpdateError(f"brief_sections source is missing: {source}")
        sections = _sections(_read(source))
        briefs = sorted((root / lane_dir).rglob("*.md")) if (root / lane_dir).is_dir() else []
        for brief in briefs:
            text = _read(brief)
            if not SECTION_PAIR.search(text):
                skipped.append({"file": _display(brief, root), "reason": "no section markers"})
                continue
            spliced, unknown = _splice(text, sections)
            if unknown:
                skipped.append(
                    {
                        "file": _display(brief, root),
                        "reason": "unknown section(s): " + ", ".join(sorted(set(unknown))),
                    }
                )
            if spliced != text:
                drift("brief", brief, "shared sections are out of date")
                writes[brief] = spliced

    for entry in resolved["render"]:
        source = root / entry["source"]
        target = root / entry["target"]
        if not source.is_file():
            skipped.append({"file": _display(target, root), "reason": f"no source {entry['source']}"})
            continue
        text = _read(source)
        if not target.is_file() or _read(target) != text:
            drift("render", target, f"not rendered from {entry['source']}")
            writes[target] = text

    findings.sort(key=lambda item: (item["file"], item["kind"], item["message"]))
    skipped.sort(key=lambda item: (item["file"], item["reason"]))
    return findings, writes, skipped


# --- the plan ---------------------------------------------------------------


def _result(cfg, mode, status, clean, state, findings, writes, skipped, backup, restored, error):
    root = cfg.root.resolve()
    return {
        "command": "update",
        "workspace": str(root),
        "mode": mode,
        "status": status,
        "clean": clean,
        "upstream": state,
        "findings": findings,
        "changes": sorted({_display(path, root) for path in writes}),
        "skipped": skipped,
        "backup": backup,
        "restored": restored,
        "error": error,
    }


def _status(state, findings, mode):
    if state["state"] == "cannot-check":
        return "cannot-check"
    behind = state["state"] == "behind"
    drifted = bool([item for item in findings if item["kind"] != "upstream"])
    if mode == "apply":
        if findings or behind:
            return "applied"
        return "clean"
    if behind and drifted:
        return "behind+drift"
    if behind:
        return "behind"
    if drifted:
        return "drift"
    return "clean"


def _build(cfg, runner=None, mode="dry-run"):
    resolved = settings(cfg)
    runner = runner or subprocess_runner(cfg)
    state = upstream(cfg, runner, resolved)
    findings, writes, skipped = _derive(cfg, resolved)
    if state["state"] == "behind":
        findings.insert(
            0,
            {
                "kind": "upstream",
                "file": state["ref"] or "",
                "message": f"behind {state['ref']} by {state['behind']} commit(s)",
            },
        )
    status = _status(state, findings, mode)
    return resolved, state, findings, writes, skipped, status


def plan(cfg, runner=None):
    """The dry run: fetch once, report drift, write nothing."""
    _, state, findings, writes, skipped, status = _build(cfg, runner)
    return _result(
        cfg, "dry-run", status, status == "clean", state, findings, writes, skipped, None, False, None
    )


def update_check(cfg):
    """The `check` engine's drift input: derived files only, no network."""
    resolved = settings(cfg)
    findings, writes, skipped = _derive(cfg, resolved)
    root = cfg.root.resolve()
    return {
        "command": "update",
        "workspace": str(root),
        "findings": findings,
        "changes": sorted({_display(path, root) for path in writes}),
        "skipped": skipped,
    }


def exit_code(result):
    status = result.get("status")
    if status == "cannot-check":
        return 2
    if status in {"clean", "applied"}:
        return 0
    return 1


def render(result):
    """One line per step, in the order a reader wants them."""
    state = result["upstream"]
    lines = []
    if state["state"] == "cannot-check":
        lines.append(f"upstream   cannot check: {state['reason']}")
    elif state["state"] == "behind":
        lines.append(f"upstream   {state['ref']}: behind {state['behind']}")
    else:
        lines.append(f"upstream   {state['ref'] or '-'}: up to date")

    drifted = [item for item in result["findings"] if item["kind"] != "upstream"]
    if drifted:
        names = ", ".join(item["file"] for item in drifted)
        lines.append(f"drift      {len(drifted)} file(s): {names}")
    else:
        lines.append("drift      none")

    skipped = result["skipped"]
    if skipped:
        detail = ", ".join(f"{item['file']} ({item['reason']})" for item in skipped)
        lines.append(f"skipped    {len(skipped)}: {detail}")

    if result["mode"] == "apply":
        if result["backup"]:
            lines.append(f"backup     {result['backup']}")
        count = len(result["changes"])
        lines.append(f"write      {count} file(s)" if count else "write      nothing to write")
        if state["state"] == "behind":
            lines.append(f"pull       fast-forward {state['ref']}")
    else:
        count = len(result["changes"])
        lines.append(
            f"write      {count} file(s), dry-run" if count else "write      nothing to write, dry-run"
        )
    return "\n".join(lines)


# --- writing ----------------------------------------------------------------


class GuardedWriter:
    """The only path to disk: a planned target, under a declared root."""

    def __init__(self, allowed, roots):
        self.allowed = {Path(item).resolve() for item in allowed}
        self.roots = [Path(item).resolve() for item in roots]

    def check(self, path):
        resolved = Path(path).resolve()
        if not any(resolved.is_relative_to(root) for root in self.roots):
            raise WriteRefused(f"refused {path}: outside {', '.join(str(r) for r in self.roots)}")
        if self.allowed and resolved not in self.allowed:
            raise WriteRefused(f"refused {path}: not a planned target")
        return resolved

    def __call__(self, path, text):
        resolved = self.check(path)
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(text, encoding="utf-8")


def guarded_writer(cfg, allowed, roots=None):
    resolved_roots = [cfg.root.resolve()]
    for root in roots or []:
        resolved = Path(root).resolve()
        if resolved not in resolved_roots:
            resolved_roots.append(resolved)
    return GuardedWriter(allowed, resolved_roots)


def _backup_key(display):
    """A copy path that stays inside the backup directory even for an outside root."""
    path = Path(display)
    if path.is_absolute():
        return "_abs_" + str(path).lstrip("/").replace("/", "__")
    return display


def _backup(cfg, resolved, paths, clock):
    root = cfg.root.resolve()
    state_dir = (root / resolved["state_dir"]).resolve()
    stamp = clock().astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = state_dir / "backups" / stamp
    suffix = 1
    while backup.exists():
        suffix += 1
        backup = state_dir / "backups" / f"{stamp}-{suffix}"

    entries = []
    for path in sorted(set(paths)):
        target = Path(path).resolve()
        display = _display(target, root)
        entry = {"path": display, "copy": _backup_key(display), "existed": target.is_file()}
        entries.append(entry)
        if entry["existed"]:
            copy = backup / "files" / entry["copy"]
            copy.parent.mkdir(parents=True, exist_ok=True)
            copy.write_bytes(target.read_bytes())

    manifest = {
        "created_at": clock().astimezone(timezone.utc).isoformat(),
        "workspace": str(root),
        "files": entries,
    }
    backup.mkdir(parents=True, exist_ok=True)
    (backup / "manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return backup


def _restore(cfg, backup):
    """Put every backed-up file back byte for byte; drop only files this run made."""
    root = cfg.root.resolve()
    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
    restored = 0
    for entry in manifest["files"]:
        target = Path(entry["path"])
        if not target.is_absolute():
            target = root / target
        if entry["existed"]:
            data = (backup / "files" / entry["copy"]).read_bytes()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            restored += 1
        elif target.is_file():
            # Only ever a file the failed run itself created.
            target.unlink()
            restored += 1
    return restored


def _changelog_lines(cfg, changed, day):
    root = cfg.root.resolve()
    return [
        f"{day} · {_display(root / rel, root)} · update · re-derived from its source · digidev update"
        for rel in changed
    ]


def _append_changelog(cfg, writer, lines):
    changelog = (cfg.root / cfg.changelog).resolve()
    try:
        existing = changelog.read_text(encoding="utf-8")
    except FileNotFoundError:
        existing = ""
    separator = "" if not existing or existing.endswith("\n") else "\n"
    writer(changelog, existing + separator + "\n".join(lines) + "\n")


def apply(cfg, runner=None, writer=None, clock=None):
    """Back up, re-derive, fast-forward, and undo everything on any failure."""
    clock = clock or (lambda: datetime.now(timezone.utc))
    # The CLI injects nothing: without this the merge below calls None.
    runner = runner or subprocess_runner(cfg)
    resolved, state, findings, writes, skipped, _ = _build(cfg, runner, mode="apply")
    if state["state"] == "cannot-check":
        raise UpdateError(
            f"cannot check the upstream: {state['reason']}", status="cannot-check"
        )

    behind = state["behind"]
    root = cfg.root.resolve()
    if not writes and not behind:
        return _result(
            cfg, "apply", "clean", True, state, findings, writes, skipped, None, False, None
        )

    changelog = (root / cfg.changelog).resolve()
    backup_set = [*writes, root / cfg.instruction_root]
    if changelog.is_file():
        backup_set.append(changelog)
    backup = _backup(cfg, resolved, backup_set, clock)
    backup_display = _display(backup, root)

    repos_dir = (root / resolved["repos_dir"]).resolve()
    writer = writer or guarded_writer(cfg, allowed=[*writes, changelog], roots=[repos_dir])
    check = getattr(writer, "check", None)
    try:
        if check is not None:
            for path in (*writes, changelog):
                check(path)
        for path in sorted(writes):
            writer(path, writes[path])
        if writes:
            lines = _changelog_lines(cfg, [p for p in writes], clock().date().isoformat())
            _append_changelog(cfg, writer, lines)
        if behind:
            merged = runner(["git", "merge", "--ff-only", "--quiet", state["ref"]])
            if not merged.ok:
                raise UpdateError(f"fast-forward to {state['ref']} failed: {_why(merged)}")
    except Exception as exc:  # every failure restores, then reports
        detail = str(exc) or exc.__class__.__name__
        try:
            restored = _restore(cfg, backup)
        except Exception as restore_exc:
            raise UpdateError(
                f"{detail}; the backup at {backup_display} could not be restored: {restore_exc}"
            ) from None
        status = exc.status if isinstance(exc, UpdateError) else "refused"
        raise UpdateError(
            f"{detail}; restored the backup {backup_display} ({restored} file(s))",
            status=status,
        ) from None

    return _result(
        cfg, "apply", "applied", True, state, findings, writes, skipped, backup_display, False, None
    )
