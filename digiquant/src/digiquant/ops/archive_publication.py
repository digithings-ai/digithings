"""Safe object publication for the shared D1 archive.

Claims and registry rows move through the injected executor. Object bytes stay
on the injected store. A cross-store transaction is never claimed: the object
is verified before the registry insert, and the source NULL is a later commit.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from digiquant.dashboard.tenancy import resolved_workspace_id
from digiquant.data.store.d1_codecs import encode_column
from digiquant.data.store.d1_executor import BoundStatement
from digiquant.data.store.d1_executor import _preflight as _sql_preflight
from digiquant.ops.checkpoint_archive import (
    BLOB_KEY_COLUMNS,
    BLOB_TABLES,
    STABLE_ORDER_BY_TABLE,
    ArchiveEntry,
    ArchiveManifest,
    ArchiveVerifyError,
    _check_segments,
    _is_missing_object_error,
    _now_iso,
    _payload_bytes,
    _row_filters,
    _row_version,
    blob_key,
    compress_payload,
    document_key,
    parse_postgrest_bytea,
)

_PAGE = 500
# Package cap from the port contract, not a platform maximum. Raw bytes are
# measured before compression: a tiny zstd body can still hide an oversized
# source. The cleanup CAS is preflighted with the executor's 1 MiB request cap
# before any claim or PUT, because that statement binds the live payload.
_RAW_OBJECT_CAP = 16 * 1024 * 1024
_IDENTITY_FIELDS = {
    "documents": ("workspace_id", "document_key", "date"),
    "checkpoints": ("thread_id", "checkpoint_ns", "checkpoint_id"),
    "checkpoint_blobs": ("thread_id", "checkpoint_ns", "channel", "version"),
    "checkpoint_writes": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
}
_CHECKPOINT_TABLES = frozenset({"checkpoints", "checkpoint_blobs", "checkpoint_writes"})

# INSERT…SELECT so a losing racer inserts zero rows. A plain INSERT would abort
# inside the claim trigger and hide which identity won.
_RESERVE = """
INSERT INTO "archive_key_claims" (
    "r2_key", "workspace_id", "source_table", "source_key", "sha256", "size", "state"
)
SELECT ?, ?, ?, ?, ?, ?, 'pending'
WHERE NOT EXISTS (SELECT 1 FROM "archive_key_claims" WHERE "r2_key" = ?)
AND NOT EXISTS (
    SELECT 1 FROM "archive_objects"
    WHERE "r2_key" = ?
      AND (
          "source_table" IS NOT ?
          OR "source_key" IS NOT ?
          OR "sha256" IS NOT ?
          OR "size" IS NOT ?
      )
)
RETURNING "r2_key"
""".strip()

_VERIFY = """
UPDATE "archive_key_claims"
SET "state" = 'verified'
WHERE "r2_key" = ?
  AND "workspace_id" = ?
  AND "source_table" = ?
  AND "source_key" = ?
  AND "sha256" = ?
  AND "size" = ?
  AND "state" = 'pending'
RETURNING "r2_key"
""".strip()

_NULL_BLOB = """
UPDATE "checkpoint_blobs"
SET "blob" = NULL
WHERE "thread_id" IS NOT DISTINCT FROM ?
  AND "checkpoint_ns" IS NOT DISTINCT FROM ?
  AND "channel" IS NOT DISTINCT FROM ?
  AND "version" IS NOT DISTINCT FROM ?
  AND "type" IS NOT DISTINCT FROM ?
  AND "blob" IS NOT DISTINCT FROM ?
  AND EXISTS (
      SELECT 1 FROM "checkpoint_thread_owners"
      WHERE "thread_id" = "checkpoint_blobs"."thread_id"
        AND "workspace_id" = ?
  )
