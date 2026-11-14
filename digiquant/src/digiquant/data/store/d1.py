"""Bounded metadata client for the six shared source tables.

The builder is the only caller of package SQL. It does not expose a SQL,
delete, RPC, or join surface, and it never interpolates a caller identifier,
JSON path, or conflict target. ``checkpoint_thread_owners`` and
``archive_key_claims`` are integrity guards used inside package SQL. They are
not ``.table()`` names.

Unsupported before any executor call:

- tables other than ``documents``, ``daily_snapshots``, ``archive_objects``,
  ``checkpoints``, ``checkpoint_blobs``, and ``checkpoint_writes``
- columns, order keys, or ``source_key->>field`` paths outside the fixed maps
- arbitrary SQL, deletes, RPCs, and joins
- reads above 500 rows, or an inclusive ``range(start, end)`` wider than 500
- mutations without the full primary key or natural key
- insert/upsert batches above 100 rows
- a document ``workspace_id`` that contradicts the bound workspace
- ``daily_snapshots`` writes when the bound workspace is a private overlay
- archive reads that are not one validated source identity
- archive predicates on ``sha256``, ``r2_key``, or ``id`` (no global hash or
  key search)
- archive writes without a verified claim for the bound workspace
- checkpoint reads or writes for a thread owned by another workspace

Reads also stay inside the executor's existing 1 MiB response cap. Upserts
conflict on the source unique keys and return the stored id. Snapshot retries
that repeat the stored business columns do not stamp ``updated_at`` again,
because the packaged trigger stamps an update whose ``updated_at`` is unchanged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from digiquant.dashboard.overlay.persist import is_private_workspace
from digiquant.dashboard.tenancy import resolved_workspace_id

from .d1_codecs import SQLValue, decode_row, encode_column
from .d1_executor import BoundStatement, SQLExecutor

_READ_CAP = 500
_BATCH_CAP = 100
_PARAM_CAP = 100
_JSON_PREFIX = "source_key->>"

# Paths are package literals. Caller text is only a lookup key into this map.
_JSON_PATH = {
    "workspace_id": "$.workspace_id",
    "document_key": "$.document_key",
    "date": "$.date",
    "thread_id": "$.thread_id",
    "checkpoint_ns": "$.checkpoint_ns",
    "checkpoint_id": "$.checkpoint_id",
    "channel": "$.channel",
    "version": "$.version",
    "task_id": "$.task_id",
    "idx": "$.idx",
}
_JSON_ENCODE = {
    "workspace_id": ("documents", "workspace_id"),
    "document_key": ("documents", "document_key"),
    "date": ("documents", "date"),
    "thread_id": ("checkpoints", "thread_id"),
    "checkpoint_ns": ("checkpoints", "checkpoint_ns"),
    "checkpoint_id": ("checkpoints", "checkpoint_id"),
    "channel": ("checkpoint_blobs", "channel"),
    "version": ("checkpoint_blobs", "version"),
    "task_id": ("checkpoint_writes", "task_id"),
    "idx": ("checkpoint_writes", "idx"),
}
_ARCHIVE_SOURCES = {
    "documents": ("workspace_id", "document_key", "date"),
    "checkpoints": ("thread_id", "checkpoint_ns", "checkpoint_id"),
    "checkpoint_blobs": ("thread_id", "checkpoint_ns", "channel", "version"),
    "checkpoint_writes": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
}
_CHECKPOINT_TABLES = frozenset({"checkpoints", "checkpoint_blobs", "checkpoint_writes"})
_SPEC: dict[str, dict[str, tuple[str, ...]]] = {
    "documents": {
        "columns": (
            "id",
            "date",
            "title",
            "doc_type",
            "phase",
            "category",
            "segment",
            "sector",
            "run_type",
            "document_key",
            "content",
            "payload",
            "workspace_id",
        ),
        "pk": ("id",),
        "natural": ("workspace_id", "date", "document_key"),
        "conflict": ("workspace_id", "date", "document_key"),
        "required": ("id", "date", "title", "document_key", "workspace_id"),
        "mutable": (
            "title",
            "doc_type",
            "phase",
            "category",
            "segment",
            "sector",
            "run_type",
            "content",
            "payload",
        ),
        "blobs": (),
    },
    "daily_snapshots": {
        "columns": (
            "id",
            "date",
            "run_type",
            "baseline_date",
            "created_at",
            "updated_at",
            "snapshot",
            "digest_markdown",
        ),
        "pk": ("id",),
        "natural": ("date",),
        "conflict": ("date",),
        "required": ("id", "date", "run_type"),
        "mutable": ("run_type", "baseline_date", "snapshot", "digest_markdown", "updated_at"),
        "blobs": (),
    },
    "archive_objects": {
        "columns": (
            "id",
            "source_table",
            "source_key",
            "r2_key",
            "sha256",
            "size",
            "owner",
            "archived_at",
            "status",
        ),
        "pk": ("id",),
        "natural": ("r2_key",),
        "conflict": ("r2_key",),
        "required": ("source_table", "source_key", "r2_key", "sha256", "size"),
        "mutable": (
            "source_table",
            "source_key",
            "sha256",
            "size",
            "owner",
            "archived_at",
            "status",
        ),
        "blobs": (),
    },
    "checkpoints": {
        "columns": (
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            "parent_checkpoint_id",
            "type",
            "checkpoint",
            "metadata",
        ),
        "pk": ("thread_id", "checkpoint_ns", "checkpoint_id"),
        "natural": ("thread_id", "checkpoint_ns", "checkpoint_id"),
        "conflict": ("thread_id", "checkpoint_ns", "checkpoint_id"),
        "required": ("thread_id", "checkpoint_ns", "checkpoint_id", "checkpoint"),
        "mutable": ("parent_checkpoint_id", "type", "checkpoint", "metadata"),
        "blobs": (),
    },
    "checkpoint_blobs": {
        "columns": ("thread_id", "checkpoint_ns", "channel", "version", "type", "blob"),
        "pk": ("thread_id", "checkpoint_ns", "channel", "version"),
        "natural": ("thread_id", "checkpoint_ns", "channel", "version"),
        "conflict": ("thread_id", "checkpoint_ns", "channel", "version"),
        "required": ("thread_id", "checkpoint_ns", "channel", "version", "type"),
        "mutable": ("type", "blob"),
        "blobs": ("blob",),
    },
    "checkpoint_writes": {
        "columns": (
            "thread_id",
            "checkpoint_ns",
            "checkpoint_id",
            "task_id",
            "idx",
            "channel",
            "type",
            "blob",
            "task_path",
        ),
        "pk": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
        "natural": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
        "conflict": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx"),
        "required": ("thread_id", "checkpoint_ns", "checkpoint_id", "task_id", "idx", "channel"),
        "mutable": ("channel", "type", "blob", "task_path"),
        "blobs": ("blob",),
    },
}
_CONFLICT_TEXT = {
    "documents": "workspace_id,date,document_key",
    "daily_snapshots": "date",
    "archive_objects": "r2_key",
    "checkpoints": "thread_id,checkpoint_ns,checkpoint_id",
    "checkpoint_blobs": "thread_id,checkpoint_ns,channel,version",
    "checkpoint_writes": "thread_id,checkpoint_ns,checkpoint_id,task_id,idx",
}
_ALLOWED = frozenset(
    {"checkpoint_thread_owners", "archive_key_claims", "state", *(_JSON_PATH)}
    | set(_SPEC)
    | {column for spec in _SPEC.values() for column in spec["columns"]}
)


@dataclass(frozen=True)
class QueryResult:
    """Rows decoded through the column codec. ``data`` is always a list."""

    data: list[dict[str, object]]


def _q(name: str) -> str:
    if name not in _ALLOWED:
        raise ValueError("unsupported identifier")
    return '"' + name + '"'


def _clock() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _select_list(table: str, columns: tuple[str, ...]) -> str:
    parts: list[str] = []
    blobs = _SPEC[table]["blobs"]
    for column in columns:
        if column not in _SPEC[table]["columns"]:
            raise ValueError("unsupported identifier")
        quoted = _q(column)
        if column in blobs:
            parts.append(
                "CASE WHEN "
                + quoted
                + " IS NULL THEN NULL ELSE hex("
                + quoted
                + ') END AS "__dq_blob_hex__'
                + column
                + '"'
            )
        else:
            parts.append(quoted)
    return ", ".join(parts)


def _owner_sql(thread_expr: str) -> str:
    return (
        "EXISTS (SELECT 1 FROM "
        + _q("checkpoint_thread_owners")
        + " WHERE "
        + _q("thread_id")
        + " = "
        + thread_expr
        + " AND "
        + _q("workspace_id")
        + " = ?)"
    )


class D1MetadataClient:
    """Workspace-scoped adapter over one injected ``SQLExecutor``."""

    def __init__(self, executor: SQLExecutor, *, workspace_id: str) -> None:
        self._executor = executor
        self._workspace_id = str(resolved_workspace_id(workspace_id))

    def table(self, name: str) -> _Query:
        if type(name) is not str or name not in _SPEC:
            raise ValueError("unsupported table")
        return _Query(self, name)


@dataclass
class _Filter:
    column: str
    op: str
    value: object


class _Query:
    def __init__(self, client: D1MetadataClient, table: str) -> None:
        self._client = client
        self._table = table
        self._columns: tuple[str, ...] | None = None
        self._filters: list[_Filter] = []
        self._orders: list[tuple[str, bool]] = []
        self._limit: int | None = None
        self._range: tuple[int, int] | None = None
        self._mutation: tuple[str, object, str | None] | None = None

    def select(self, columns: str) -> _Query:
        if type(columns) is not str or not columns.strip():
            raise ValueError("unsupported identifier")
        if columns.strip() == "*":
            self._columns = _SPEC[self._table]["columns"]
            return self
        chosen: list[str] = []
        for part in columns.split(","):
            kind, name = self._ref(part.strip())
            if kind != "column":
                raise ValueError("unsupported identifier")
            chosen.append(name)
        if not chosen:
            raise ValueError("unsupported identifier")
        self._columns = tuple(chosen)
        return self

    def eq(self, column: str, value: object) -> _Query:
        self._ref(column)
        self._filters.append(_Filter(column, "eq", value))
        return self

    def in_(self, column: str, values: object) -> _Query:
        self._ref(column)
        if isinstance(values, (str, bytes)) or not isinstance(values, (list, tuple)):
            raise ValueError("unsupported identifier")
        self._filters.append(_Filter(column, "in", tuple(values)))
        return self

    def lt(self, column: str, value: object) -> _Query:
        self._ref(column)
        self._filters.append(_Filter(column, "lt", value))
        return self

    def gte(self, column: str, value: object) -> _Query:
        self._ref(column)
        self._filters.append(_Filter(column, "gte", value))
        return self

    def order(self, column: str, desc: bool = False) -> _Query:
        kind, name = self._ref(column)
        if kind != "column" or type(desc) is not bool:
            raise ValueError("unsupported identifier")
        self._orders.append((name, desc))
        return self

    def limit(self, count: int) -> _Query:
        if type(count) is not int or count < 0 or count > _READ_CAP:
            raise ValueError("read limit")
        self._limit = count
        return self

    def range(self, start: int, end: int) -> _Query:
        """Inclusive row window. ``end`` is included and the width stays <= 500."""
        if type(start) is not int or type(end) is not int or start < 0 or end < start:
            raise ValueError("inclusive range")
        if end - start + 1 > _READ_CAP:
            raise ValueError("inclusive range")
        self._range = (start, end)
        return self

    def insert(self, rows: dict[str, object] | list[dict[str, object]]) -> _Query:
        self._mutation = ("insert", self._rows(rows), None)
        return self

    def upsert(
        self,
        rows: dict[str, object] | list[dict[str, object]],
        on_conflict: str | None = None,
    ) -> _Query:
        if on_conflict is not None and on_conflict != _CONFLICT_TEXT[self._table]:
            raise ValueError("unsupported conflict target")
        self._mutation = ("upsert", self._rows(rows), on_conflict)
        return self

    def update(self, values: dict[str, object]) -> _Query:
        if type(values) is not dict:
            raise ValueError("unsupported mutation")
        self._mutation = ("update", values, None)
        return self

    def execute(self) -> QueryResult:
        if self._mutation is not None:
            if self._columns is not None or self._orders or self._limit is not None or self._range:
                raise ValueError("unsupported operation")
            kind, payload, _conflict = self._mutation
            if kind != "update" and self._filters:
                raise ValueError("unsupported operation")
            if kind == "update":
                if type(payload) is not dict:
                    raise ValueError("unsupported mutation")
                return self._execute_update(payload)
            if type(payload) is not list:
                raise ValueError("unsupported mutation")
            return self._execute_write(kind, payload)
        if self._columns is None:
            raise ValueError("select required")
        return self._execute_read()

    def _ref(self, raw: str) -> tuple[str, str]:
        if type(raw) is not str or not raw:
            raise ValueError("unsupported identifier")
        if raw.startswith(_JSON_PREFIX):
            field = raw[len(_JSON_PREFIX) :]
            if field not in _JSON_PATH or self._table != "archive_objects":
                raise ValueError("unsupported identifier")
            return ("json", field)
        if raw not in _SPEC[self._table]["columns"]:
            raise ValueError("unsupported identifier")
        return ("column", raw)

    def _rows(self, rows: object) -> list[dict[str, object]]:
        body: list[dict[str, object]]
        if type(rows) is dict:
            body = [rows]
        elif type(rows) is list and all(type(row) is dict for row in rows):
            body = rows
        else:
            raise ValueError("unsupported mutation")
        if not body or len(body) > _BATCH_CAP:
            raise ValueError("mutation batch limit")
        # Keep the caller's list. _execute_write checks its length again
        # immediately before any SQL, so a later append cannot slip past.
        return body

    def _encode_filter(self, kind: str, name: str, value: object) -> SQLValue:
        if kind == "json":
            table, column = _JSON_ENCODE[name]
            return encode_column(table, column, value)
        return encode_column(self._table, name, value)

    def _predicate(self, filt: _Filter, params: list[SQLValue]) -> str:
        kind, name = self._ref(filt.column)
        if kind == "json":
            expr = "json_extract(" + _q("source_key") + ", '" + _JSON_PATH[name] + "')"
        else:
            expr = _q(name)
        if filt.op == "in":
            if type(filt.value) is not tuple:
                raise ValueError("unsupported filter")
            if not filt.value:
                return "0"
            params.extend(self._encode_filter(kind, name, item) for item in filt.value)
            return expr + " IN (" + ", ".join("?" for _ in filt.value) + ")"
        if filt.op not in {"eq", "lt", "gte"}:
            raise ValueError("unsupported filter")
        params.append(self._encode_filter(kind, name, filt.value))
        operator = {"eq": "=", "lt": "<", "gte": ">="}[filt.op]
        return expr + " " + operator + " ?"

    def _window(self) -> tuple[int, int]:
        if self._limit is not None and self._range is not None:
            raise ValueError("limit and range together are unsupported")
        if self._range is not None:
            start, end = self._range
            return end - start + 1, start
        if self._limit is None:
            return _READ_CAP, 0
        return self._limit, 0

    def _execute_read(self) -> QueryResult:
        assert self._columns is not None
        self._guard_documents()
        if self._table == "archive_objects":
            self._guard_archive_read()
        if self._table in _CHECKPOINT_TABLES:
            self._guard_checkpoint_filters()
        params: list[SQLValue] = []
        where: list[str] = []
        if self._table == "documents":
            where.append(_q("workspace_id") + " = ?")
            params.append(self._client._workspace_id)
        if self._table in _CHECKPOINT_TABLES:
            where.append(_owner_sql(_q(self._table) + "." + _q("thread_id")))
            params.append(self._client._workspace_id)
        for filt in self._filters:
            where.append(self._predicate(filt, params))
        sql = "SELECT " + _select_list(self._table, self._columns) + " FROM " + _q(self._table)
        if where:
            sql += " WHERE " + " AND ".join(where)
        if self._orders:
            sql += " ORDER BY " + ", ".join(
                _q(column) + (" DESC" if desc else " ASC") for column, desc in self._orders
            )
        limit, offset = self._window()
        sql += " LIMIT ?"
        params.append(limit)
        if offset:
            sql += " OFFSET ?"
            params.append(offset)
        self._params(params)
        rows = self._client._executor.execute(sql, tuple(params))
        return QueryResult([decode_row(self._table, row) for row in rows])

    def _guard_documents(self) -> None:
        if self._table != "documents":
            return
        for filt in self._filters:
            kind, name = self._ref(filt.column)
            if kind != "column" or name != "workspace_id":
                continue
            if filt.op not in {"eq", "in"}:
                raise ValueError("document scope contradicts the bound workspace")
            values = filt.value if filt.op == "in" and type(filt.value) is tuple else (filt.value,)
            if not values:
                raise ValueError("document scope contradicts the bound workspace")
            for value in values:
                if str(resolved_workspace_id(value)) != self._client._workspace_id:
                    raise ValueError("document scope contradicts the bound workspace")

    def _guard_archive_read(self) -> None:
        source: str | None = None
        found: dict[str, object] = {}
        for filt in self._filters:
            kind, name = self._ref(filt.column)
            if kind == "column":
                if name != "source_table" or filt.op != "eq" or type(filt.value) is not str:
                    raise ValueError("archive hash or key search is not allowed")
                if source is not None or filt.value not in _ARCHIVE_SOURCES:
                    raise ValueError("archive read requires one source identity")
                source = filt.value
                continue
            if filt.op != "eq":
                raise ValueError("archive identity must be an exact match")
            found[name] = filt.value
        if source is None:
            raise ValueError("archive read requires a validated source identity")
        for field in _ARCHIVE_SOURCES[source]:
            if field == "workspace_id":
                continue
            if field not in found:
                raise ValueError("archive read requires a validated source identity")
        if source == "documents":
            given = found.get("workspace_id")
            if given is None:
                self._filters.append(
                    _Filter(_JSON_PREFIX + "workspace_id", "eq", self._client._workspace_id)
                )
            elif str(resolved_workspace_id(given)) != self._client._workspace_id:
                raise ValueError("foreign archive identity")
            return
        thread = found.get("thread_id")
        if type(thread) is not str:
            raise ValueError("foreign checkpoint thread")
        self._require_owner(thread)

    def _guard_checkpoint_filters(self) -> None:
        for filt in self._filters:
            kind, name = self._ref(filt.column)
            if kind != "column" or name != "thread_id" or filt.op not in {"eq", "in"}:
                continue
            values = filt.value if filt.op == "in" else (filt.value,)
            if type(values) is not tuple:
                values = (values,)
            for value in values:
                if type(value) is not str:
                    raise ValueError("foreign checkpoint thread")
                self._require_owner(value)

    def _require_owner(self, thread_id: str) -> None:
        rows = self._client._executor.execute(
            "SELECT "
            + _q("workspace_id")
            + " FROM "
            + _q("checkpoint_thread_owners")
            + " WHERE "
            + _q("thread_id")
            + " = ?",
            (thread_id,),
        )
        if len(rows) != 1 or rows[0].get("workspace_id") != self._client._workspace_id:
            raise ValueError("foreign checkpoint thread")

    def _prepare(self, raw: dict[str, object], *, partial: bool) -> dict[str, SQLValue]:
        if self._table == "daily_snapshots" and is_private_workspace(self._client._workspace_id):
            raise ValueError("daily_snapshots writes are refused for a private workspace")
        row = dict(raw)
        if self._table == "documents" and not partial:
            if "workspace_id" in row and row["workspace_id"] is not None:
                if str(resolved_workspace_id(row["workspace_id"])) != self._client._workspace_id:
                    raise ValueError("document scope contradicts the bound workspace")
            row["workspace_id"] = self._client._workspace_id
            if "id" not in row:
                row["id"] = str(uuid4())
        if self._table == "daily_snapshots" and not partial and "id" not in row:
            row["id"] = str(uuid4())
            stamp = _clock()
            row.setdefault("created_at", stamp)
            row.setdefault("updated_at", stamp)
        encoded: dict[str, SQLValue] = {}
        for key, value in row.items():
            if key not in _SPEC[self._table]["columns"]:
                raise ValueError("unsupported identifier")
            if partial and key in set(_SPEC[self._table]["pk"]) | set(
                _SPEC[self._table]["natural"]
            ):
                raise ValueError("primary key is immutable")
            if partial and key == "workspace_id":
                raise ValueError("document scope contradicts the bound workspace")
            encoded[key] = encode_column(self._table, key, value)
        if not partial:
            missing = [key for key in _SPEC[self._table]["required"] if key not in encoded]
            if missing:
                raise ValueError("mutation requires the full primary or natural key")
        return encoded

    def _execute_write(self, kind: str, rows: list[dict[str, object]]) -> QueryResult:
        if not rows or len(rows) > _BATCH_CAP:
            raise ValueError("mutation batch limit")
        prepared = [self._prepare(row, partial=False) for row in rows]
        if self._table == "daily_snapshots" and kind == "upsert" and len(prepared) == 1:
            existing = self._snapshot(prepared[0]["date"])
            if existing is not None and _same_snapshot(existing, prepared[0]):
                return QueryResult([decode_row(self._table, existing)])
            if existing is not None:
                prepared[0]["updated_at"] = _clock()
        for encoded in prepared:
            if self._table == "archive_objects":
                self._require_claim(encoded)
            elif self._table in _CHECKPOINT_TABLES:
                thread = encoded.get("thread_id")
                if type(thread) is not str:
                    raise ValueError("foreign checkpoint thread")
                self._require_owner(thread)
        statements = [self._write_statement(kind, encoded) for encoded in prepared]
        return QueryResult(self._finish(statements))

    def _execute_update(self, values: dict[str, object]) -> QueryResult:
        if self._table == "daily_snapshots" and is_private_workspace(self._client._workspace_id):
            raise ValueError("daily_snapshots writes are refused for a private workspace")
        self._guard_documents()
        encoded = self._prepare(values, partial=True)
        if not encoded:
            raise ValueError("unsupported mutation")
        keys = self._update_keys()
        if self._table in _CHECKPOINT_TABLES:
            thread = dict(keys).get("thread_id")
            if type(thread) is not str:
                raise ValueError("mutation requires the full primary or natural key")
            self._require_owner(thread)
        if self._table == "archive_objects":
            self._require_update_claim(keys, encoded)
        params: list[SQLValue] = list(encoded.values())
        assignments = ", ".join(_q(column) + " = ?" for column in encoded)
        # The key check above only proves a full key was supplied. Every
        # caller predicate still belongs in the WHERE, including a second
        # equality and any lt/gte/in_ guard.
        where = [self._predicate(filt, params) for filt in self._filters]
        sql = "UPDATE " + _q(self._table) + " SET " + assignments + " WHERE " + " AND ".join(where)
        if self._table == "documents":
            sql += " AND " + _q("workspace_id") + " = ?"
            params.append(self._client._workspace_id)
        if self._table in _CHECKPOINT_TABLES:
            sql += " AND " + _owner_sql(_q("thread_id"))
            params.append(self._client._workspace_id)
        sql += " RETURNING " + _select_list(self._table, _SPEC[self._table]["columns"])
        self._params(params)
        return QueryResult(self._finish([BoundStatement(sql, tuple(params))]))

    def _update_keys(self) -> list[tuple[str, object]]:
        found: dict[str, object] = {}
        for filt in self._filters:
            kind, name = self._ref(filt.column)
            if kind != "column" or filt.op != "eq":
                continue
            found[name] = filt.value
        if self._table == "documents":
            found["workspace_id"] = self._client._workspace_id
        spec = _SPEC[self._table]
        if all(name in found for name in spec["pk"]):
            chosen = spec["pk"]
        elif all(name in found for name in spec["natural"]):
            chosen = spec["natural"]
        else:
            raise ValueError("mutation requires the full primary or natural key")
        return [(name, found[name]) for name in chosen]

    def _write_statement(self, kind: str, encoded: dict[str, SQLValue]) -> BoundStatement:
        columns = [column for column in _SPEC[self._table]["columns"] if column in encoded]
        params: list[SQLValue] = [encoded[column] for column in columns]
        quoted = ", ".join(_q(column) for column in columns)
        places = ", ".join("?" for _ in columns)
        sql = "INSERT INTO " + _q(self._table) + " (" + quoted + ") "
        if self._table in _CHECKPOINT_TABLES:
            sql += "SELECT " + places + " WHERE " + _owner_sql("?")
            thread = encoded["thread_id"]
            if type(thread) is not str:
                raise ValueError("foreign checkpoint thread")
            params.append(thread)
            params.append(self._client._workspace_id)
        else:
            sql += "VALUES (" + places + ")"
        if kind == "upsert":
            mutable = [column for column in _SPEC[self._table]["mutable"] if column in encoded]
            if not mutable:
                mutable = [columns[0]]
            assignments = ", ".join(_q(column) + " = excluded." + _q(column) for column in mutable)
            conflict = ", ".join(_q(column) for column in _SPEC[self._table]["conflict"])
            sql += " ON CONFLICT (" + conflict + ") DO UPDATE SET " + assignments
            if self._table in _CHECKPOINT_TABLES:
                sql += " WHERE " + _owner_sql("excluded." + _q("thread_id"))
                params.append(self._client._workspace_id)
        sql += " RETURNING " + _select_list(self._table, _SPEC[self._table]["columns"])
        self._params(params)
        return BoundStatement(sql, tuple(params))

    def _finish(self, statements: list[BoundStatement]) -> list[dict[str, object]]:
        if len(statements) == 1:
            groups = [self._client._executor.execute(statements[0].sql, statements[0].params)]
        else:
            groups = self._client._executor.batch(statements)
        decoded: list[dict[str, object]] = []
        for group in groups:
            if len(group) != 1:
                raise ValueError("metadata mutation matched no row")
            decoded.append(decode_row(self._table, group[0]))
        return decoded

    def _snapshot(self, day: SQLValue) -> dict[str, SQLValue] | None:
        rows = self._client._executor.execute(
            "SELECT "
            + _select_list("daily_snapshots", _SPEC["daily_snapshots"]["columns"])
            + " FROM "
            + _q("daily_snapshots")
            + " WHERE "
            + _q("date")
            + " = ?",
            (day,),
        )
        if not rows:
            return None
        return rows[0]

    def _require_claim(self, encoded: dict[str, SQLValue]) -> None:
        source_table = encoded.get("source_table")
        source_key = encoded.get("source_key")
        if type(source_table) is not str or source_table not in _ARCHIVE_SOURCES:
            raise ValueError("archive write requires a verified claim")
        if type(source_key) is not str:
            raise ValueError("archive write requires a verified claim")
        identity = json.loads(source_key)
        if type(identity) is not dict:
            raise ValueError("archive write requires a verified claim")
        for field in _ARCHIVE_SOURCES[source_table]:
            if field not in identity:
                raise ValueError("archive write requires a validated source identity")
        if source_table == "documents":
            if identity.get("workspace_id") != self._client._workspace_id:
                raise ValueError("foreign archive identity")
        else:
            thread = identity.get("thread_id")
            if type(thread) is not str:
                raise ValueError("foreign checkpoint thread")
            self._require_owner(thread)
        rows = self._client._executor.execute(
            "SELECT 1 AS ok FROM "
            + _q("archive_key_claims")
            + " WHERE "
            + _q("r2_key")
            + " = ? AND "
            + _q("workspace_id")
            + " = ? AND "
            + _q("source_table")
            + " = ? AND "
            + _q("source_key")
            + " = ? AND "
            + _q("sha256")
            + " = ? AND "
            + _q("size")
            + " = ? AND "
            + _q("state")
            + " = 'verified'",
            (
                encoded["r2_key"],
                self._client._workspace_id,
                source_table,
                source_key,
                encoded["sha256"],
                encoded["size"],
            ),
        )
        if not rows:
            raise ValueError("archive write requires a verified claim")

    def _require_update_claim(
        self, keys: list[tuple[str, object]], encoded: dict[str, SQLValue]
    ) -> None:
        # An update still has to land on a verified claim. Read the target row
        # only after the caller named its full key, then require the claim.
        where = " AND ".join(_q(column) + " = ?" for column, _value in keys)
        params = [encode_column(self._table, column, value) for column, value in keys]
        rows = self._client._executor.execute(
            "SELECT "
            + _select_list("archive_objects", _SPEC["archive_objects"]["columns"])
            + " FROM "
            + _q("archive_objects")
            + " WHERE "
            + where,
            tuple(params),
        )
        if len(rows) != 1:
            raise ValueError("archive write requires a verified claim")
        current = dict(rows[0])
        current.update(encoded)
        self._require_claim(current)

    def _params(self, params: list[SQLValue]) -> None:
        if len(params) > _PARAM_CAP:
            raise ValueError("parameter limit")


def _same_snapshot(stored: dict[str, SQLValue], encoded: dict[str, SQLValue]) -> bool:
    return all(
        stored.get(column) == encoded.get(column)
        for column in ("run_type", "baseline_date", "snapshot", "digest_markdown")
    )


__all__ = ["D1MetadataClient", "QueryResult"]
