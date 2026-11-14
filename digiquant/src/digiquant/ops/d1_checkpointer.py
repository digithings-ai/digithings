"""Synchronous D1 checkpoint saver.

Checkpoint envelopes and special writes stay inline. Channel values and ordinary
pending writes are published through ``ObjectPublisher`` and referenced from the
final metadata batch. Object bytes and SQL commits are not one transaction.
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
from dataclasses import dataclass
from typing import Any, Iterator

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)
from langgraph.checkpoint.serde.base import SerializerProtocol
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

from digiquant.dashboard.tenancy import resolved_workspace_id
from digiquant.data.store.d1_codecs import encode_column
from digiquant.data.store.d1_executor import (
    BoundStatement,
    CommitOutcomeUnknown,
    ExecutorError,
    SQLExecutor,
)
from digiquant.data.store.d1_executor import _preflight as _sql_preflight
from digiquant.ops.archive_publication import ObjectPublisher, PreparedObject
from digiquant.ops.checkpoint_archive import (
    ArchiveVerifyError,
    StorageBackend,
    _is_missing_object_error,
    _row_version,
    blob_key,
    compress_payload,
    decompress_payload,
)

_INLINE_TYPE = "dq-inline-v1"
_INLINE_CAP = 64 * 1024
_RAW_CAP = 16 * 1024 * 1024
_SCAN_CAP = 500
_SERDE_TYPES = frozenset({"null", "bytes", "bytearray", "json", "msgpack"})
_TYPE_FRAME = b"dq1\n"
_BLOB_SQL = 'CASE WHEN "blob" IS NULL THEN NULL ELSE hex("blob") END AS "__dq_blob_hex__blob"'
_OWNER_CLAIM = 'INSERT INTO "checkpoint_thread_owners" ("thread_id", "workspace_id") VALUES (?, ?)'
_OWNER_RECHECK = (
    'UPDATE "checkpoint_thread_owners" SET "workspace_id" = ? '
    'WHERE "thread_id" = ? AND "workspace_id" IS NOT ?'
)
_CHECKPOINT_INSERT = (
    'INSERT INTO "checkpoints" ('
    '"thread_id", "checkpoint_ns", "checkpoint_id", "parent_checkpoint_id", '
    '"type", "checkpoint", "metadata"'
    ") VALUES (?, ?, ?, ?, ?, ?, ?)"
)
_BLOB_INSERT = (
    'INSERT INTO "checkpoint_blobs" ('
    '"thread_id", "checkpoint_ns", "channel", "version", "type", "blob"'
    ") VALUES (?, ?, ?, ?, ?, ?)"
)
_WRITE_INSERT = (
    'INSERT INTO "checkpoint_writes" ('
    '"thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx", '
    '"channel", "type", "blob", "task_path"'
    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_WRITE_UPSERT = (
    _WRITE_INSERT
    + ' ON CONFLICT ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx") '
    'DO UPDATE SET "channel" = excluded."channel", "type" = excluded."type", '
    '"blob" = excluded."blob", "task_path" = excluded."task_path"'
)


class CheckpointConflictError(RuntimeError):
    """An immutable checkpoint identity or channel version does not match."""


class CheckpointCorruptionError(RuntimeError):
    """A stored checkpoint, pointer, or channel cannot be reconstructed."""


class CheckpointOwnershipError(RuntimeError):
    """The thread is owned by another workspace or has unowned rows."""


class CheckpointScanError(RuntimeError):
    """The checkpoint scan reached its cap and was not truncated."""


@dataclass(frozen=True)
class _Channel:
    name: str
    typed: object
    version_text: str
    serde_type: str
    payload: bytes
    inline: bool


@dataclass(frozen=True)
class _Intended:
    thread_id: str
    checkpoint_ns: str
    checkpoint_id: str
    parent_id: str | None
    checkpoint_text: str
    metadata_text: str
    channels: tuple[_Channel, ...]
    fresh: tuple[_Channel, ...]


@dataclass(frozen=True)
class _Write:
    idx: int
    channel: str
    serde_type: str
    payload: bytes
    task_path: str
    inline: bool


def _version_text(version: object) -> str:
    if type(version) is int or type(version) is str:
        if version == "":
            raise CheckpointConflictError("version")
        return str(version)
    if type(version) is float and version == version and abs(version) != float("inf"):
        return str(version)
    raise CheckpointConflictError("version")


def _saved_config(thread_id: str, checkpoint_ns: str, checkpoint_id: str) -> dict[str, Any]:
    return {
        "configurable": {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "checkpoint_id": checkpoint_id,
        }
    }


def _frame_typed(serde_type: str, payload: bytes) -> bytes:
    """Bind the serializer tag into the stored bytes.

    The blob row's type column can be changed without touching the object or
    its digest. The tag has to travel inside those bytes, and the row tag has
    to match it on read.
    """
    if serde_type not in _SERDE_TYPES:
        raise CheckpointConflictError("channel type")
    return _TYPE_FRAME + serde_type.encode("ascii") + b"\n" + payload


def _unframe_typed(stored: bytes) -> tuple[str, bytes]:
    if not stored.startswith(_TYPE_FRAME):
        raise CheckpointCorruptionError("channel type")
    rest = stored[len(_TYPE_FRAME) :]
    split = rest.find(b"\n")
    if split < 0:
        raise CheckpointCorruptionError("channel type")
    try:
        serde_type = rest[:split].decode("ascii")
    except UnicodeDecodeError:
        raise CheckpointCorruptionError("channel type") from None
    if serde_type not in _SERDE_TYPES:
        raise CheckpointCorruptionError("channel type")
    return serde_type, rest[split + 1 :]


def _json_object(value: object) -> dict[str, Any]:
    if type(value) is dict:
        parsed = value
    elif type(value) is str:
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            raise CheckpointCorruptionError("format") from None
    else:
        raise CheckpointCorruptionError("format")
    if type(parsed) is not dict:
        raise CheckpointCorruptionError("format")
    return parsed


def _legacy_source(source: object) -> bool:
    return source is None or source == "json"


def _envelope_document(body: dict[str, Any]) -> bool:
    return (
        body.get("format") == 1
        and type(body.get("serde_type")) is str
        and type(body.get("data")) is str
    )


def _inline_text(table: str, column: str, payload: dict[str, Any]) -> str:
    encoded = encode_column(table, column, payload)
    if type(encoded) is not str:
        raise ValueError("inline checkpoint limit")
    if len(encoded.encode("utf-8")) > _INLINE_CAP:
        raise ValueError("inline checkpoint limit")
    return encoded


def _identity_text(identity: dict[str, Any]) -> str:
    encoded = encode_column("archive_key_claims", "source_key", identity)
    if type(encoded) is not str:
        raise CheckpointConflictError("identity")
    return encoded


def _object_parts(payload: bytes) -> tuple[str, int]:
    stored = compress_payload(payload)
    return hashlib.sha256(stored).hexdigest(), len(stored)


class D1CheckpointSaver(BaseCheckpointSaver):
    """Sync checkpoint saver. Async methods stay the base ``NotImplementedError``."""

    def __init__(
        self,
        executor: SQLExecutor,
        store: StorageBackend,
        *,
        workspace_id: str,
        serde: SerializerProtocol | None = None,
    ) -> None:
        super().__init__(
            serde=serde if serde is not None else JsonPlusSerializer(pickle_fallback=False)
        )
        self._executor = executor
        self._store = store
        self.workspace_id = str(resolved_workspace_id(workspace_id))
        self._lock = threading.Lock()

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        with self._lock:
            return self._get_tuple(config)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        _reject_filter(filter)
        with self._lock:
            items = self._list(config, filter=filter, before=before, limit=limit)
        yield from items

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: dict[str, Any],
    ) -> RunnableConfig:
        intended = _intend(self.serde, config, checkpoint, metadata, new_versions)
        with self._lock:
            return self._put(intended)

    def put_writes(
        self,
        config: RunnableConfig,
        writes: list[tuple[str, Any]] | tuple[tuple[str, Any], ...],
        task_id: str,
        task_path: str = "",
    ) -> None:
        with self._lock:
            self._put_writes(config, writes, task_id, task_path)

    def delete_thread(self, thread_id: str) -> None:
        with self._lock:
            self._delete_thread(str(thread_id))

    def _publisher(self) -> ObjectPublisher:
        return ObjectPublisher(self._executor, self._store, workspace_id=self.workspace_id)

    def _execute(self, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
        return self._executor.execute(sql, params)

    def _owner(self, thread_id: str) -> str | None:
        rows = self._execute(
            'SELECT "workspace_id" FROM "checkpoint_thread_owners" WHERE "thread_id" = ?',
            (thread_id,),
        )
        if not rows:
            return None
        return str(rows[0]["workspace_id"])

    def _has_rows(self, thread_id: str) -> bool:
        rows = self._execute(
            'SELECT 1 AS present FROM "checkpoints" WHERE "thread_id" = ? '
            'UNION ALL SELECT 1 FROM "checkpoint_blobs" WHERE "thread_id" = ? '
            'UNION ALL SELECT 1 FROM "checkpoint_writes" WHERE "thread_id" = ? '
            "LIMIT 1",
            (thread_id, thread_id, thread_id),
        )
        return bool(rows)

    def _claim_owner(self, thread_id: str) -> None:
        owner = self._owner(thread_id)
        if owner == self.workspace_id:
            return
        if owner is not None or self._has_rows(thread_id):
            raise CheckpointOwnershipError("thread owner")
        try:
            self._execute(_OWNER_CLAIM, (thread_id, self.workspace_id))
        except ExecutorError:
            owner = self._owner(thread_id)
            if owner is None and self._has_rows(thread_id):
                raise CheckpointOwnershipError("unowned thread") from None
            if owner != self.workspace_id:
                raise CheckpointOwnershipError("thread owner") from None
        if self._owner(thread_id) != self.workspace_id:
            raise CheckpointOwnershipError("thread owner")

    def _require_owner(self, thread_id: str) -> None:
        """Refuse a foreign or unowned thread without inserting a claim."""
        owner = self._owner(thread_id)
        if owner == self.workspace_id:
            return
        if owner is not None or self._has_rows(thread_id):
            raise CheckpointOwnershipError("thread owner")
        raise CheckpointOwnershipError("thread owner")

    def _checkpoint_row(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> dict[str, Any] | None:
        rows = self._execute(
            'SELECT "thread_id", "checkpoint_ns", "checkpoint_id", '
            '"parent_checkpoint_id", "type", "checkpoint", "metadata" '
            'FROM "checkpoints" WHERE "thread_id" = ? AND "checkpoint_ns" = ? '
            'AND "checkpoint_id" = ?',
            (thread_id, checkpoint_ns, checkpoint_id),
        )
        return rows[0] if rows else None

    def _blob_rows(
        self, thread_id: str, checkpoint_ns: str
    ) -> dict[tuple[str, str], dict[str, Any]]:
        rows = self._execute(
            'SELECT "channel", "version", "type", '
            + _BLOB_SQL
            + ' FROM "checkpoint_blobs" WHERE "thread_id" = ? AND "checkpoint_ns" = ?',
            (thread_id, checkpoint_ns),
        )
        return {(str(row["channel"]), str(row["version"])): row for row in rows}

    def _writes(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> list[dict[str, Any]]:
        return self._execute(
            'SELECT "task_id", "idx", "channel", "type", "task_path", '
            + _BLOB_SQL
            + ' FROM "checkpoint_writes" WHERE "thread_id" = ? AND "checkpoint_ns" = ? '
            'AND "checkpoint_id" = ? ORDER BY "task_id", "idx"',
            (thread_id, checkpoint_ns, checkpoint_id),
        )

    def _bodies(self, thread_id: str, checkpoint_ns: str) -> list[dict[str, Any]]:
        rows = self._execute(
            'SELECT "type", "checkpoint" FROM "checkpoints" WHERE "thread_id" = ? AND "checkpoint_ns" = ?',
            (thread_id, checkpoint_ns),
        )
        bodies = []
        for row in rows:
            source = row.get("type")
            if source == _INLINE_TYPE:
                _envelope, body = self._decode_envelope(row["checkpoint"], metadata=False)
                if type(body) is not dict:
                    raise CheckpointCorruptionError("envelope")
            elif _legacy_source(source):
                body = _json_object(row.get("checkpoint"))
                if _envelope_document(body) or type(body.get("channel_versions")) is not dict:
                    raise CheckpointCorruptionError("format")
            else:
                raise CheckpointCorruptionError("format")
            bodies.append(body)
        return bodies

    def _pointer(self, key: str) -> dict[str, Any] | None:
        rows = self._execute(
            'SELECT "source_table", "source_key", "r2_key", "sha256", "size" '
            'FROM "archive_objects" WHERE "r2_key" = ?',
            (key,),
        )
        return rows[0] if rows else None

    def _claim_row(self, key: str) -> dict[str, Any] | None:
        rows = self._execute(
            'SELECT "source_table", "source_key", "sha256", "size", "state" '
            'FROM "archive_key_claims" WHERE "r2_key" = ?',
            (key,),
        )
        return rows[0] if rows else None

    def _decode_envelope(self, value: object, *, metadata: bool) -> tuple[dict[str, Any], Any]:
        if type(value) is not str:
            raise CheckpointCorruptionError("envelope")
        try:
            envelope = json.loads(value)
        except json.JSONDecodeError:
            raise CheckpointCorruptionError("envelope") from None
        if (
            type(envelope) is not dict
            or envelope.get("format") != 1
            or type(envelope.get("serde_type")) is not str
            or type(envelope.get("data")) is not str
            or (not metadata and type(envelope.get("ts")) is not str)
        ):
            raise CheckpointCorruptionError("format")
        try:
            raw = base64.b64decode(envelope["data"], validate=True)
            body = self.serde.loads_typed((envelope["serde_type"], raw))
        except CheckpointCorruptionError:
            raise
        except Exception:
            raise CheckpointCorruptionError("envelope") from None
        return envelope, body

    def _load_object(
        self, table: str, identity: dict[str, Any], key: str, serde_type: str, *, framed: bool
    ) -> Any:
        pointer = self._pointer(key)
        if pointer is None:
            raise CheckpointCorruptionError("missing pointer")
        if (
            pointer["source_table"] != table
            or pointer["source_key"] != _identity_text(identity)
            or type(pointer["sha256"]) is not str
            or type(pointer["size"]) is not int
        ):
            raise CheckpointCorruptionError("pointer")
        try:
            stored = self._store.get(key)
        except Exception as exc:
            if _is_missing_object_error(exc):
                raise CheckpointCorruptionError("missing object") from None
            raise
        if (
            type(stored) is not bytes
            or hashlib.sha256(stored).hexdigest() != pointer["sha256"]
            or len(stored) != pointer["size"]
        ):
            raise CheckpointCorruptionError("digest")
        try:
            raw = decompress_payload(stored)
        except CheckpointCorruptionError:
            raise
        except (ArchiveVerifyError, Exception):
            raise CheckpointCorruptionError("payload") from None
        if framed:
            return self._loads_framed(raw, serde_type)
        return self._loads_allowed(serde_type, raw)

    def _channel_values(
        self, thread_id: str, checkpoint_ns: str, versions: dict[str, Any]
    ) -> dict[str, Any]:
        rows = self._blob_rows(thread_id, checkpoint_ns)
        values: dict[str, Any] = {}
        for name, version in versions.items():
            version_text = _version_text(version)
            row = rows.get((str(name), version_text))
            if row is None:
                raise CheckpointCorruptionError("missing channel")
            loaded = self._load_channel(thread_id, checkpoint_ns, row, framed=True)
            if loaded is _MISSING:
                continue
            values[str(name)] = loaded
        return values

    def _loads_framed(self, stored: bytes, row_type: str) -> Any:
        serde_type, payload = _unframe_typed(stored)
        if serde_type != row_type:
            raise CheckpointCorruptionError("channel type")
        return self._loads_allowed(serde_type, payload)

    def _loads_allowed(self, serde_type: str, payload: bytes) -> Any:
        if serde_type not in _SERDE_TYPES:
            raise CheckpointCorruptionError("channel type")
        try:
            return self.serde.loads_typed((serde_type, payload))
        except CheckpointCorruptionError:
            raise
        except Exception:
            raise CheckpointCorruptionError("channel") from None

    def _load_channel(
        self, thread_id: str, checkpoint_ns: str, row: dict[str, Any], *, framed: bool
    ) -> Any:
        serde_type = row.get("type")
        blob = row.get("blob")
        if type(serde_type) is not str:
            raise CheckpointCorruptionError("channel type")
        if serde_type == "empty":
            if blob != b"":
                raise CheckpointCorruptionError("empty channel")
            return _MISSING
        if blob is not None:
            if type(blob) is not bytes:
                raise CheckpointCorruptionError("channel")
            if framed:
                return self._loads_framed(blob, serde_type)
            return self._loads_allowed(serde_type, blob)
        identity = {
            "thread_id": thread_id,
            "checkpoint_ns": checkpoint_ns,
            "channel": str(row["channel"]),
            "version": str(row["version"]),
        }
        key = blob_key(
            thread_id,
            "checkpoint_blobs",
            str(row["channel"]),
            _row_version("checkpoint_blobs", identity),
        )
        return self._load_object("checkpoint_blobs", identity, key, serde_type, framed=framed)

    def _pending(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str, *, framed: bool
    ) -> list[tuple[str, str, Any]]:
        pending = []
        for row in self._writes(thread_id, checkpoint_ns, checkpoint_id):
            serde_type = row.get("type")
            if type(serde_type) is not str:
                raise CheckpointCorruptionError("write")
            blob = row.get("blob")
            if blob is None:
                identity = {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                    "task_id": str(row["task_id"]),
                    "idx": row["idx"],
                }
                if type(identity["idx"]) is not int:
                    raise CheckpointCorruptionError("write")
                key = blob_key(
                    thread_id,
                    "checkpoint_writes",
                    str(row["channel"]),
                    _row_version("checkpoint_writes", identity),
                )
                value = self._load_object(
                    "checkpoint_writes", identity, key, serde_type, framed=framed
                )
            else:
                if type(blob) is not bytes:
                    raise CheckpointCorruptionError("write")
                if framed:
                    value = self._loads_framed(blob, serde_type)
                else:
                    value = self._loads_allowed(serde_type, blob)
            pending.append((str(row["task_id"]), str(row["channel"]), value))
        return pending

    def _tuple_from_row(self, row: dict[str, Any]) -> CheckpointTuple:
        source = row.get("type")
        if source == _INLINE_TYPE:
            return self._tuple_from_inline(row)
        if _legacy_source(source):
            return self._tuple_from_legacy(row)
        raise CheckpointCorruptionError("format")

    def _tuple_from_inline(self, row: dict[str, Any]) -> CheckpointTuple:
        _envelope, body = self._decode_envelope(row["checkpoint"], metadata=False)
        _meta_envelope, metadata = self._decode_envelope(row["metadata"], metadata=True)
        if type(body) is not dict or type(metadata) is not dict:
            raise CheckpointCorruptionError("envelope")
        versions = body.get("channel_versions")
        if type(versions) is not dict:
            raise CheckpointCorruptionError("versions")
        thread_id = str(row["thread_id"])
        checkpoint_ns = str(row["checkpoint_ns"])
        checkpoint_id = str(row["checkpoint_id"])
        restored = dict(body)
        restored["channel_values"] = self._channel_values(thread_id, checkpoint_ns, versions)
        parent_id = row.get("parent_checkpoint_id")
        parent = (
            _saved_config(thread_id, checkpoint_ns, str(parent_id))
            if type(parent_id) is str
            else None
        )
        return CheckpointTuple(
            config=_saved_config(thread_id, checkpoint_ns, checkpoint_id),
            checkpoint=restored,
            metadata=metadata,
            parent_config=parent,
            pending_writes=self._pending(thread_id, checkpoint_ns, checkpoint_id, framed=True),
        )

    def _tuple_from_legacy(self, row: dict[str, Any]) -> CheckpointTuple:
        """Read a historical JSON checkpoint without rewriting it."""
        body = _json_object(row.get("checkpoint"))
        if _envelope_document(body):
            raise CheckpointCorruptionError("format")
        metadata = _json_object(row.get("metadata"))
        versions = body.get("channel_versions")
        if type(versions) is not dict:
            raise CheckpointCorruptionError("versions")
        inline_values = body.get("channel_values", {})
        if inline_values is None:
            inline_values = {}
        if type(inline_values) is not dict:
            raise CheckpointCorruptionError("channel")
        stored_id = body.get("id")
        if type(stored_id) is str and stored_id != str(row["checkpoint_id"]):
            raise CheckpointCorruptionError("format")
        thread_id = str(row["thread_id"])
        checkpoint_ns = str(row["checkpoint_ns"])
        checkpoint_id = str(row["checkpoint_id"])
        rows = self._blob_rows(thread_id, checkpoint_ns)
        values: dict[str, Any] = {}
        for name, version in versions.items():
            version_text = _version_text(version)
            blob = rows.get((str(name), version_text))
            if blob is not None:
                loaded = self._load_channel(thread_id, checkpoint_ns, blob, framed=False)
                if loaded is _MISSING:
                    continue
                values[str(name)] = loaded
                continue
            if name not in inline_values:
                raise CheckpointCorruptionError("missing channel")
            values[str(name)] = inline_values[name]
        restored = dict(body)
        restored["channel_values"] = values
        parent_id = row.get("parent_checkpoint_id")
        parent = (
            _saved_config(thread_id, checkpoint_ns, str(parent_id))
            if type(parent_id) is str
            else None
        )
        return CheckpointTuple(
            config=_saved_config(thread_id, checkpoint_ns, checkpoint_id),
            checkpoint=restored,
            metadata=metadata,
            parent_config=parent,
            pending_writes=self._pending(thread_id, checkpoint_ns, checkpoint_id, framed=False),
        )

    def _get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config["configurable"]
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        if self._owner(thread_id) != self.workspace_id:
            if self._owner(thread_id) is not None or self._has_rows(thread_id):
                raise CheckpointOwnershipError("thread owner")
            return None
        requested = configurable.get("checkpoint_id")
        if requested is None:
            rows = self._execute(
                'SELECT "thread_id", "checkpoint_ns", "checkpoint_id", '
                '"parent_checkpoint_id", "type", "checkpoint", "metadata" '
                'FROM "checkpoints" WHERE "thread_id" = ? AND "checkpoint_ns" = ? '
                'ORDER BY "checkpoint_id" DESC LIMIT 1',
                (thread_id, checkpoint_ns),
            )
            row = rows[0] if rows else None
        else:
            row = self._checkpoint_row(thread_id, checkpoint_ns, str(requested))
        if row is None:
            return None
        return self._tuple_from_row(row)

    def _list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None,
        before: RunnableConfig | None,
        limit: int | None,
    ) -> list[CheckpointTuple]:
        params: list[Any] = [self.workspace_id]
        where = ['o."workspace_id" = ?']
        if config is not None:
            configurable = config["configurable"]
            where.append('c."thread_id" = ?')
            params.append(str(configurable["thread_id"]))
            if "checkpoint_ns" in configurable:
                where.append('c."checkpoint_ns" = ?')
                params.append(str(configurable["checkpoint_ns"]))
            selected = get_checkpoint_id(config)
            if selected is not None:
                where.append('c."checkpoint_id" = ?')
                params.append(str(selected))
        params.append(_SCAN_CAP + 1)
        rows = self._execute(
            'SELECT c."thread_id", c."checkpoint_ns", c."checkpoint_id", '
            'c."parent_checkpoint_id", c."type", c."checkpoint", c."metadata" '
            'FROM "checkpoints" AS c JOIN "checkpoint_thread_owners" AS o '
            'ON o."thread_id" = c."thread_id" WHERE '
            + " AND ".join(where)
            + ' ORDER BY c."checkpoint_id" DESC LIMIT ?',
            tuple(params),
        )
        if len(rows) > _SCAN_CAP:
            raise CheckpointScanError("checkpoint scan cap")
        before_id = get_checkpoint_id(before) if before is not None else None
        selected_rows = []
        for row in rows:
            if before_id is not None and str(row["checkpoint_id"]) >= str(before_id):
                continue
            metadata = self._listed_metadata(row)
            if filter and any(metadata.get(key) != value for key, value in filter.items()):
                continue
            selected_rows.append(row)
            if limit is not None and len(selected_rows) >= limit:
                break
        return [self._tuple_from_row(row) for row in selected_rows]

    def _put(self, intended: _Intended) -> RunnableConfig:
        saved = _saved_config(intended.thread_id, intended.checkpoint_ns, intended.checkpoint_id)
        owner = self._owner(intended.thread_id)
        if owner is not None and owner != self.workspace_id:
            raise CheckpointOwnershipError("thread owner")
        if owner is None and self._has_rows(intended.thread_id):
            raise CheckpointOwnershipError("unowned thread")
        self._guard_versions(intended)
        if (
            intended.parent_id is not None
            and self._checkpoint_row(intended.thread_id, intended.checkpoint_ns, intended.parent_id)
            is None
        ):
            raise CheckpointConflictError("parent")
        existing = self._checkpoint_row(
            intended.thread_id, intended.checkpoint_ns, intended.checkpoint_id
        )
        if existing is not None:
            return self._replay(existing, intended, saved)
        statements = [
            _recheck(intended.thread_id, self.workspace_id),
            _checkpoint_statement(intended),
        ]
        pending: list[tuple[_Channel, str, str, int]] = []
        for channel in intended.fresh:
            row = self._blob_rows(intended.thread_id, intended.checkpoint_ns).get(
                (channel.name, channel.version_text)
            )
            if row is not None:
                continue
            if channel.inline:
                statements.append(_blob_statement(intended, channel, None))
                continue
            identity = _blob_identity(intended, channel)
            key = _blob_object_key(intended.thread_id, channel)
            digest, size = _object_parts(channel.payload)
            pending.append((channel, key, digest, size))
            statements.append(_blob_statement(intended, channel, None))
            statements.append(
                _pointer_statement(
                    self._publisher(),
                    "checkpoint_blobs",
                    identity,
                    key,
                    digest,
                    size,
                )
            )
        _sql_preflight(statements, single=False, operation="batch")
        if owner is None:
            self._claim_owner(intended.thread_id)
        prepared = self._prepare_channels(intended, pending)
        if prepared != [item[1:] for item in pending]:
            statements = self._publication_statements(intended, prepared)
            _sql_preflight(statements, single=False, operation="batch")
        try:
            self._executor.batch(statements)
        except CommitOutcomeUnknown:
            verdict = self._verdict(intended)
            if verdict == "match":
                return saved
            if verdict == "partial":
                raise CheckpointCorruptionError("partial checkpoint") from None
            if verdict == "conflict":
                raise CheckpointConflictError("checkpoint") from None
            raise
        return saved

    def _publication_statements(
        self, intended: _Intended, prepared: list[tuple[str, str, int]]
    ) -> list[BoundStatement]:
        statements = [
            _recheck(intended.thread_id, self.workspace_id),
            _checkpoint_statement(intended),
        ]
        objects = {(key): (digest, size) for key, digest, size in prepared}
        for channel in intended.fresh:
            row = self._blob_rows(intended.thread_id, intended.checkpoint_ns).get(
                (channel.name, channel.version_text)
            )
            if row is not None:
                continue
            statements.append(_blob_statement(intended, channel, None))
            if channel.inline:
                continue
            key = _blob_object_key(intended.thread_id, channel)
            digest, size = objects[key]
            statements.append(
                _pointer_statement(
                    self._publisher(),
                    "checkpoint_blobs",
                    _blob_identity(intended, channel),
                    key,
                    digest,
                    size,
                )
            )
        return statements

    def _prepare_channels(
        self, intended: _Intended, pending: list[tuple[_Channel, str, str, int]]
    ) -> list[tuple[str, str, int]]:
        ready: list[tuple[str, str, int]] = []
        publisher = self._publisher()
        for channel, key, digest, size in pending:
            prepared = publisher.prepare(
                "checkpoint_blobs",
                _blob_identity(intended, channel),
                key,
                channel.payload,
            )
            if prepared is None:
                raise CheckpointConflictError("channel")
            ready.append((prepared.key, prepared.sha256, prepared.size))
            if (prepared.sha256, prepared.size) != (digest, size):
                raise CheckpointConflictError("channel")
        return ready

    def _replay(
        self, existing: dict[str, Any], intended: _Intended, saved: RunnableConfig
    ) -> RunnableConfig:
        verdict = self._verdict(intended, existing)
        if verdict == "match":
            return saved
        if verdict == "partial":
            raise CheckpointCorruptionError("partial checkpoint")
        raise CheckpointConflictError("checkpoint")

    def _verdict(self, intended: _Intended, existing: dict[str, Any] | None = None) -> str:
        row = (
            existing
            if existing is not None
            else self._checkpoint_row(
                intended.thread_id, intended.checkpoint_ns, intended.checkpoint_id
            )
        )
        if row is None:
            return "absent"
        parent = row.get("parent_checkpoint_id")
        envelope_same = (
            row.get("type") == _INLINE_TYPE
            and row.get("checkpoint") == intended.checkpoint_text
            and row.get("metadata") == intended.metadata_text
            and parent == intended.parent_id
        )
        if not envelope_same:
            return "conflict"
        rows = self._blob_rows(intended.thread_id, intended.checkpoint_ns)
        missing = False
        differ = False
        for channel in intended.channels:
            blob = rows.get((channel.name, channel.version_text))
            if blob is None:
                missing = True
                continue
            if not self._blob_matches(intended, channel, blob):
                differ = True
        if missing:
            return "partial"
        if differ:
            return "conflict"
        return "match"

    def _listed_metadata(self, row: dict[str, Any]) -> dict[str, Any]:
        source = row.get("type")
        if source == _INLINE_TYPE:
            _envelope, metadata = self._decode_envelope(row["metadata"], metadata=True)
        elif _legacy_source(source):
            metadata = _json_object(row.get("metadata"))
        else:
            raise CheckpointCorruptionError("format")
        if type(metadata) is not dict:
            raise CheckpointCorruptionError("metadata")
        return metadata

    def _guard_versions(self, intended: _Intended) -> None:
        rows = self._blob_rows(intended.thread_id, intended.checkpoint_ns)
        bodies = self._bodies(intended.thread_id, intended.checkpoint_ns) if rows else []
        fresh = {channel.name: channel for channel in intended.fresh}
        for channel in intended.channels:
            row = rows.get((channel.name, channel.version_text))
            if row is None:
                if channel.name not in fresh:
                    raise CheckpointConflictError("unresolved channel")
                continue
            stored = [
                body["channel_versions"][channel.name]
                for body in bodies
                if type(body.get("channel_versions")) is dict
                and channel.name in body["channel_versions"]
                and _version_text(body["channel_versions"][channel.name]) == channel.version_text
            ]
            if any(type(item) is not type(channel.typed) for item in stored):
                raise CheckpointConflictError("version alias")
            if channel.name in fresh and not self._blob_matches(intended, channel, row):
                raise CheckpointConflictError("channel")
            if channel.name not in fresh and not stored:
                raise CheckpointConflictError("version alias")

    def _blob_matches(self, intended: _Intended, channel: _Channel, row: dict[str, Any]) -> bool:
        if channel.inline:
            return row.get("type") == "empty" and row.get("blob") == b""
        if row.get("type") != channel.serde_type or row.get("blob") is not None:
            return False
        key = _blob_object_key(intended.thread_id, channel)
        pointer = self._pointer(key)
        if pointer is None:
            return False
        digest, size = _object_parts(channel.payload)
        return (
            pointer.get("source_table") == "checkpoint_blobs"
            and pointer.get("source_key") == _identity_text(_blob_identity(intended, channel))
            and pointer.get("sha256") == digest
            and pointer.get("size") == size
        )

    def _put_writes(
        self,
        config: RunnableConfig,
        writes: list[tuple[str, Any]] | tuple[tuple[str, Any], ...],
        task_id: str,
        task_path: str,
    ) -> None:
        configurable = config["configurable"]
        thread_id = str(configurable["thread_id"])
        checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
        checkpoint_id = configurable.get("checkpoint_id")
        if type(checkpoint_id) is not str or type(task_id) is not str or type(task_path) is not str:
            raise CheckpointConflictError("write")
        self._require_owner(thread_id)
        existing = {
            (str(row["task_id"]), row["idx"]): row
            for row in self._writes(thread_id, checkpoint_ns, checkpoint_id)
        }
        chosen: list[_Write] = []
        for index, (channel, value) in enumerate(writes):
            if type(channel) is not str:
                raise CheckpointConflictError("write")
            idx = WRITES_IDX_MAP.get(channel, index)
            if type(idx) is not int:
                raise CheckpointConflictError("write")
            if idx >= 0 and (task_id, idx) in existing:
                continue
            serde_type, payload = self.serde.dumps_typed(value)
            if idx >= 0 and len(payload) > _RAW_CAP:
                raise ValueError("archival payload limit")
            if idx < 0 and len(base64.b64encode(payload)) > _INLINE_CAP:
                raise ValueError("inline write limit")
            framed = _frame_typed(serde_type, payload)
            if idx >= 0 and len(framed) > _RAW_CAP:
                raise ValueError("archival payload limit")
            chosen.append(
                _Write(
                    idx=idx,
                    channel=channel,
                    serde_type=serde_type,
                    payload=framed,
                    task_path=task_path,
                    inline=idx < 0,
                )
            )
        if not chosen:
            return
        ordinary = [item for item in chosen if not item.inline]
        statements = [_recheck(thread_id, self.workspace_id)]
        prepared_keys: list[tuple[_Write, str, str, int]] = []
        for item in chosen:
            if item.inline:
                statements.append(
                    _write_statement(
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        item,
                        item.payload,
                        upsert=True,
                    )
                )
                continue
            identity = _write_identity(thread_id, checkpoint_ns, checkpoint_id, task_id, item.idx)
            key = _write_object_key(thread_id, item.channel, checkpoint_id, task_id, item.idx)
            digest, size = _object_parts(item.payload)
            prepared_keys.append((item, key, digest, size))
            statements.append(
                _write_statement(
                    thread_id, checkpoint_ns, checkpoint_id, task_id, item, None, upsert=False
                )
            )
            statements.append(
                _pointer_statement(
                    self._publisher(), "checkpoint_writes", identity, key, digest, size
                )
            )
        _sql_preflight(statements, single=False, operation="batch")
        publisher = self._publisher()
        resolved: list[tuple[_Write, PreparedObject]] = []
        for item, key, digest, size in prepared_keys:
            identity = _write_identity(thread_id, checkpoint_ns, checkpoint_id, task_id, item.idx)
            prepared = publisher.prepare("checkpoint_writes", identity, key, item.payload)
            if prepared is None:
                claim = self._claim_row(key)
                if claim is None or claim.get("state") != "verified":
                    raise CheckpointConflictError("write")
                prepared = PreparedObject(
                    source_table=str(claim["source_table"]),
                    source_key=str(claim["source_key"]),
                    key=key,
                    sha256=str(claim["sha256"]),
                    size=int(claim["size"]),
                )
            resolved.append((item, prepared))
            if (prepared.sha256, prepared.size) != (
                digest,
                size,
            ) or prepared.source_key != _identity_text(identity):
                statements = None
        if (
            statements is None
            or len(resolved) != len(ordinary)
            or any(
                (item_prepared.sha256, item_prepared.size) != (digest, size)
                for (item, _key, digest, size), (_item, item_prepared) in zip(
                    prepared_keys, resolved, strict=True
                )
            )
        ):
            statements = [_recheck(thread_id, self.workspace_id)]
            resolved_by_idx = {item.idx: prepared for item, prepared in resolved}
            for item in chosen:
                blob: bytes | None = item.payload if item.inline else None
                statements.append(
                    _write_statement(
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        item,
                        blob,
                        upsert=item.inline,
                    )
                )
                if item.inline:
                    continue
                prepared = resolved_by_idx[item.idx]
                statements.append(publisher.pointer_statement(prepared))
            _sql_preflight(statements, single=False, operation="batch")
        try:
            self._executor.batch(statements)
        except CommitOutcomeUnknown:
            if not self._writes_match(thread_id, checkpoint_ns, checkpoint_id, task_id, chosen):
                raise

    def _writes_match(
        self,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        task_id: str,
        chosen: list[_Write],
    ) -> bool:
        rows = {
            (str(row["task_id"]), row["idx"]): row
            for row in self._writes(thread_id, checkpoint_ns, checkpoint_id)
        }
        for item in chosen:
            row = rows.get((task_id, item.idx))
            if (
                row is None
                or row.get("channel") != item.channel
                or row.get("type") != item.serde_type
            ):
                return False
            if row.get("task_path") != item.task_path:
                return False
            if item.inline:
                if row.get("blob") != item.payload:
                    return False
                continue
            if row.get("blob") is not None:
                return False
            key = _write_object_key(thread_id, item.channel, checkpoint_id, task_id, item.idx)
            pointer = self._pointer(key)
            digest, size = _object_parts(item.payload)
            if pointer is None or pointer.get("sha256") != digest or pointer.get("size") != size:
                return False
        return True

    def _delete_thread(self, thread_id: str) -> None:
        owner = self._owner(thread_id)
        if owner is None:
            if self._has_rows(thread_id):
                raise CheckpointOwnershipError("unowned thread")
            return
        if owner != self.workspace_id:
            raise CheckpointOwnershipError("thread owner")
        self._executor.batch(
            (
                BoundStatement(
                    'DELETE FROM "checkpoint_writes" WHERE "thread_id" = ?', (thread_id,)
                ),
                BoundStatement(
                    'DELETE FROM "checkpoint_blobs" WHERE "thread_id" = ?', (thread_id,)
                ),
                BoundStatement('DELETE FROM "checkpoints" WHERE "thread_id" = ?', (thread_id,)),
            )
        )


_MISSING = object()


def _reject_filter(metadata_filter: dict[str, Any] | None) -> None:
    if not metadata_filter:
        return
    for value in metadata_filter.values():
        if type(value) not in (str, int, float, bool, type(None)):
            raise ValueError("unsupported metadata filter")


def _intend(
    serde: SerializerProtocol,
    config: RunnableConfig,
    checkpoint: Checkpoint,
    metadata: CheckpointMetadata,
    new_versions: dict[str, Any],
) -> _Intended:
    configurable = config["configurable"]
    thread_id = str(configurable["thread_id"])
    checkpoint_ns = str(configurable.get("checkpoint_ns", ""))
    checkpoint_id = checkpoint["id"]
    parent = configurable.get("checkpoint_id")
    if type(checkpoint_id) is not str or (parent is not None and type(parent) is not str):
        raise CheckpointConflictError("checkpoint")
    values = checkpoint.get("channel_values", {})
    versions = checkpoint.get("channel_versions", {})
    if type(values) is not dict or type(versions) is not dict or type(new_versions) is not dict:
        raise CheckpointConflictError("checkpoint")
    body = {key: value for key, value in checkpoint.items() if key != "channel_values"}
    serde_type, raw = serde.dumps_typed(body)
    checkpoint_text = _inline_text(
        "checkpoints",
        "checkpoint",
        {
            "format": 1,
            "ts": checkpoint.get("ts"),
            "serde_type": serde_type,
            "data": base64.b64encode(raw).decode("ascii"),
        },
    )
    meta_type, meta_raw = serde.dumps_typed(get_checkpoint_metadata(config, metadata))
    metadata_text = _inline_text(
        "checkpoints",
        "metadata",
        {
            "format": 1,
            "serde_type": meta_type,
            "data": base64.b64encode(meta_raw).decode("ascii"),
        },
    )
    fresh_names = set(new_versions)
    channels = []
    fresh = []
    names = list(versions)
    for name in new_versions:
        if name not in versions:
            names.append(name)
    for name in names:
        version = new_versions[name] if name in new_versions else versions[name]
        if name in versions and name in new_versions:
            if type(versions[name]) is not type(new_versions[name]) or _version_text(
                versions[name]
            ) != _version_text(new_versions[name]):
                raise CheckpointConflictError("version alias")
            version = versions[name]
        channel = _channel_spec(serde, str(name), version, values)
        channels.append(channel)
        if name in fresh_names:
            fresh.append(channel)
    return _Intended(
        thread_id=thread_id,
        checkpoint_ns=checkpoint_ns,
        checkpoint_id=checkpoint_id,
        parent_id=parent,
        checkpoint_text=checkpoint_text,
        metadata_text=metadata_text,
        channels=tuple(channels),
        fresh=tuple(fresh),
    )


def _channel_spec(
    serde: SerializerProtocol, name: str, version: object, values: dict[str, Any]
) -> _Channel:
    version_text = _version_text(version)
    if name not in values:
        return _Channel(name, version, version_text, "empty", b"", True)
    serde_type, payload = serde.dumps_typed(values[name])
    if len(payload) > _RAW_CAP:
        raise ValueError("archival payload limit")
    framed = _frame_typed(serde_type, payload)
    if len(framed) > _RAW_CAP:
        raise ValueError("archival payload limit")
    return _Channel(name, version, version_text, serde_type, framed, False)


def _recheck(thread_id: str, workspace_id: str) -> BoundStatement:
    return BoundStatement(_OWNER_RECHECK, (workspace_id, thread_id, workspace_id))


def _checkpoint_statement(intended: _Intended) -> BoundStatement:
    return BoundStatement(
        _CHECKPOINT_INSERT,
        (
            intended.thread_id,
            intended.checkpoint_ns,
            intended.checkpoint_id,
            intended.parent_id,
            _INLINE_TYPE,
            intended.checkpoint_text,
            intended.metadata_text,
        ),
    )


def _blob_identity(intended: _Intended, channel: _Channel) -> dict[str, Any]:
    return {
        "thread_id": intended.thread_id,
        "checkpoint_ns": intended.checkpoint_ns,
        "channel": channel.name,
        "version": channel.version_text,
    }


def _blob_object_key(thread_id: str, channel: _Channel) -> str:
    return blob_key(
        thread_id,
        "checkpoint_blobs",
        channel.name,
        _row_version(
            "checkpoint_blobs", {"channel": channel.name, "version": channel.version_text}
        ),
    )


def _blob_statement(intended: _Intended, channel: _Channel, blob: bytes | None) -> BoundStatement:
    return BoundStatement(
        _BLOB_INSERT,
        (
            intended.thread_id,
            intended.checkpoint_ns,
            channel.name,
            channel.version_text,
            channel.serde_type,
            b"" if channel.inline else blob,
        ),
    )


def _write_identity(
    thread_id: str, checkpoint_ns: str, checkpoint_id: str, task_id: str, idx: int
) -> dict[str, Any]:
    return {
        "thread_id": thread_id,
        "checkpoint_ns": checkpoint_ns,
        "checkpoint_id": checkpoint_id,
        "task_id": task_id,
        "idx": idx,
    }


def _write_object_key(
    thread_id: str, channel: str, checkpoint_id: str, task_id: str, idx: int
) -> str:
    return blob_key(
        thread_id,
        "checkpoint_writes",
        channel,
        _row_version(
            "checkpoint_writes",
            {"checkpoint_id": checkpoint_id, "task_id": task_id, "idx": idx},
        ),
    )


def _write_statement(
    thread_id: str,
    checkpoint_ns: str,
    checkpoint_id: str,
    task_id: str,
    item: _Write,
    blob: bytes | None,
    *,
    upsert: bool,
) -> BoundStatement:
    return BoundStatement(
        _WRITE_UPSERT if upsert else _WRITE_INSERT,
        (
            thread_id,
            checkpoint_ns,
            checkpoint_id,
            task_id,
            item.idx,
            item.channel,
            item.serde_type,
            blob,
            item.task_path,
        ),
    )


def _pointer_statement(
    publisher: ObjectPublisher,
    table: str,
    identity: dict[str, Any],
    key: str,
    digest: str,
    size: int,
) -> BoundStatement:
    return publisher.pointer_statement(
        PreparedObject(
            source_table=table,
            source_key=_identity_text(identity),
            key=key,
            sha256=digest,
            size=size,
        )
    )
