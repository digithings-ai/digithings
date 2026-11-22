"""R0 export membership declaration (leaf 2 of #123).

Declares which wheels, npm packages and files participate in the R0 export and
fails on drift via ``check_members``.
"""

from __future__ import annotations

import json
import subprocess
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "WheelMember",
    "NpmMember",
    "FileMember",
    "Members",
    "load_members",
    "check_members",
]


@dataclass(frozen=True)
class WheelMember:
    name: str
    version: str
    extras: tuple[str, ...]
    path: str


@dataclass(frozen=True)
class NpmMember:
    name: str
    version: str
    workspace: str
    reason: str


_FILE_ROLES = frozenset({"app-source", "config", "library-seeds"})


@dataclass(frozen=True)
class FileMember:
    id: str
    role: str
    source: str


@dataclass(frozen=True)
class Members:
    wheels: tuple[WheelMember, ...]
    npm: tuple[NpmMember, ...]
    files: tuple[FileMember, ...]


def _as_tuple_str(v: Any) -> tuple[str, ...]:
    return tuple(str(x) for x in (v or []))


def load_members(path: Path) -> Members:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    wheels = tuple(
        WheelMember(
            name=w["name"],
            version=w["version"],
            extras=_as_tuple_str(w.get("extras", [])),
            path=w["path"],
        )
        for w in data.get("wheels", [])
    )
    npm = tuple(
        NpmMember(
            name=n["name"],
            version=n["version"],
            workspace=n["workspace"],
            reason=n["reason"],
        )
        for n in data.get("npm", [])
    )
    files = tuple(
        FileMember(
            id=f["id"],
            role=f["role"],
            source=f["source"],
        )
        for f in data.get("files", [])
    )
    return Members(wheels=wheels, npm=npm, files=files)


def _tracked_files(repo_root: Path) -> set[str] | None:
    """Return tracked paths, or None when git cannot supply the listing."""
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_root), "ls-files"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return {line for line in out.splitlines() if line}


def _workspace_packages(repo_root: Path) -> set[str]:
    pkgs: set[str] = set()
    for pj in repo_root.rglob("package.json"):
        if "node_modules" in pj.parts:
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        name = data.get("name")
        if isinstance(name, str):
            pkgs.add(name)
    return pkgs


def _npm_deps(repo_root: Path, rel: str) -> dict[str, str]:
    pj = repo_root / rel / "package.json"
    if not pj.is_file():
        pj = repo_root / rel
        if pj.is_file() and pj.name == "package.json":
            pass
        else:
            # maybe rel points at package.json itself
            if not pj.is_file():
                return {}
    try:
        data = json.loads(pj.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    deps: dict[str, str] = {}
    for section in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        for k, v in (data.get(section) or {}).items():
            deps[k] = v
    return deps


def check_members(repo_root: Path, members: Members) -> list[str]:
    repo_root = Path(repo_root)
    errors: list[str] = []

    # Wheels
    for w in members.wheels:
        pp = repo_root / w.path / "pyproject.toml"
        try:
            data = tomllib.loads(pp.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            errors.append(f"missing_pyproject:{w.path}")
            continue
        project = data.get("project", {})
        if project.get("name") != w.name:
            errors.append(f"name_mismatch:{w.path}")
        if str(project.get("version")) != w.version:
            errors.append(f"version_mismatch:{w.path}")
        opt = project.get("optional-dependencies", {}) or {}
        for extra in w.extras:
            if extra not in opt:
                errors.append(f"unknown_extra:{w.name}:{extra}")
        # note: we don't require extras subset? yes unknown_extra handles

    # Npm members
    workspace_pkgs = _workspace_packages(repo_root)
    for n in members.npm:
        if n.name not in workspace_pkgs:
            errors.append(f"unknown_workspace:{n.name}")
        # find package.json
        ws_path = n.workspace
        pj_path = repo_root / ws_path
        if pj_path.is_dir():
            pj_path = pj_path / "package.json"
        try:
            data = json.loads(pj_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            errors.append(f"missing_package_json:{n.workspace}")
            continue
        if data.get("name") != n.name:
            errors.append(f"npm_name_mismatch:{n.workspace}")
        if str(data.get("version")) != n.version:
            errors.append(f"npm_version_mismatch:{n.workspace}")

    # Files. An unknown role is an invalid declaration even when the path exists.
    # A missing git listing is not an empty tree: that would let a declaration
    # with no file members look consistent when tracking cannot be proved.
    tracked = _tracked_files(repo_root)
    if tracked is None:
        errors.append("git_unavailable")
    for f in members.files:
        if f.role not in _FILE_ROLES:
            errors.append(f"invalid_role:{f.id}:{f.role}")
        src = f.source
        full = repo_root / src
        if not full.exists():
            errors.append(f"missing_file:{src}")
            continue
        if tracked is None:
            continue
        is_tracked = src in tracked or any(
            t == src or t.startswith(src.rstrip("/") + "/") for t in tracked
        )
        if not is_tracked:
            errors.append(f"untracked_file:{src}")

    # Closure: transitive @digithings-ai/* or @digiquant-io/* workspace deps
    member_names = {n.name for n in members.npm}
    # seed closure sources: apps/digichat + public members
    seeds: list[str] = ["apps/digichat"]
    for n in members.npm:
        seeds.append(n.workspace)
    # collect required workspace deps
    required: set[str] = set()
    visited: set[str] = set()
    # We need to map workspace dir -> package name; build map
    ws_dir_to_name: dict[str, str] = {}
    for pj in repo_root.rglob("package.json"):
        if "node_modules" in pj.parts:
            continue
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        name = data.get("name")
        if isinstance(name, str):
            ws_dir_to_name[str(pj.parent.relative_to(repo_root))] = name

    name_to_wsdir: dict[str, str] = {v: k for k, v in ws_dir_to_name.items()}

    def collect(rel_dir: str) -> None:
        # rel_dir may be a directory or package.json path
        p = repo_root / rel_dir
        if p.is_file():
            base = p.parent
            rel = str(base.relative_to(repo_root)) if base != repo_root else "."
        else:
            rel = rel_dir
        deps = _npm_deps(repo_root, rel)
        for dep_name, _ver in deps.items():
            if dep_name.startswith("@digithings-ai/") or dep_name.startswith("@digiquant-io/"):
                required.add(dep_name)
                # recurse if workspace package present
                if dep_name in name_to_wsdir and dep_name not in visited:
                    visited.add(dep_name)
                    collect(name_to_wsdir[dep_name])

    for seed in seeds:
        collect(seed)
    # Also mark visited seeds? collect handles recursion

    for req in required:
        if req not in member_names:
            errors.append(f"closure_gap:{req}")

    return errors
