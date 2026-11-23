"""Decide which paths an automation may write, and write only those.

The contract, in the order the decision is made:

  1. The target is resolved (relative targets against the injected root), so a
     symlink or a `..` segment is judged by where it actually lands.
  2. Root containment is decided first. A path outside the root is refused
     before any prefix is consulted, so a matching directory name in another
     tree never sanctions a write. The root must resolve to an existing
     directory; a missing or unresolvable root sanctions nothing.
  3. The resolved path must sit under one of the injected prefix directories.
     A prefix that is absolute, that climbs out with `..`, or that does not
     resolve to an existing directory is discarded; one that resolves outside
     the root sanctions nothing. A prefix equal to the root (for example `"."`)
     sanctions the root's own files.
  4. An empty or missing prefix list refuses everything. A configuration
     mistake fails closed rather than granting the whole root.

`check` is pure: it reads the filesystem to resolve paths and writes nothing.
`Writer` is the only path to disk. It asks `check` first and returns the
refusal without calling the injected atomic write, so a refused write leaves
the target byte-identical. The default atomic write is `actions._atomic`
(temp file, fsync, one `os.replace`), and a caller may inject its own with the
same signature.

Results are stable dicts: `check` returns `{allowed, path, reason}` and a
`Writer` call returns `{written, path, reason}`. No fact about a particular
workspace, organisation or credential lives here; the root, the prefixes and
the atomic write are all injected.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

import actions

ALLOWED = "inside the root and under a sanctioned prefix"
WRITTEN = "written"
OUTSIDE_ROOT = "outside the sanctioned root"
NOT_UNDER_PREFIX = "not under a sanctioned prefix"
NO_PREFIXES = "no sanctioned prefix is configured"
UNRESOLVED = "the path cannot be resolved"

CONFIG_KEY = "sanctioned_writes"


@dataclass(frozen=True)
class WritePolicy:
    """The two injected facts the predicate needs: a root and its prefixes."""

    root: Path
    prefixes: tuple[Path, ...] = ()


def _usable_prefixes(values: object) -> tuple[Path, ...]:
    """Keep relative prefixes only; an absolute or `..` entry is dropped."""
    if not isinstance(values, (list, tuple)):
        return ()
    found = []
    for item in values:
        if not isinstance(item, str) or not item.strip():
            continue
        rel = Path(item)
        if rel.is_absolute() or ".." in rel.parts:
            continue
        found.append(rel)
    return tuple(dict.fromkeys(found))


def policy_from_config(root, config: Mapping, key: str = CONFIG_KEY) -> WritePolicy:
    """Build a policy from an injected mapping; a missing key means no prefixes."""
    return WritePolicy(root=Path(root), prefixes=_usable_prefixes(config.get(key)))


def _resolve(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def _verdict(allowed: bool, path: str, reason: str) -> dict:
    return {"allowed": allowed, "path": path, "reason": reason}


def check(target, policy: WritePolicy) -> dict:
    """Is `target` sanctioned? Returns `{allowed, path, reason}`; writes nothing."""
    base = _resolve(Path(policy.root))
    if base is None or not base.is_dir():
        return _verdict(False, str(target), UNRESOLVED)

    path = Path(target)
    if not path.is_absolute():
        path = base / path
    resolved = _resolve(path)
    if resolved is None:
        return _verdict(False, str(path), UNRESOLVED)

    if resolved != base and base not in resolved.parents:
        return _verdict(False, str(resolved), OUTSIDE_ROOT)

    if not policy.prefixes:
        return _verdict(False, str(resolved), NO_PREFIXES)

    for rel in policy.prefixes:
        directory = _resolve(base / rel)
        if directory is None or not directory.is_dir():
            continue
        if directory != base and base not in directory.parents:
            continue
        if directory == resolved or directory in resolved.parents:
            return _verdict(True, str(resolved), ALLOWED)

    return _verdict(False, str(resolved), NOT_UNDER_PREFIX)


class Writer:
    """The only path to disk: predicate first, atomic write second."""

    def __init__(self, policy: WritePolicy, atomic: Callable | None = None):
        self.policy = policy
        self.atomic = atomic or actions._atomic

    def __call__(self, target, data) -> dict:
        verdict = check(target, self.policy)
        if not verdict["allowed"]:
            return {"written": False, "path": verdict["path"], "reason": verdict["reason"]}

        path = Path(verdict["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        mode = path.stat().st_mode & 0o777 if path.exists() else None
        payload = data if isinstance(data, bytes) else str(data).encode("utf-8")
        self.atomic(path, payload, mode=mode)
        return {"written": True, "path": str(path), "reason": WRITTEN}


def sanctioned_writer(policy: WritePolicy, atomic: Callable | None = None) -> Writer:
    """A writer bound to `policy`, mirroring the other guarded writers."""
    return Writer(policy, atomic=atomic)
