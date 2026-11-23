"""Author-family provenance for a repository's commits and pull requests.

A commit is stamped with the family that produced it (a harness maps to one
family). A pull request row joins the families of its commits. Nothing here
invents a family: it stores and looks up what callers record, and ``detect``
only reports what an adapter or the environment answers.

The store is a single JSON file at an injected path. Reads are tolerant of a
missing file; writes are atomic and private.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

PROVENANCE_ERROR = "no author family for {name}#{number}"

DEFAULT_FAMILIES: frozenset[str] = frozenset(
    {"antigravity", "claude", "codex", "cursor", "grok", "opencode"}
)


def normalise_family(
    value: object, families: frozenset[str] | set[str] | None = None
) -> str | None:
    """Normalise a family (strip + lowercase) and optionally validate it.

    Every entry point uses this, so ``Claude``, ``CLAUDE`` and ``claude`` are
    one family whether the value came from an adapter, the environment or a
    direct call. An unrecognised value yields ``None``.
    """
    if not isinstance(value, str):
        return None
    candidate = value.strip().lower()
    if not candidate:
        return None
    if families is not None and candidate not in families:
        return None
    return candidate


class ProvenanceError(Exception):
    """Raised when a provenance lookup cannot be satisfied."""


@dataclass(frozen=True)
class ProvenanceConfig:
    """Configuration for one provenance store."""

    path: Path
    families: frozenset[str] = DEFAULT_FAMILIES
    thread: str | None = None


class FamilyStore:
    """A small JSON store keyed by commit slot and pull-request row."""

    def __init__(self, config: ProvenanceConfig) -> None:
        self.config = config

    def load(self) -> dict:
        """Return the stored mapping, or ``{}`` when the file is absent.

        A present file that does not contain a JSON object raises ``ValueError``.
        """
        path = self.config.path
        if not path.exists():
            return {}
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(
                "provenance store must contain a JSON object, "
                f"got {type(data).__name__}"
            )
        return data

    def save(self, data: dict) -> None:
        """Atomically write ``data`` to the configured path with mode 0o600."""
        path = self.config.path
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(path) + ".tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)

    def slot_key(self, name: str, sha: str) -> str:
        """Key for one commit slot."""
        return f"{name}@{sha.lower()}"

    def row_key(self, name: str, number: Any) -> str:
        """Key for one pull-request row."""
        return f"{name}#{int(number)}"

    def slot(self, name: str, sha: str) -> dict | None:
        """Return the stored slot for a commit, or ``None`` when absent."""
        data = self.load()
        value = data.get(self.slot_key(name, sha))
        if not isinstance(value, dict):
            return None
        return dict(value)

    def record_family(
        self,
        name: str,
        sha: str,
        family: str,
        source: str,
        branch: str | None = None,
    ) -> dict:
        """Record ``family`` for one commit slot.

        An unknown family is refused. A slot that already carries a different
        family is a conflict and is refused. Re-recording the same family is
        idempotent and refreshes source, branch and thread.
        """
        raw = family
        family = normalise_family(family, self.config.families)
        if family is None:
            raise ValueError(
                f"unknown family {raw!r}; "
                f"allowed families: {sorted(self.config.families)}"
            )
        key = self.slot_key(name, sha)
        data = self.load()
        existing = data.get(key)
        if isinstance(existing, dict):
            previous = existing.get("family")
            if previous is not None and previous != family:
                raise ValueError(
                    f"conflicting family for {key}: {previous!r} vs {family!r}"
                )
        row = {
            "family": family,
            "head": sha,
            "source": source,
            "thread": self.config.thread,
            "branch": branch,
        }
        data[key] = row
        self.save(data)
        return dict(row)

    def attach_pull(
        self,
        name: str,
        number: Any,
        owner: str,
        head: str,
        commits: dict[str, str],
        *,
        families: str | None = None,
    ) -> dict:
        """Write or merge a pull-request row.

        The row carries the owner, the head, the joined family string, the sorted
        family list, and the per-commit family map. A row already owned by a
        different non-empty owner is never silently re-tagged: it raises. An
        ownerless row is taken over and the return value marks ``retagged``.
        """
        key = self.row_key(name, number)
        data = self.load()
        existing = data.get(key)
        prev_owner = ""
        if isinstance(existing, dict):
            prev_owner = existing.get("owner") or ""
        new_owner = owner or ""
        if prev_owner and new_owner and prev_owner != new_owner:
            raise ValueError(
                f"row {key} belongs to {prev_owner}, not {new_owner}"
            )
        retagged = (
            (not prev_owner)
            and isinstance(existing, dict)
            and bool(existing)
            and bool(new_owner)
        )

        merged: dict[str, str] = {}
        if isinstance(existing, dict) and isinstance(existing.get("commits"), dict):
            merged.update(existing["commits"])
        if isinstance(commits, dict):
            merged.update(commits)

        family_set: set[str] = set()
        for value in merged.values():
            if isinstance(value, str) and value:
                family_set.add(value)
        if families:
            for part in str(families).split(","):
                part = part.strip()
                if part:
                    family_set.add(part)
        family_list = sorted(family_set)

        final_owner = new_owner if new_owner else (prev_owner or "")
        row: dict[str, Any] = {
            "owner": final_owner,
            "head": head,
            "family": ",".join(family_list),
            "families": family_list,
            "commits": merged,
        }
        data[key] = row
        self.save(data)

        result = dict(row)
        result["retagged"] = retagged
        return result

    def lookup(self, name: str, number: Any, head: str | None = None) -> dict:
        """Return the row for ``name#number``.

        Raises ``ProvenanceError`` when the row is absent, or when a supplied
        head differs from the stored one.
        """
        try:
            number_key = int(number)
        except (TypeError, ValueError):
            raise ProvenanceError(
                PROVENANCE_ERROR.format(name=name, number=number)
            ) from None
        key = self.row_key(name, number_key)
        data = self.load()
        row = data.get(key)
        if not isinstance(row, dict):
            raise ProvenanceError(
                PROVENANCE_ERROR.format(name=name, number=number_key)
            )
        if head is not None and row.get("head") != head:
            raise ProvenanceError(
                f"row is for head {row.get('head')}, not {head}"
            )
        return dict(row)

    def detect(
        self,
        repo: str | Path,
        env: dict | None = None,
        adapters: tuple[Callable[[Any, Any], str | None], ...] = (),
    ) -> str | None:
        """Return a family from adapters, then the environment, or ``None``.

        Caller-supplied adapters run first. The built-in environment adapter
        reads ``DIGIDEV_AUTHOR_FAMILY`` and keeps it only when it is a known
        family. No git or filesystem access is performed.
        """
        if env is None:
            env = os.environ
        for adapter in adapters:
            try:
                result = adapter(repo, env)
            except Exception:
                result = None
            candidate = normalise_family(result, self.config.families)
            if candidate is not None:
                return candidate
        getter = getattr(env, "get", None)
        value = getter("DIGIDEV_AUTHOR_FAMILY") if callable(getter) else None
        return normalise_family(value, self.config.families)