RETURNING "thread_id"
""".strip()

_NULL_WRITES = """
UPDATE "checkpoint_writes"
SET "blob" = NULL
WHERE "thread_id" IS NOT DISTINCT FROM ?
  AND "checkpoint_ns" IS NOT DISTINCT FROM ?
  AND "checkpoint_id" IS NOT DISTINCT FROM ?
  AND "task_id" IS NOT DISTINCT FROM ?
  AND "idx" IS NOT DISTINCT FROM ?
  AND "channel" IS NOT DISTINCT FROM ?
  AND "type" IS NOT DISTINCT FROM ?
  AND "blob" IS NOT DISTINCT FROM ?
  AND EXISTS (
      SELECT 1 FROM "checkpoint_thread_owners"
      WHERE "thread_id" = "checkpoint_writes"."thread_id"
        AND "workspace_id" = ?
  )
RETURNING "thread_id"
""".strip()

_NULL_DOCUMENT = """
UPDATE "documents"
SET "payload" = NULL
WHERE "id" IS NOT DISTINCT FROM ?
  AND "workspace_id" IS NOT DISTINCT FROM ?
  AND "document_key" IS NOT DISTINCT FROM ?
  AND "date" IS NOT DISTINCT FROM ?
  AND "doc_type" IS NOT DISTINCT FROM ?
  AND "payload" IS NOT DISTINCT FROM ?
