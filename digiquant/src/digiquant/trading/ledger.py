"""Append-only ledger for candidates, suggestions and outcomes.

Same key + same content hash is a no-op; same key + a different hash raises
``LedgerConflict``. There is no update and no delete on the interface, so a
correction is a new record rather than a rewrite (the forecast-registry rule).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Protocol

from .contracts import ContentAddressed


class LedgerConflict(RuntimeError):
    """The same key was written with a different payload."""


class Store(Protocol):
    def get(self, key: str) -> dict[str, Any] | None: ...
    def write(self, key: str, record: dict[str, Any]) -> None: ...
    def all(self) -> dict[str, dict[str, Any]]: ...


class InMemoryStore:
    def __init__(self) -> None:
        self._rows: dict[str, dict[str, Any]] = {}

    def get(self, key: str) -> dict[str, Any] | None:
        return self._rows.get(key)

    def write(self, key: str, record: dict[str, Any]) -> None:
        if key in self._rows:
            raise LedgerConflict(f"{key} already exists; the ledger is append-only")
        self._rows[key] = record

    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self._rows)


class JsonFileLedger:
    """One JSON object per line. Loaded on open, appended on write, never rewritten."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._rows: dict[str, dict[str, Any]] = {}
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                record = json.loads(line)
                seen = self._rows.get(record["key"])
                if seen is not None and seen.get("content_hash") != record.get("content_hash"):
                    raise LedgerConflict(
                        f"{record['key']} appears twice with different content hashes; "
                        "the file is not append-only"
                    )
                self._rows[record["key"]] = record

    def get(self, key: str) -> dict[str, Any] | None:
        return self._rows.get(key)

    def write(self, key: str, record: dict[str, Any]) -> None:
        if key in self._rows:
            raise LedgerConflict(f"{key} already exists; the ledger is append-only")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
        self._rows[key] = record

    def all(self) -> dict[str, dict[str, Any]]:
        return dict(self._rows)


_KINDS = {
    "SetupCandidate": "candidate",
    "TradeSuggestion": "suggestion",
    "SuggestionOutcome": "outcome",
}


class Ledger:
    """The only write surface: ``record`` something, or get it back."""

    def __init__(self, store: Store | None = None) -> None:
        self._store: Store = store if store is not None else InMemoryStore()

    def record(self, item: ContentAddressed) -> Literal["written", "noop"]:
        kind = _KINDS[type(item).__name__]
        item_id = getattr(item, f"{kind}_id")
        key = f"{kind}:{item_id}"
        payload = item.model_dump()
        digest = item.content_hash

        existing = self._store.get(key)
        if existing is None:
            self._store.write(
                key,
                {
                    "key": key,
                    "kind": kind,
                    "id": item_id,
                    "content_hash": digest,
                    "payload": payload,
                },
            )
            return "written"
        if existing.get("content_hash") == digest:
            return "noop"
        raise LedgerConflict(
            f"{key} already exists with content_hash {existing.get('content_hash')}; "
            f"refusing {digest}"
        )

    def entries(self, kind: str) -> list[dict[str, Any]]:
        return [row for row in self._store.all().values() if row.get("kind") == kind]

    def get(self, kind: str, item_id: str) -> dict[str, Any] | None:
        return self._store.get(f"{kind}:{item_id}")
