"""Explicit persistence composition; inputs are borrowed and schema is caller-applied."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from digiquant.ops.checkpoint_archive import StorageBackend

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

    from digiquant.research.supabase_io import SupabaseClient, SupabaseConfig

from .d1 import D1MetadataClient
from .d1_executor import SQLExecutor, SQLiteExecutor
from .d1_schema import schema_digest, schema_sql

SCHEMA_V1_SHA256 = "bf6b6ecd816a8f28fd6fb49a6488c3bceb3fd46e286edb8619153840bb2c34cc"


@dataclass(frozen=True)
class PersistenceBundle:
    """Borrowed client, redacting saver and archive store. close releases no inputs."""

    client: SupabaseClient | D1MetadataClient | None
    checkpointer: BaseCheckpointSaver | None = None
    archive_store: StorageBackend | None = None

    def close(self) -> None:
        """No owned handles: the caller retains responsibility for every input."""

    def __enter__(self) -> PersistenceBundle:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _structure(executor: SQLExecutor) -> dict[tuple[str, str], object]:
    rows = executor.execute(
        "SELECT type, name, tbl_name, sql FROM sqlite_master "
        "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name",
        (),
    )
    result: dict[tuple[str, str], object] = {}
    for row in rows:
        kind, name = str(row["type"]), str(row["name"])
        if name == "workspaces":
            continue
        # Catalog names remain bound values in table-valued PRAGMA queries.
        if kind == "table":
            result[("columns", name)] = executor.execute(
                "SELECT * FROM pragma_table_info(?)", (name,)
            )
            result[("foreign_keys", name)] = executor.execute(
                "SELECT * FROM pragma_foreign_key_list(?)", (name,)
            )
            indexes = executor.execute("SELECT * FROM pragma_index_list(?)", (name,))
            result[("indexes", name)] = indexes
            for index in indexes:
                index_name = str(index["name"])
                result[("index_info", index_name)] = executor.execute(
                    "SELECT * FROM pragma_index_xinfo(?)", (index_name,)
                )
        result[(kind, name)] = row
    return result


def _validate(executor: SQLExecutor) -> None:
    if schema_digest() != SCHEMA_V1_SHA256:
        raise ValueError("packaged schema digest does not match version 1")
    if executor.execute("SELECT * FROM pragma_foreign_keys", ()) != [{"foreign_keys": 1}]:
        raise ValueError("foreign keys must be enabled")
    parent = executor.execute("SELECT * FROM pragma_table_info('workspaces')", ())
    keys = [row for row in parent if row["pk"]]
    if len(keys) != 1 or keys[0]["name"] != "id" or keys[0]["type"].upper() != "TEXT":
        raise ValueError("workspaces requires a single TEXT primary key named id")
    # An isolated reference catalog supplies version-1 expectations, never job state.
    # Only this disposable connection is owned here; the target is read-only.
    reference = sqlite3.connect(":memory:")
    try:
        reference.executescript("CREATE TABLE workspaces (id TEXT PRIMARY KEY);" + schema_sql())
        expected = _structure(SQLiteExecutor(reference))
    finally:
        reference.close()
    actual = _structure(executor)
    for key, value in expected.items():
        if actual.get(key) != value:
            raise ValueError("persistence schema does not match version 1")
    # Additional indexes/triggers on owned tables can alter writer semantics.
    tables = {name for kind, name in expected if kind == "table"}
    for key, value in actual.items():
        if key not in expected and isinstance(value, dict) and value.get("tbl_name") in tables:
            raise ValueError("unexpected persistence schema object")


def build_persistence(
    *,
    backend: Literal["supabase", "d1", "sqlite"],
    workspace_id: str,
    executor: SQLExecutor | None = None,
    connection: sqlite3.Connection | None = None,
    archive_store: StorageBackend | None = None,
    supabase_config: SupabaseConfig | None = None,
) -> PersistenceBundle:
    """Validate and compose; never provision, discover cloud config or fall back."""
    if backend == "supabase":
        from digiquant.data.store import client
        from digiquant.research import supabase_io

        legacy = (
            client.build_digiquant_client()
            if supabase_config is None
            else supabase_io.build_client(supabase_config)
        )
        return PersistenceBundle(legacy, archive_store=archive_store)
    if backend not in ("d1", "sqlite"):
        raise ValueError("unsupported persistence backend")
    if archive_store is None:
        raise ValueError("archive_store is required")
    if executor is not None and connection is not None:
        raise ValueError("supply executor or connection, not both")
    if connection is not None:
        if backend != "sqlite":
            raise ValueError("connection requires sqlite backend")
        executor = SQLiteExecutor(connection)
    if executor is None:
        raise ValueError("executor is required")
    from digigraph.graph.mcp_checkpoint_redact import McpTokenRedactingCheckpointer

    from digiquant.ops.archive_publication import ObjectPublisher
    from digiquant.ops.d1_checkpointer import D1CheckpointSaver

    if not callable(McpTokenRedactingCheckpointer):
        raise RuntimeError("checkpoint redaction wrapper unavailable")
    _validate(executor)
    metadata = D1MetadataClient(executor, workspace_id=workspace_id)
    metadata.archive_publisher = ObjectPublisher(executor, archive_store, workspace_id=workspace_id)
    saver = D1CheckpointSaver(executor, archive_store, workspace_id=workspace_id)
    return PersistenceBundle(metadata, McpTokenRedactingCheckpointer(saver), archive_store)