RETURNING "id"
""".strip()


class ArchiveConflictError(RuntimeError):
    """The helper key is already bound to a different identity or digest."""


class ConcurrentChangeError(RuntimeError):
    """The live source row changed before its payload could be cleared."""


@dataclass(frozen=True)
class PreparedObject:
    """Verified object identity. The registry pointer is a separate statement."""

    source_table: str
    source_key: str
    key: str
    sha256: str
    size: int


@dataclass(frozen=True)
class _Candidate:
    table: str
    key: str
    canonical: str
    identity: dict[str, Any]
    payload: bytes
    row: dict[str, Any]


class ObjectPublisher:
    """Reserve, upload, and verify one historical object key."""

    def __init__(self, executor: Any, store: Any, *, workspace_id: str) -> None:
        self._executor = executor
        self.store = store
        self.workspace_id = str(resolved_workspace_id(workspace_id))

    def prepare(
        self,
        source_table: str,
        source_key: dict[str, Any],
        key: str,
        payload: bytes,
    ) -> PreparedObject | None:
        """Return the verified object, or None for an ordinary pending-write replay.

        None is only for ``checkpoint_writes`` with ``idx >= 0`` when that full
        source identity already has a claim or registry row and the new bytes
        differ. The existing object is left in place.
        """
        _check_segments(key, what="object key", allow_partial_tail=False)
        if type(payload) is not bytes:
            raise ArchiveConflictError("conflict")
        if len(payload) > _RAW_OBJECT_CAP:
            raise ValueError("archival payload limit")
        identity, canonical = _canonical(source_table, source_key)
        self._authority(source_table, identity)
        stored = compress_payload(payload)
        digest = hashlib.sha256(stored).hexdigest()
        size = len(stored)
        decision, claim = self._gate(key, source_table, canonical, digest, size, identity)
        if decision == "replay":
            return None
        if claim is None:
            if self._reserve(key, source_table, canonical, digest, size):
                state = "pending"
            else:
                decision, claim = self._gate(key, source_table, canonical, digest, size, identity)
                if decision == "replay":
                    return None
                if claim is None:
                    raise ArchiveConflictError("conflict")
                state = str(claim["state"])
        else:
            state = str(claim["state"])
        self._verify(key, stored, digest, upload=state == "pending")
        self._mark_verified(key, source_table, canonical, digest, size)
        return PreparedObject(
            source_table=source_table,
            source_key=canonical,
            key=key,
            sha256=digest,
            size=size,
        )

    def pointer_statement(self, prepared: PreparedObject) -> BoundStatement:
        """Registry insert for the final batch. The owner column is the workspace UUID."""
        return BoundStatement(
            'INSERT INTO "archive_objects" '
            '("source_table", "source_key", "r2_key", "sha256", "size", "owner") '
            'VALUES (?, ?, ?, ?, ?, ?) RETURNING "r2_key"',
            (
                prepared.source_table,
                prepared.source_key,
                prepared.key,
                prepared.sha256,
                prepared.size,
                self.workspace_id,
            ),
        )

    def _authority(self, table: str, identity: dict[str, Any]) -> None:
        if table == "documents":
            if identity["workspace_id"] != self.workspace_id:
                raise ArchiveConflictError("conflict")
            return
        if table not in _CHECKPOINT_TABLES:
            raise ArchiveConflictError("conflict")
        rows = self._executor.execute(
            'SELECT "workspace_id" FROM "checkpoint_thread_owners" WHERE "thread_id" = ?',
            (identity["thread_id"],),
        )
        if not rows:
            raise ArchiveConflictError("unowned thread")
        if str(rows[0]["workspace_id"]) != self.workspace_id:
            raise ArchiveConflictError("conflict")

    def _gate(
        self,
        key: str,
        table: str,
        canonical: str,
        digest: str,
        size: int,
        identity: dict[str, Any],
    ) -> tuple[str, dict[str, Any] | None]:
        claim, pointer = self._records(key)
        if claim is not None and not _same_claim(claim, table, canonical, self.workspace_id):
            raise ArchiveConflictError("conflict")
        if pointer is not None and not _same_pointer(pointer, table, canonical):
            raise ArchiveConflictError("conflict")
        differs = _digest_differs(claim, digest, size) or _digest_differs(pointer, digest, size)
        if differs:
            if _ordinary_replay(table, identity):
                return "replay", claim
            raise ArchiveConflictError("conflict")
        return "ok", claim

    def _records(self, key: str) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        claims = self._executor.execute(
            'SELECT "r2_key", "workspace_id", "source_table", "source_key", "sha256", "size", '
            '"state" FROM "archive_key_claims" WHERE "r2_key" = ?',
            (key,),
        )
        pointers = self._executor.execute(
            'SELECT "source_table", "source_key", "r2_key", "sha256", "size", "owner" '
            'FROM "archive_objects" WHERE "r2_key" = ?',
            (key,),
        )
        return (claims[0] if claims else None, pointers[0] if pointers else None)

    def _reserve(self, key: str, table: str, canonical: str, digest: str, size: int) -> bool:
        rows = self._executor.execute(
            _RESERVE,
            (
                key,
                self.workspace_id,
                table,
                canonical,
                digest,
                size,
                key,
                key,
                table,
                canonical,
                digest,
                size,
            ),
        )
        return len(rows) == 1

    def _verify(self, key: str, stored: bytes, digest: str, *, upload: bool) -> None:
        current = _read_object(self.store, key)
        if current is None:
            if not upload:
                raise ArchiveVerifyError(f"read-back mismatch for {key}")
            self.store.put(key, stored)
            current = _read_object(self.store, key)
        if current is None or hashlib.sha256(current).hexdigest() != digest:
            raise ArchiveVerifyError(f"read-back mismatch for {key}")

    def _mark_verified(self, key: str, table: str, canonical: str, digest: str, size: int) -> None:
        rows = self._executor.execute(
            _VERIFY,
            (key, self.workspace_id, table, canonical, digest, size),
        )
        if rows:
            return
        current = self._executor.execute(
            'SELECT "workspace_id", "source_table", "source_key", "sha256", "size", "state" '
            'FROM "archive_key_claims" WHERE "r2_key" = ?',
            (key,),
        )
        if current and _same_claim(current[0], table, canonical, self.workspace_id):
            row = current[0]
            if row["state"] == "verified" and row["sha256"] == digest and int(row["size"]) == size:
                return
        raise ArchiveConflictError("conflict")


def archive_thread_guarded(
    client: Any,
    store: Any,
    thread_id: str,
    owner: str = "house",
    payload_reader: Any = None,
) -> ArchiveManifest:
    """Archive one thread through the publisher. ``owner`` is not authority."""
    _ = owner
    publisher = _publisher(client, store)
    owner_id = _owner_workspace(publisher, thread_id)
    if owner_id is None:
        if _thread_has_rows(publisher, thread_id):
            raise ArchiveConflictError("unowned thread")
        return ArchiveManifest(thread_id=thread_id, entries=(), archived_at=_now_iso())
    if owner_id != publisher.workspace_id:
        raise ArchiveConflictError("conflict")
    candidates: list[_Candidate] = []
    for table in BLOB_TABLES:
        for row in _thread_rows(client, table, thread_id, payload_reader):
            payload = parse_postgrest_bytea(row.get("blob"))
            if payload is None:
                continue
            key = blob_key(thread_id, table, str(row.get("channel")), _row_version(table, row))
            identity = {field: row.get(field) for field in _IDENTITY_FIELDS[table]}
            _identity, canonical = _canonical(table, identity)
            candidates.append(
                _Candidate(
                    table=table,
                    key=key,
                    canonical=canonical,
                    identity=identity,
                    payload=payload,
                    row=row,
                )
            )
    _preflight(publisher, candidates)
    entries: list[ArchiveEntry] = []
    for candidate in _dedupe(candidates):
        prepared = publisher.prepare(
            candidate.table, candidate.identity, candidate.key, candidate.payload
        )
        if prepared is None:
            continue
        # Pointer and source NULL are separate commits. A lost pointer ack must
        # leave the source live; the next call sees the pointer and finishes.
        _write_pointer(publisher, prepared)
        _clear_checkpoint(publisher, client, candidate, prepared)
        entries.append(
            ArchiveEntry(
                key=prepared.key,
                sha256=prepared.sha256,
                size=prepared.size,
                filters=tuple(_row_filters(candidate.table, candidate.row)),
            )
        )
    return ArchiveManifest(thread_id=thread_id, entries=tuple(entries), archived_at=_now_iso())


def archive_documents_guarded(
    client: Any,
    store: Any,
    workspace: str,
    owner: str = "house",
    payload_reader: Any = None,
) -> int:
    """Archive older document versions. ``owner`` is not authority."""
    _ = owner
    publisher = _publisher(client, store)
    if str(resolved_workspace_id(workspace)) != publisher.workspace_id:
        raise ArchiveConflictError("conflict")
    key_rows = _page(
        client,
        "documents",
        "workspace_id,document_key,date",
        (("workspace_id", publisher.workspace_id),),
    )
    groups: dict[str, list[dict[str, Any]]] = {}
    for key_row in key_rows:
        groups.setdefault(str(key_row.get("document_key")), []).append(key_row)
    candidates: list[_Candidate] = []
    for doc_key, versions in groups.items():
        versions.sort(key=lambda row: str(row.get("date")))
        for key_row in versions[:-1]:
            row = _load_document(client, key_row, payload_reader)
            if row.get("payload") is None:
                continue
            identity = {
                "workspace_id": publisher.workspace_id,
                "document_key": doc_key,
                "date": row.get("date"),
            }
            row = _with_document_id(publisher, row, identity)
            _identity, canonical = _canonical("documents", identity)
            candidates.append(
                _Candidate(
                    table="documents",
                    key=document_key(publisher.workspace_id, str(row.get("date")), doc_key),
                    canonical=canonical,
                    identity=identity,
                    payload=_payload_bytes(row["payload"]),
                    row=row,
                )
            )
    _preflight(publisher, candidates)
    archived = 0
    for candidate in _dedupe(candidates):
        prepared = publisher.prepare(
            "documents", candidate.identity, candidate.key, candidate.payload
        )
        if prepared is None:
            continue
        _write_pointer(publisher, prepared)
        _clear_document(publisher, candidate, prepared)
        archived += 1
    return archived


def _publisher(client: Any, store: Any) -> ObjectPublisher:
    publisher = getattr(client, "archive_publisher", None)
    if not isinstance(publisher, ObjectPublisher) or publisher.store is not store:
        raise ArchiveConflictError("conflict")
    return publisher


def _canonical(table: str, source_key: dict[str, Any]) -> tuple[dict[str, Any], str]:
    fields = _IDENTITY_FIELDS.get(table)
    if fields is None or type(source_key) is not dict:
        raise ArchiveConflictError("conflict")
    if any(field not in source_key for field in fields):
        raise ArchiveConflictError("conflict")
    identity: dict[str, Any] = {field: source_key[field] for field in fields}
    if table == "documents":
        identity["workspace_id"] = str(resolved_workspace_id(identity["workspace_id"]))
    if table == "checkpoint_writes" and type(identity["idx"]) is not int:
        raise ArchiveConflictError("conflict")
    encoded = encode_column("archive_key_claims", "source_key", identity)
    if type(encoded) is not str:
        raise ArchiveConflictError("conflict")
    return identity, encoded


def _ordinary_replay(table: str, identity: dict[str, Any]) -> bool:
    idx = identity.get("idx")
    return table == "checkpoint_writes" and type(idx) is int and idx >= 0


def _same_claim(row: dict[str, Any], table: str, canonical: str, workspace: str) -> bool:
    return (
        row.get("source_table") == table
        and row.get("source_key") == canonical
        and str(row.get("workspace_id")) == workspace
    )


def _same_pointer(row: dict[str, Any], table: str, canonical: str) -> bool:
    return row.get("source_table") == table and row.get("source_key") == canonical


def _digest_differs(row: dict[str, Any] | None, digest: str, size: int) -> bool:
    if row is None:
        return False
    return row.get("sha256") != digest or int(row["size"]) != size


def _read_object(store: Any, key: str) -> bytes | None:
    """Return the object, or None only when the key is absent.

    FileBackend raises ``FileNotFoundError`` and a dict store raises
    ``KeyError``. Production ``R2Backend.get`` raises boto3's ``ClientError``
    (``NoSuchKey`` / 404). Bucket, authorization, and network faults propagate.
    """
    try:
        data = store.get(key)
    except Exception as exc:
        if _is_missing_object_error(exc):
            return None
        raise
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ArchiveVerifyError(f"read-back mismatch for {key}")
    return bytes(data)


def _owner_workspace(publisher: ObjectPublisher, thread_id: str) -> str | None:
    rows = publisher._executor.execute(
        'SELECT "workspace_id" FROM "checkpoint_thread_owners" WHERE "thread_id" = ?',
        (thread_id,),
    )
    if len(rows) != 1:
        return None
    return str(rows[0]["workspace_id"])


def _thread_has_rows(publisher: ObjectPublisher, thread_id: str) -> bool:
    rows = publisher._executor.execute(
        'SELECT 1 AS ok FROM "checkpoint_blobs" WHERE "thread_id" = ? '
        'UNION ALL SELECT 1 FROM "checkpoint_writes" WHERE "thread_id" = ? LIMIT 1',
        (thread_id, thread_id),
    )
    return bool(rows)


def _page(
    client: Any,
    table: str,
    columns: str,
    filters: tuple[tuple[str, Any], ...],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    offset = 0
    while True:
        query = client.table(table).select(columns)
        for column, value in filters:
            query = query.eq(column, value)
        for column in STABLE_ORDER_BY_TABLE[table]:
            query = query.order(column)
        page = query.range(offset, offset + _PAGE - 1).execute().data or []
        rows.extend(page)
        if len(page) < _PAGE:
            return rows
        offset += _PAGE


def _thread_rows(
    client: Any, table: str, thread_id: str, payload_reader: Any
) -> list[dict[str, Any]]:
    key_cols = BLOB_KEY_COLUMNS[table]
    keys = _page(client, table, ",".join(key_cols), (("thread_id", thread_id),))
    rows: list[dict[str, Any]] = []
    for key in keys:
        if payload_reader is not None:
            rows.append(payload_reader.fetch_row(table, key))
            continue
        query = client.table(table).select("*")
        for column in key_cols:
            query = query.eq(column, key.get(column))
        matches = query.execute().data or []
        if len(matches) != 1:
            raise ArchiveVerifyError(
                f"expected 1 row for {table} {key}, found {len(matches)}; Supabase row kept"
            )
        rows.append(matches[0])
    return rows


def _load_document(client: Any, key_row: dict[str, Any], payload_reader: Any) -> dict[str, Any]:
    identity = {
        "workspace_id": key_row.get("workspace_id"),
        "document_key": key_row.get("document_key"),
        "date": key_row.get("date"),
    }
    if payload_reader is not None:
        return payload_reader.fetch_row("documents", identity)
    query = client.table("documents").select("workspace_id,document_key,date,doc_type,payload")
    for column, value in identity.items():
        query = query.eq(column, value)
    matches = query.execute().data or []
    if len(matches) != 1:
        raise ArchiveVerifyError(
            f"expected 1 row for documents {identity}, found {len(matches)}; Supabase row kept"
        )
    return matches[0]


def _preflight(publisher: ObjectPublisher, candidates: list[_Candidate]) -> None:
    """Reject the batch before any claim, PUT, pointer, or source change."""
    for candidate in candidates:
        _check_segments(candidate.key, what="object key", allow_partial_tail=False)
        if len(candidate.payload) > _RAW_OBJECT_CAP:
            raise ValueError("archival payload limit")
        _sql_preflight(
            (_source_statement(publisher, candidate),),
            single=True,
            operation="execute",
        )


def _dedupe(candidates: list[_Candidate]) -> list[_Candidate]:
    chosen: dict[str, _Candidate] = {}
    for candidate in candidates:
        prior = chosen.get(candidate.key)
        if prior is not None and prior.canonical != candidate.canonical:
            raise ArchiveConflictError("conflict")
        chosen.setdefault(candidate.key, candidate)
    return list(chosen.values())


def _write_pointer(publisher: ObjectPublisher, prepared: PreparedObject) -> None:
    existing = publisher._executor.execute(
        'SELECT "source_table", "source_key", "sha256", "size" FROM "archive_objects" '
        'WHERE "r2_key" = ?',
        (prepared.key,),
    )
    if existing:
        row = existing[0]
        if (
            row["source_table"] != prepared.source_table
            or row["source_key"] != prepared.source_key
            or row["sha256"] != prepared.sha256
            or int(row["size"]) != prepared.size
        ):
            raise ArchiveConflictError("conflict")
        return
    statement = publisher.pointer_statement(prepared)
    publisher._executor.execute(statement.sql, statement.params)


def _source_statement(publisher: ObjectPublisher, candidate: _Candidate) -> BoundStatement:
    """The cleanup CAS. Callers preflight this object before reserving the key."""
    row = candidate.row
    if candidate.table == "checkpoint_blobs":
        return BoundStatement(
            _NULL_BLOB,
            (
                row.get("thread_id"),
                row.get("checkpoint_ns"),
                row.get("channel"),
                row.get("version"),
                row.get("type"),
                parse_postgrest_bytea(row.get("blob")),
                publisher.workspace_id,
            ),
        )
    if candidate.table == "checkpoint_writes":
        return BoundStatement(
            _NULL_WRITES,
            (
                row.get("thread_id"),
                row.get("checkpoint_ns"),
                row.get("checkpoint_id"),
                row.get("task_id"),
                row.get("idx"),
                row.get("channel"),
                row.get("type"),
                parse_postgrest_bytea(row.get("blob")),
                publisher.workspace_id,
            ),
        )
    if candidate.table == "documents":
        identity = candidate.identity
        return BoundStatement(
            _NULL_DOCUMENT,
            (
                _captured_document_id(row),
                identity["workspace_id"],
                identity["document_key"],
                identity["date"],
                row.get("doc_type"),
                encode_column("documents", "payload", row.get("payload")),
            ),
        )
    raise ArchiveConflictError("conflict")


def _clear_checkpoint(
    publisher: ObjectPublisher, client: Any, candidate: _Candidate, prepared: PreparedObject
) -> None:
    statement = _source_statement(publisher, candidate)
    found = publisher._executor.execute(statement.sql, statement.params)
    if len(found) == 1:
        return
    if _checkpoint_cleared(client, candidate) and _pointer_visible(publisher, prepared):
        return
    raise ConcurrentChangeError("concurrent-change")


def _clear_document(
    publisher: ObjectPublisher, candidate: _Candidate, prepared: PreparedObject
) -> None:
    statement = _source_statement(publisher, candidate)
    found = publisher._executor.execute(statement.sql, statement.params)
    if len(found) == 1:
        return
    if _document_cleared(publisher, candidate) and _pointer_visible(publisher, prepared):
        return
    raise ConcurrentChangeError("concurrent-change")


def _with_document_id(
    publisher: ObjectPublisher, row: dict[str, Any], identity: dict[str, Any]
) -> dict[str, Any]:
    """Copy the row with the id captured before publication starts.

    A later lookup by natural key would see a replacement row and could NULL
    that generation. The id is not decoded as a UUID: historical rows are read
    through the executor, which keeps the stored text.
    """
    rows = publisher._executor.execute(
        'SELECT "id", "doc_type" FROM "documents" WHERE "workspace_id" = ? '
        'AND "document_key" = ? AND "date" = ?',
        (identity["workspace_id"], identity["document_key"], identity["date"]),
    )
    if len(rows) != 1:
        raise ConcurrentChangeError("concurrent-change")
    found_id = rows[0].get("id")
    if type(found_id) is not str or not found_id:
        raise ConcurrentChangeError("concurrent-change")
    if rows[0].get("doc_type") != row.get("doc_type"):
        raise ConcurrentChangeError("concurrent-change")
    existing = row.get("id")
    if existing is not None and existing != found_id:
        raise ConcurrentChangeError("concurrent-change")
    stamped = dict(row)
    stamped["id"] = found_id
    return stamped


def _captured_document_id(row: dict[str, Any]) -> str:
    found = row.get("id")
    if type(found) is not str or not found:
        raise ConcurrentChangeError("concurrent-change")
    return found


def _checkpoint_cleared(client: Any, candidate: _Candidate) -> bool:
    query = client.table(candidate.table).select("blob,type,channel")
    for column in BLOB_KEY_COLUMNS[candidate.table]:
        query = query.eq(column, candidate.row.get(column))
    rows = query.execute().data or []
    if len(rows) != 1:
        return False
    current = rows[0]
    # Type and channel are row attributes, not part of every primary key.
    # A cleared blob under a new type or channel is a different generation.
    return (
        current.get("blob") is None
        and current.get("type") == candidate.row.get("type")
        and current.get("channel") == candidate.row.get("channel")
    )


def _document_cleared(publisher: ObjectPublisher, candidate: _Candidate) -> bool:
    """Reread the stored text id. The metadata client decodes ids as UUIDs."""
    identity = candidate.identity
    rows = publisher._executor.execute(
        'SELECT "id", "doc_type", "payload" FROM "documents" WHERE "workspace_id" = ? '
        'AND "document_key" = ? AND "date" = ?',
        (identity["workspace_id"], identity["document_key"], identity["date"]),
    )
    if len(rows) != 1:
        return False
    current = rows[0]
    return (
        current.get("payload") is None
        and current.get("id") == candidate.row.get("id")
        and current.get("doc_type") == candidate.row.get("doc_type")
    )


def _pointer_visible(publisher: ObjectPublisher, prepared: PreparedObject) -> bool:
    claims = publisher._executor.execute(
        'SELECT 1 AS ok FROM "archive_key_claims" WHERE "r2_key" = ? AND "workspace_id" = ? '
        'AND "source_table" = ? AND "source_key" = ? AND "sha256" = ? AND "size" = ? '
        "AND \"state\" = 'verified'",
        (
            prepared.key,
            publisher.workspace_id,
            prepared.source_table,
            prepared.source_key,
            prepared.sha256,
            prepared.size,
        ),
    )
    pointers = publisher._executor.execute(
        'SELECT 1 AS ok FROM "archive_objects" WHERE "r2_key" = ? AND "source_table" = ? '
        'AND "source_key" = ? AND "sha256" = ? AND "size" = ?',
        (
            prepared.key,
            prepared.source_table,
            prepared.source_key,
            prepared.sha256,
            prepared.size,
        ),
    )
    return bool(claims) and bool(pointers)
