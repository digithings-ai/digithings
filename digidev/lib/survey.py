"""Survey a workspace and report facts. Never labels.

This module answers "what is here?" and refuses to answer "what should I do about it?".
That judgement belongs to the agent, which has context this code cannot have: what the
developer said, what they are working on, what they forgot about.

Everything returned here is checkable. If a fact cannot be checked cheaply, it is not here.
"""

import functools
import json
import os
import subprocess
from pathlib import Path

from probes import ANTIGRAVITY_ROOTS

SKIP_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", ".next", ".turbo",
    "__pycache__", ".mypy_cache", ".pytest_cache", "target", "vendor",
}

MARKERS = (
    "package.json", "pyproject.toml", "go.mod", "Cargo.toml", "Gemfile", "Makefile",
    "AGENTS.md", "CLAUDE.md", "GEMINI.md", ".cursorrules", ".mcp.json",
)

HARNESS_DIRS = (
    ".claude", ".cursor", ".opencode", ".codex", ".grok", ".gemini",
    *ANTIGRAVITY_ROOTS,
    ".github/copilot-instructions.md",
)


def _run(args, cwd=None):
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git(repo, *args):
    result = _run(["git", "-C", str(repo), *args])
    if result is None or result.returncode != 0:
        return ""
    return result.stdout.strip()


def is_repo(path):
    dot_git = Path(path) / ".git"
    return dot_git.is_dir() or dot_git.is_file()


def find_repos(root, max_depth=3):
    """Every directory under root that is a git repository, at any depth up to max_depth."""
    root = Path(root).expanduser().resolve()
    found = []
    if is_repo(root):
        found.append(root)
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        depth = len(here.relative_to(root).parts)
        if depth >= max_depth:
            dirnames[:] = []
            continue
        dirnames[:] = [
            name for name in dirnames
            if name not in SKIP_DIRS and not name.startswith(".git")
        ]
        for name in list(dirnames):
            candidate = here / name
            if is_repo(candidate):
                found.append(candidate.resolve())
                dirnames.remove(name)
    # A symlinked repo resolves to a path that may also be reached directly.
    # Listing it twice invents a duplicate the agent might "tidy away".
    unique = {str(path): path for path in found}
    return sorted(unique.values())


def _size(path, limit=20000):
    """Bytes and file count, and whether the count was cut short.

    The cap keeps a survey fast, but reporting 20,001 files and 669MB for a
    directory that holds 187,259 files and 3.78GB is a lie the developer acts
    on. A truncated count is a floor, and is reported as one.
    """
    total = files = 0
    for dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            files += 1
            if files > limit:
                return total, files, True
            try:
                total += (Path(dirpath) / name).stat().st_size
            except OSError:
                pass
    return total, files, False


def worktrees(repo):
    out = _git(repo, "worktree", "list", "--porcelain")
    rows = []
    current = {}
    for line in out.splitlines():
        if line.startswith("worktree "):
            if current:
                rows.append(current)
            current = {"path": line[len("worktree "):]}
        elif line.startswith("branch "):
            current["branch"] = line[len("branch "):]
        elif line == "bare":
            current["bare"] = True
    if current:
        rows.append(current)
    for row in rows:
        row["exists"] = Path(row["path"]).exists()
    return rows


@functools.lru_cache(maxsize=1)
def _claude_projects():
    """Read the harness memory directory once, not once per repo."""
    claude = Path.home() / ".claude" / "projects"
    if not claude.is_dir():
        return ()
    return tuple(str(entry) for entry in claude.iterdir())


def path_dependents(repo):
    """Things keyed to this repo's absolute path. Moving it breaks them."""
    key = str(Path(repo).resolve()).replace("/", "-")
    dependents = []

    for where in _claude_projects():
        if Path(where).name.startswith(key):
            dependents.append({"what": "claude project memory", "where": where})

    for row in worktrees(repo):
        if Path(row["path"]).resolve() != Path(repo).resolve() and row.get("exists"):
            dependents.append({"what": "worktree", "where": row["path"]})

    return dependents


def markers(repo):
    return [name for name in MARKERS if (Path(repo) / name).exists()]


def harnesses(repo):
    return [name for name in HARNESS_DIRS if (Path(repo) / name).exists()]


def facts(repo, sizes=False):
    """Facts about one repository. No adjectives.

    Walking the tree is off by default: it costs seconds per repo and the number
    is the least useful fact here. Pass sizes=True when it is actually wanted.
    """
    repo = Path(repo).resolve()
    size, files, _ = _size(repo) if sizes else (0, 0, False)
    last = _git(repo, "log", "-1", "--format=%cI")
    dirty = _git(repo, "status", "--porcelain")
    ahead = _git(repo, "rev-list", "--count", "@{upstream}..HEAD") if _git(repo, "rev-parse", "--abbrev-ref", "@{upstream}") else ""
    behind = _git(repo, "rev-list", "--count", "HEAD..@{upstream}") if _git(repo, "rev-parse", "--abbrev-ref", "@{upstream}") else ""
    return {
        "path": str(repo),
        "name": repo.name,
        "branch": _git(repo, "rev-parse", "--abbrev-ref", "HEAD"),
        "remote": _git(repo, "config", "--get", "remote.origin.url"),
        "last_commit": last,
        "dirty_files": len(dirty.splitlines()),
        "ahead": int(ahead) if ahead.isdigit() else 0,
        "behind": int(behind) if behind.isdigit() else 0,
        "bytes": size,
        "files": files,
        "markers": markers(repo),
        "harnesses": harnesses(repo),
        "worktrees": worktrees(repo),
        "dependents": path_dependents(repo),
    }


def duplicates(repos):
    """Repos sharing a remote URL. Reported as a group; the agent decides what it means."""
    by_remote = {}
    for item in repos:
        remote = item.get("remote") or ""
        if not remote:
            continue
        by_remote.setdefault(remote, []).append(item["path"])
    return [{"remote": remote, "paths": paths} for remote, paths in by_remote.items() if len(paths) > 1]


def junk(root, max_depth=5):
    """Scratch directories that sessions leave behind, with their size.

    Bounded on purpose: an unbounded walk over a developer's whole home visits
    tens of gigabytes of filenames to find a few hundred megabytes of scratch.
    """
    root = Path(root).expanduser().resolve()
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        if len(here.relative_to(root).parts) >= max_depth:
            dirnames[:] = []
            continue
        if here.name in (".agent-tmp", ".digidev"):
            size, files, truncated = _size(here)
            found.append(
                {"path": str(here), "bytes": size, "files": files, "truncated": truncated}
            )
            dirnames[:] = []
            continue
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
    return sorted(found, key=lambda item: -item["bytes"])


def survey(root, sizes=False):
    root = Path(root).expanduser().resolve()
    repos = [facts(path, sizes=sizes) for path in find_repos(root)]
    orphans = [
        {"repo": repo["path"], "worktree": wt["path"], "branch": wt.get("branch", "")}
        for repo in repos
        for wt in repo["worktrees"]
        if not wt["exists"]
    ]
    return {
        "root": str(root),
        "repos": repos,
        "duplicates": duplicates(repos),
        "orphan_worktrees": orphans,
        "scratch": junk(root),
        "totals": {
            "repos": len(repos),
            "dirty": sum(1 for r in repos if r["dirty_files"]),
            "no_remote": sum(1 for r in repos if not r["remote"]),
            "bytes": sum(r["bytes"] for r in repos),
            "scratch_bytes": sum(j["bytes"] for j in junk(root)),
        },
    }


def to_json(data):
    return json.dumps(data, indent=2, sort_keys=True)
