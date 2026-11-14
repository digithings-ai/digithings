"""Task 5: D1 checkpoint saver and strict resume helper.

Metadata is SQLite. Objects are FileBackend and the existing FakeR2 double.
This file does not start Wrangler and does not set D1_LOCAL_TEST.
"""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict
from uuid import uuid4

import pytest
from digiquant.dashboard.tenancy import house_workspace_id, system_workspace_id
from digiquant.data.store.d1_executor import (
    BoundStatement,
    CommitOutcomeUnknown,
    ExecutorError,
    SQLiteExecutor,
)
from digiquant.data.store.d1_schema import schema_sql
from digiquant.ops.checkpoint_archive import FileBackend
from digiquant.ops.checkpoint_resume import CheckpointResumeError, resume_graph
from digiquant.ops.d1_checkpointer import (
    CheckpointConflictError,
    CheckpointCorruptionError,
    CheckpointOwnershipError,
    CheckpointScanError,
    D1CheckpointSaver,
)
from langchain_core.messages import HumanMessage

from tests.dq.data.conftest_d1 import sql_statements
from tests.dq.data.test_r2_history import FakeR2

pytestmark = pytest.mark.unit


class SyntheticState(TypedDict, total=False):
    a_count: int
    b_count: int
    cutoff: str
    pin: str
    publication: str
    note: Any


HOUSE = str(house_workspace_id())
SYSTEM = str(system_workspace_id())
PRIVATE = "33333333-3333-4333-8333-333333333333"
TOKEN = "mcp-secret-token"
TS = "2024-05-06T07:08:09.123456+00:00"
ROOT = Path(__file__).resolve().parents[3]
PYTHON = "/Users/chrisstefan/Code/digithings/.venv/bin/python"


def _database(path: Path) -> tuple[sqlite3.Connection, SQLiteExecutor]:
    # LangGraph submits saver calls to its pool. This fixture owns the
    # connection; the saver does not open one and does not offload work.
    connection = sqlite3.connect(path, timeout=30, check_same_thread=False)
    executor = SQLiteExecutor(connection)
    present = {
        str(row["name"])
        for row in executor.execute("SELECT name FROM sqlite_master WHERE type = 'table'", ())
    }
    if "workspaces" not in present:
        executor.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)", ())
    if "checkpoints" not in present:
        for statement in sql_statements(schema_sql()):
            executor.execute(statement, ())
    for workspace in (HOUSE, SYSTEM, PRIVATE):
        executor.execute(
            "INSERT INTO workspaces (id) SELECT ? WHERE NOT EXISTS "
            "(SELECT 1 FROM workspaces WHERE id = ?)",
            (workspace, workspace),
        )
    return connection, executor


def _store(path: Path, kind: str) -> Any:
    if kind == "file":
        return FileBackend(path / "objects")
    if kind == "fake":
        return FakeR2()
    raise AssertionError(kind)


def _open(
    path: Path, kind: str = "file"
) -> tuple[sqlite3.Connection, SQLiteExecutor, Any, D1CheckpointSaver]:
    connection, executor = _database(path / "meta.sqlite")
    store = _store(path, kind)
    saver = D1CheckpointSaver(executor, store, workspace_id=HOUSE)
    return connection, executor, store, saver


def _config(thread: str = "thread-58", ns: str = "", parent: str | None = None) -> dict[str, Any]:
    configurable: dict[str, Any] = {"thread_id": thread, "checkpoint_ns": ns}
    if parent is not None:
        configurable["checkpoint_id"] = parent
    return {"configurable": configurable}


def _checkpoint(
    checkpoint_id: str,
    values: dict[str, Any],
    versions: dict[str, Any],
    *,
    ts: str = TS,
) -> dict[str, Any]:
    return {
        "v": 1,
        "id": checkpoint_id,
        "ts": ts,
        "channel_values": values,
        "channel_versions": versions,
        "versions_seen": {},
        "updated_channels": None,
    }


def _put(
    saver: D1CheckpointSaver,
    checkpoint_id: str = "cp-1",
    values: dict[str, Any] | None = None,
    versions: dict[str, Any] | None = None,
    *,
    thread: str = "thread-58",
    ns: str = "",
    parent: str | None = None,
    metadata: dict[str, Any] | None = None,
    ts: str = TS,
) -> dict[str, Any]:
    if values is None:
        values = {"note": b"\x00\xff"}
    if versions is None:
        versions = {"note": 1}
    return saver.put(
        _config(thread, ns, parent),
        _checkpoint(checkpoint_id, values, versions, ts=ts),
        {"source": "loop", "step": 1} if metadata is None else metadata,
        versions,
    )


class _Recording:
    """Record statement order and optionally fail the publication batch."""

    def __init__(self, inner: SQLiteExecutor) -> None:
        self.inner = inner
        self.events: list[tuple[str, str]] = []
        self.batches: list[tuple[str, ...]] = []
        self.mode: str | None = None

    def execute(self, sql: str, params: object) -> list[dict[str, object]]:
        return self.batch((BoundStatement(sql, tuple(params)),))[0]  # type: ignore[arg-type]

    def batch(self, statements: object) -> list[list[dict[str, object]]]:
        batch = tuple(statements)  # type: ignore[arg-type]
        publishing = any('INSERT INTO "checkpoints"' in statement.sql for statement in batch)
        if publishing and self.mode == "rollback":
            self.mode = None
            self.events.append(("rollback", "checkpoints"))
            raise ExecutorError("batch", "statement-or-result")
        result = self.inner.batch(batch)
        self.batches.append(tuple(statement.sql for statement in batch))
        self.events.append(("batch", " ".join(statement.sql[:40] for statement in batch)))
        if publishing and self.mode == "lose":
            self.mode = None
            raise CommitOutcomeUnknown("batch", "commit")
        return result


class _Counting:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.puts: list[tuple[str, bytes]] = []

    def put(self, key: str, data: bytes) -> None:
        self.puts.append((key, bytes(data)))
        self.inner.put(key, data)

    def get(self, key: str) -> bytes:
        return self.inner.get(key)

    def delete(self, key: str) -> None:
        self.inner.delete(key)

    def list_keys(self, prefix: str) -> list[str]:
        return self.inner.list_keys(prefix)


def _owners(executor: SQLiteExecutor) -> list[dict[str, object]]:
    return executor.execute(
        'SELECT "thread_id", "workspace_id" FROM "checkpoint_thread_owners" ORDER BY "thread_id"',
        (),
    )


def _checkpoints(executor: SQLiteExecutor) -> list[dict[str, object]]:
    return executor.execute(
        'SELECT "thread_id", "checkpoint_ns", "checkpoint_id", "parent_checkpoint_id", "type", '
        '"checkpoint", "metadata" FROM "checkpoints" ORDER BY "checkpoint_id"',
        (),
    )


@pytest.mark.parametrize("kind", ["file", "fake"])
def test_typed_values_round_trip_and_preserve_json_ts(tmp_path: Path, kind: str) -> None:
    """Bytes, datetime, UUID, and messages stay typed. The JSON ts is the original string."""
    connection, executor, store, saver = _open(tmp_path, kind)
    try:
        moment = datetime(2026, 11, 14, 12, 30, tzinfo=timezone.utc)
        identifier = uuid4()
        message = HumanMessage(content="hello")
        values = {
            "raw": b"\x00\xff",
            "when": moment,
            "who": identifier,
            "said": message,
        }
        versions = {"raw": 1, "when": 2, "who": 3, "said": 4}
        original = _checkpoint("cp-typed", values, versions)
        _put(saver, "cp-typed", values, versions)
        assert original["channel_values"]["raw"] == b"\x00\xff"
        loaded = saver.get_tuple(_config())
        assert loaded is not None
        restored = loaded.checkpoint["channel_values"]
        assert restored["raw"] == b"\x00\xff"
        assert restored["when"] == moment
        assert restored["who"] == identifier
        assert isinstance(restored["said"], HumanMessage)
        assert restored["said"].content == "hello"
        assert all(
            type(restored_version) is int
            for restored_version in loaded.checkpoint["channel_versions"].values()
        )
        stored = _checkpoints(executor)[0]
        assert stored["type"] == "dq-inline-v1"
        envelope = json.loads(str(stored["checkpoint"]))
        assert envelope["format"] == 1
        assert envelope["ts"] == TS
        body = saver.serde.loads_typed((envelope["serde_type"], base64.b64decode(envelope["data"])))
        assert body["ts"] == TS
        assert "channel_values" not in body
        assert body["channel_versions"]["raw"] == 1
        rows = executor.execute(
            'SELECT "channel", "version", "type" FROM "checkpoint_blobs" ORDER BY "channel"',
            (),
        )
        assert {row["channel"]: row["version"] for row in rows} == {
            "raw": "1",
            "when": "2",
            "who": "3",
            "said": "4",
        }
        assert saver.serde.pickle_fallback is False
        assert store is not None
    finally:
        connection.close()


@pytest.mark.parametrize("kind", ["file", "fake"])
def test_absent_channel_is_omitted_and_empty_bytes_remain(tmp_path: Path, kind: str) -> None:
    connection, _executor, _store, saver = _open(tmp_path, kind)
    try:
        _put(
            saver,
            "cp-empty",
            {"kept": b"", "nothing": None},
            {"kept": 1, "nothing": 1, "gone": 1},
        )
        loaded = saver.get_tuple(_config())
        assert loaded is not None
        values = loaded.checkpoint["channel_values"]
        assert "gone" not in values
        assert values["kept"] == b""
        assert values["nothing"] is None
    finally:
        connection.close()


def test_metadata_filters_before_latest_and_limit(tmp_path: Path) -> None:
    connection, _executor, _store, saver = _open(tmp_path)
    try:
        for checkpoint_id, step, source in (
            ("a", 1, "input"),
            ("m", 2, "loop"),
            ("z", 3, "loop"),
        ):
            _put(
                saver,
                checkpoint_id,
                {"note": checkpoint_id.encode()},
                {"note": step},
                metadata={"step": step, "source": source},
            )
        latest = saver.get_tuple(_config())
        assert latest is not None
        assert latest.checkpoint["id"] == "z"
        selected = list(saver.list(_config(parent="a")))
        assert [item.checkpoint["id"] for item in selected] == ["a"]
        before = list(
            saver.list(
                _config(),
                before={
                    "configurable": {
                        "thread_id": "thread-58",
                        "checkpoint_ns": "",
                        "checkpoint_id": "m",
                    }
                },
            )
        )
        assert [item.checkpoint["id"] for item in before] == ["a"]
        looped = list(saver.list(_config(), filter={"source": "loop"}))
        assert [item.checkpoint["id"] for item in looped] == ["z", "m"]
        limited = list(saver.list(_config(), limit=1))
        assert [item.checkpoint["id"] for item in limited] == ["z"]
        with pytest.raises(ValueError):
            list(saver.list(_config(), filter={"step": {"$gt": 1}}))
    finally:
        connection.close()


def test_list_is_workspace_scoped_and_namespace_aware(tmp_path: Path) -> None:
    connection, executor, store, house = _open(tmp_path)
    private = D1CheckpointSaver(executor, store, workspace_id=PRIVATE)
    try:
        _put(house, "h", {"note": b"house"}, {"note": 1}, thread="house-thread", ns="")
        _put(house, "alpha", {"note": b"alpha"}, {"note": 2}, thread="house-thread", ns="alpha")
        _put(house, "beta", {"note": b"beta"}, {"note": 3}, thread="house-thread", ns="beta")
        _put(private, "p", {"note": b"private"}, {"note": 1}, thread="private-thread")
        visible = list(house.list(None))
        assert {item.config["configurable"]["thread_id"] for item in visible} == {"house-thread"}
        alpha = house.get_tuple(_config("house-thread", "alpha"))
        assert alpha is not None
        assert alpha.checkpoint["channel_values"]["note"] == b"alpha"
        empty_ns = house.get_tuple(_config("house-thread", ""))
        assert empty_ns is not None
        assert empty_ns.checkpoint["id"] == "h"
        names = list(house.list({"configurable": {"thread_id": "house-thread"}}))
        assert {item.config["configurable"]["checkpoint_ns"] for item in names} == {
            "",
            "alpha",
            "beta",
        }
        assert {row["workspace_id"] for row in _owners(executor)} == {HOUSE, PRIVATE}
    finally:
        connection.close()


def test_special_writes_replace_and_ordinary_writes_keep_task_path(tmp_path: Path) -> None:
    connection, executor, store, saver = _open(tmp_path)
    counting = _Counting(store)
    saver = D1CheckpointSaver(executor, counting, workspace_id=HOUSE)
    try:
        saved = _put(saver, "cp-w")
        saver.put_writes(saved, [("note", b"one"), ("other", b"two")], "task-b", "path/b")
        saver.put_writes(saved, [("note", b"three")], "task-a", "path/a")
        puts_after_ordinary = len(counting.puts)
        saver.put_writes(saved, [("note", b"changed")], "task-b", "path/changed")
        assert len(counting.puts) == puts_after_ordinary
        saver.put_writes(saved, [("__error__", "first")], "task-b", "err/old")
        assert len(counting.puts) == puts_after_ordinary
        saver.put_writes(saved, [("__error__", "second")], "task-b", "err/new")
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert loaded.pending_writes == [
            ("task-a", "note", b"three"),
            ("task-b", "__error__", "second"),
            ("task-b", "note", b"one"),
            ("task-b", "other", b"two"),
        ]
        paths = executor.execute(
            'SELECT "task_id", "idx", "channel", "task_path", "blob" FROM "checkpoint_writes" '
            'ORDER BY "task_id", "idx"',
            (),
        )
        by_key = {(row["task_id"], row["idx"]): row for row in paths}
        assert by_key[("task-b", 0)]["task_path"] == "path/b"
        assert by_key[("task-b", 0)]["blob"] is None
        assert by_key[("task-b", -1)]["task_path"] == "err/new"
        assert by_key[("task-b", -1)]["blob"] is not None
        assert by_key[("task-a", 0)]["task_path"] == "path/a"
    finally:
        connection.close()


def test_different_namespace_cannot_claim_the_same_write_key(tmp_path: Path) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    connection, executor, store, saver = _open(tmp_path)
    counting = _Counting(store)
    saver = D1CheckpointSaver(executor, counting, workspace_id=HOUSE)
    try:
        first = _put(saver, "cp-w", {}, {}, thread="thread-58", ns="alpha")
        _put(saver, "cp-w", {}, {}, thread="thread-58", ns="beta")
        saver.put_writes(first, [("note", b"alpha")], "task", "path")
        recorded = len(counting.puts)
        beta = dict(first)
        beta["configurable"] = dict(first["configurable"])
        beta["configurable"]["checkpoint_ns"] = "beta"
        with pytest.raises(ArchiveConflictError):
            saver.put_writes(beta, [("note", b"alpha")], "task", "path")
        assert len(counting.puts) == recorded
    finally:
        connection.close()


def test_parent_must_share_thread_namespace_and_owner(tmp_path: Path) -> None:
    connection, executor, store, saver = _open(tmp_path)
    try:
        parent = _put(saver, "parent", thread="thread-a", ns="alpha")
        parent_id = parent["configurable"]["checkpoint_id"]
        with pytest.raises(CheckpointConflictError):
            _put(saver, "child", thread="thread-a", ns="alpha", parent="missing-parent")
        with pytest.raises(CheckpointConflictError):
            _put(saver, "child", thread="thread-a", ns="beta", parent=parent_id)
        with pytest.raises(CheckpointConflictError):
            _put(saver, "child", thread="thread-b", ns="alpha", parent=parent_id)
        child = _put(
            saver,
            "child",
            {"note": b"child"},
            {"note": 2},
            thread="thread-a",
            ns="alpha",
            parent=parent_id,
        )
        loaded = saver.get_tuple(child)
        assert loaded is not None
        assert loaded.parent_config is not None
        assert loaded.parent_config["configurable"]["checkpoint_id"] == parent_id
        assert loaded.parent_config["configurable"]["checkpoint_ns"] == "alpha"
        private = D1CheckpointSaver(executor, store, workspace_id=PRIVATE)
        with pytest.raises(CheckpointOwnershipError):
            _put(private, "foreign", thread="thread-a", ns="alpha", parent=parent_id)
        assert [row["checkpoint_id"] for row in _checkpoints(executor)] == ["child", "parent"]
    finally:
        connection.close()


def test_thread_owner_race_lets_one_workspace_write(tmp_path: Path) -> None:
    setup, _executor = _database(tmp_path / "meta.sqlite")
    setup.close()
    barrier = threading.Barrier(2)
    results: list[tuple[str, str]] = []

    def attempt(workspace: str) -> None:
        connection = sqlite3.connect(tmp_path / "meta.sqlite", timeout=30)
        executor = SQLiteExecutor(connection)
        saver = D1CheckpointSaver(
            executor, FileBackend(tmp_path / "objects"), workspace_id=workspace
        )
        barrier.wait()
        try:
            _put(saver, "raced", {"note": workspace.encode()}, {"note": 1}, thread="shared-thread")
            results.append(("ok", workspace))
        except CheckpointOwnershipError:
            results.append(("err", workspace))
        finally:
            connection.close()

    workers = [
        threading.Thread(target=attempt, args=(workspace,)) for workspace in (HOUSE, PRIVATE)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
    assert [worker.is_alive() for worker in workers] == [False, False]
    assert sorted(outcome for outcome, _workspace in results) == ["err", "ok"]
    connection = sqlite3.connect(tmp_path / "meta.sqlite", timeout=30)
    executor = SQLiteExecutor(connection)
    try:
        owners = _owners(executor)
        assert len(owners) == 1
        winner = str(owners[0]["workspace_id"])
        store = FileBackend(tmp_path / "objects")
        saver = D1CheckpointSaver(executor, store, workspace_id=winner)
        loaded = saver.get_tuple(_config("shared-thread"))
        assert loaded is not None
        assert loaded.checkpoint["channel_values"]["note"] == winner.encode()
        assert len(_checkpoints(executor)) == 1
    finally:
        connection.close()


def test_get_list_and_delete_do_not_claim_or_drop_owner(tmp_path: Path) -> None:
    connection, executor, store, saver = _open(tmp_path)
    counting = _Counting(store)
    saver = D1CheckpointSaver(executor, counting, workspace_id=HOUSE)
    try:
        assert saver.get_tuple(_config("missing")) is None
        assert list(saver.list(None)) == []
        saver.delete_thread("missing")
        assert _owners(executor) == []
        saved = _put(saver, "cp-del", {"note": b"keep"})
        assert len(counting.puts) >= 1
        objects_before = len(counting.puts)
        claims_before = executor.execute('SELECT COUNT(*) AS n FROM "archive_key_claims"', ())[0][
            "n"
        ]
        saver.delete_thread("thread-58")
        assert _checkpoints(executor) == []
        assert executor.execute('SELECT COUNT(*) AS n FROM "checkpoint_blobs"', ())[0]["n"] == 0
        assert executor.execute('SELECT COUNT(*) AS n FROM "checkpoint_writes"', ())[0]["n"] == 0
        assert _owners(executor) == [{"thread_id": "thread-58", "workspace_id": HOUSE}]
        assert (
            executor.execute('SELECT COUNT(*) AS n FROM "archive_key_claims"', ())[0]["n"]
            == claims_before
        )
        assert len(counting.puts) == objects_before
        assert saver.get_tuple(saved) is None
        private = D1CheckpointSaver(executor, counting, workspace_id=PRIVATE)
        with pytest.raises(CheckpointOwnershipError):
            private.delete_thread("thread-58")
        assert _owners(executor) == [{"thread_id": "thread-58", "workspace_id": HOUSE}]
    finally:
        connection.close()


def test_unowned_rows_fail_closed(tmp_path: Path) -> None:
    connection, executor, _store, saver = _open(tmp_path)
    try:
        executor.execute('DROP TRIGGER "checkpoint_blobs_owner_insert"', ())
        executor.execute(
            'INSERT INTO "checkpoint_blobs" '
            '("thread_id", "checkpoint_ns", "channel", "version", "type", "blob") '
            "VALUES ('imported', '', 'note', '1', 'bytes', ?)",
            (b"secret",),
        )
        with pytest.raises(CheckpointOwnershipError):
            saver.get_tuple(_config("imported"))
        with pytest.raises(CheckpointOwnershipError):
            _put(saver, "later", thread="imported")
        assert _owners(executor) == []
        remaining = executor.execute(
            'SELECT "blob" FROM "checkpoint_blobs" WHERE "thread_id" = ?',
            ("imported",),
        )
        assert remaining[0]["blob"] == b"secret"
    finally:
        connection.close()


def test_version_alias_and_oversize_reject_before_mutation(tmp_path: Path) -> None:
    connection, executor, store, saver = _open(tmp_path)
    counting = _Counting(store)
    saver = D1CheckpointSaver(executor, counting, workspace_id=HOUSE)
    try:
        _put(saver, "cp-int", {"note": b"a"}, {"note": 1})
        puts = len(counting.puts)
        with pytest.raises(CheckpointConflictError):
            _put(saver, "cp-str", {"note": b"b"}, {"note": "1"})
        assert len(counting.puts) == puts
        assert [row["checkpoint_id"] for row in _checkpoints(executor)] == ["cp-int"]

        with pytest.raises(ValueError):
            _put(
                saver,
                "cp-huge-meta",
                {"note": b"a"},
                {"note": 2},
                metadata={"source": "loop", "blob": "x" * 80_000},
            )
        with pytest.raises(ValueError):
            saver.put(
                _config(),
                _checkpoint(
                    "cp-huge-body",
                    {"note": b"a"},
                    {"note": 2},
                    ts=TS,
                )
                | {"versions_seen": {"node": {"note": "y" * 80_000}}},
                {},
                {"note": 2},
            )
        saved = _put(saver, "cp-special", {"note": b"a"}, {"note": 3}, thread="other-thread")
        with pytest.raises(ValueError):
            saver.put_writes(saved, [("__error__", b"\xff" * (64 * 1024 + 1))], "task", "")
        with pytest.raises(ValueError):
            _put(
                saver,
                "cp-object",
                {"note": b"\x00" * (16 * 1024 * 1024 + 1)},
                {"note": 1},
                thread="big-thread",
            )
        assert (
            executor.execute(
                'SELECT COUNT(*) AS n FROM "checkpoints" WHERE "checkpoint_id" LIKE ?',
                ("cp-huge%",),
            )[0]["n"]
            == 0
        )
        assert (
            executor.execute(
                'SELECT COUNT(*) AS n FROM "checkpoints" WHERE "checkpoint_id" = ?',
                ("cp-object",),
            )[0]["n"]
            == 0
        )
        assert (
            executor.execute(
                'SELECT COUNT(*) AS n FROM "checkpoint_thread_owners" WHERE "thread_id" = ?',
                ("big-thread",),
            )[0]["n"]
            == 0
        )
        writes = executor.execute(
            'SELECT COUNT(*) AS n FROM "checkpoint_writes" WHERE "checkpoint_id" = ?',
            (saved["configurable"]["checkpoint_id"],),
        )[0]["n"]
        assert writes == 0
    finally:
        connection.close()


def test_exact_raw_cap_includes_the_type_frame(tmp_path: Path) -> None:
    """A 16 MiB serde payload stays legal after the type frame is prepended."""
    connection, _executor, _store, saver = _open(tmp_path)
    try:
        payload = b"\x00" * (16 * 1024 * 1024)
        saved = _put(saver, "cp-exact", {"note": payload}, {"note": 1}, thread="exact")
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert loaded.checkpoint["channel_values"]["note"] == payload
        saver.put_writes(saved, [("blob", payload)], "task", "")
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert ("task", "blob", payload) in loaded.pending_writes
    finally:
        connection.close()


def test_special_write_limit_is_the_base64_size(tmp_path: Path) -> None:
    """The inline cap is the base64 envelope, measured before the type frame."""
    connection, executor, _store, saver = _open(tmp_path)
    try:
        saved = _put(saver, "cp-cap")
        with pytest.raises(ValueError, match="inline write limit"):
            saver.put_writes(saved, [("__error__", b"\xff" * (50 * 1024))], "task", "")
        assert executor.execute('SELECT COUNT(*) AS n FROM "checkpoint_writes"', ())[0]["n"] == 0
        exact = b"\xff" * 49152
        assert len(base64.b64encode(exact)) == 64 * 1024
        saver.put_writes(saved, [("__error__", exact)], "task", "")
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert loaded.pending_writes == [("task", "__error__", exact)]
    finally:
        connection.close()


def test_four_max_special_writes_commit_together(tmp_path: Path) -> None:
    """Four writes at the base64 cap stay under the 1 MiB SQL preflight."""
    connection, executor, _store, saver = _open(tmp_path)
    try:
        saved = _put(saver, "cp-cap")
        payload = b"\xff" * 49152
        saver.put_writes(
            saved,
            [
                ("__error__", payload),
                ("__scheduled__", payload),
                ("__interrupt__", payload),
                ("__resume__", payload),
            ],
            "task",
            "path",
        )
        assert executor.execute('SELECT COUNT(*) AS n FROM "checkpoint_writes"', ())[0]["n"] == 4
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert [item[1:] for item in loaded.pending_writes] == [
            ("__resume__", payload),
            ("__interrupt__", payload),
            ("__scheduled__", payload),
            ("__error__", payload),
        ]
    finally:
        connection.close()


def _stored_objects(store: Any) -> dict[str, bytes]:
    return {key: store.get(key) for key in store.list_keys("")}


def test_serializer_tag_swap_is_resume_corruption(tmp_path: Path) -> None:
    connection, executor, store, saver = _open(tmp_path)
    try:
        saved = _put(saver, "cp-tag", {"note": {"n": 1}}, {"note": 1})
        row = executor.execute(
            'SELECT "type", "blob" FROM "checkpoint_blobs" WHERE "channel" = ?',
            ("note",),
        )[0]
        assert row["type"] == "msgpack"
        assert row["blob"] is None
        objects = _stored_objects(store)
        assert objects
        executor.execute(
            'UPDATE "checkpoint_blobs" SET "type" = ? WHERE "channel" = ?',
            ("bytes", "note"),
        )
        with pytest.raises(CheckpointCorruptionError, match="channel type"):
            saver.get_tuple(saved)
        assert _stored_objects(store) == objects
        executor.execute(
            'UPDATE "checkpoint_blobs" SET "type" = ? WHERE "channel" = ?',
            ("msgpack", "note"),
        )
        restored = saver.get_tuple(saved)
        assert restored is not None
        assert restored.checkpoint["channel_values"]["note"] == {"n": 1}

        saver.put_writes(saved, [("result", {"n": 2})], "task", "")
        write = executor.execute(
            'SELECT "type", "blob" FROM "checkpoint_writes" WHERE "channel" = ?',
            ("result",),
        )[0]
        assert write["type"] == "msgpack"
        assert write["blob"] is None
        objects = _stored_objects(store)
        executor.execute(
            'UPDATE "checkpoint_writes" SET "type" = ? WHERE "channel" = ?',
            ("bytes", "result"),
        )
        with pytest.raises(CheckpointCorruptionError, match="channel type"):
            saver.get_tuple(saved)
        assert _stored_objects(store) == objects

        executor.execute('DELETE FROM "checkpoint_writes"', ())
        clean = saver.get_tuple(saved)
        assert clean is not None
        assert clean.pending_writes == []
        saver.put_writes(saved, [("__error__", {"n": 3})], "task", "")
        inline = executor.execute(
            'SELECT "type", "blob" FROM "checkpoint_writes" WHERE "channel" = ?',
            ("__error__",),
        )[0]
        assert inline["type"] == "msgpack"
        assert inline["blob"].startswith(b"dq1\nmsgpack\n")
        blob = inline["blob"]
        executor.execute(
            'UPDATE "checkpoint_writes" SET "type" = ? WHERE "channel" = ?',
            ("bytes", "__error__"),
        )
        with pytest.raises(CheckpointCorruptionError, match="channel type"):
            saver.get_tuple(saved)
        assert (
            executor.execute(
                'SELECT "blob" FROM "checkpoint_writes" WHERE "channel" = ?',
                ("__error__",),
            )[0]["blob"]
            == blob
        )
        executor.execute(
            'UPDATE "checkpoint_writes" SET "type" = ? WHERE "channel" = ?',
            ("msgpack", "__error__"),
        )
        loaded = saver.get_tuple(saved)
        assert loaded is not None
        assert loaded.pending_writes == [("task", "__error__", {"n": 3})]
    finally:
        connection.close()


def _legacy_document(checkpoint_id: str, *, document_id: str | None = None) -> dict[str, Any]:
    return {
        "v": 1,
        "id": checkpoint_id if document_id is None else document_id,
        "ts": TS,
        "channel_values": {"note": "hello"},
        "channel_versions": {"note": 1, "raw": 2},
        "versions_seen": {},
        "updated_channels": None,
    }


def _insert_owned_checkpoint(
    executor: SQLiteExecutor,
    thread: str,
    checkpoint_id: str,
    document: dict[str, Any],
    metadata: dict[str, Any],
    *,
    source: str | None,
    blob: tuple[str, str, str, bytes] | None = None,
) -> None:
    executor.execute(
        'INSERT INTO "checkpoint_thread_owners" ("thread_id", "workspace_id") VALUES (?, ?)',
        (thread, HOUSE),
    )
    executor.execute(
        'INSERT INTO "checkpoints" ('
        '"thread_id", "checkpoint_ns", "checkpoint_id", "parent_checkpoint_id", '
        '"type", "checkpoint", "metadata") VALUES (?, ?, ?, ?, ?, ?, ?)',
        (thread, "", checkpoint_id, None, source, json.dumps(document), json.dumps(metadata)),
    )
    if blob is not None:
        channel, version, serde_type, data = blob
        executor.execute(
            'INSERT INTO "checkpoint_blobs" '
            '("thread_id", "checkpoint_ns", "channel", "version", "type", "blob") '
            "VALUES (?, '', ?, ?, ?, ?)",
            (thread, channel, version, serde_type, data),
        )


def _checkpoint_text(executor: SQLiteExecutor, thread: str) -> dict[str, object]:
    return executor.execute(
        'SELECT "type", "checkpoint", "metadata" FROM "checkpoints" WHERE "thread_id" = ?',
        (thread,),
    )[0]


def test_legacy_json_checkpoints_are_read_without_conversion(tmp_path: Path) -> None:
    connection, executor, _store, saver = _open(tmp_path)
    try:
        metadata = {"source": "input", "step": 4}
        raw = ("raw", "2", "bytes", b"\x00\xff")
        _insert_owned_checkpoint(
            executor,
            "legacy",
            "cp-legacy",
            _legacy_document("cp-legacy"),
            metadata,
            source=None,
            blob=raw,
        )
        _insert_owned_checkpoint(
            executor,
            "legacy-json",
            "cp-legacy-json",
            _legacy_document("cp-legacy-json"),
            metadata,
            source="json",
            blob=raw,
        )
        _insert_owned_checkpoint(
            executor,
            "legacy-msgpack",
            "cp-legacy-msgpack",
            _legacy_document("cp-legacy-msgpack"),
            metadata,
            source="msgpack",
        )
        _insert_owned_checkpoint(
            executor,
            "legacy-envelope",
            "cp-legacy-envelope",
            {
                "format": 1,
                "serde_type": "json",
                "data": base64.b64encode(b"{}").decode("ascii"),
                "ts": TS,
            },
            metadata,
            source="json",
        )
        _insert_owned_checkpoint(
            executor,
            "legacy-id",
            "cp-legacy-id",
            _legacy_document("cp-legacy-id", document_id="cp-other"),
            metadata,
            source=None,
        )
        _insert_owned_checkpoint(
            executor,
            "legacy-missing",
            "cp-legacy-missing",
            {
                "v": 1,
                "id": "cp-legacy-missing",
                "ts": TS,
                "channel_values": {},
                "channel_versions": {"note": 1},
                "versions_seen": {},
                "updated_channels": None,
            },
            metadata,
            source=None,
        )
        owners = len(_owners(executor))
        before = {
            thread: _checkpoint_text(executor, thread)
            for thread in (
                "legacy",
                "legacy-json",
                "legacy-msgpack",
                "legacy-envelope",
                "legacy-id",
                "legacy-missing",
            )
        }

        loaded = saver.get_tuple(_config("legacy"))
        assert loaded is not None
        assert loaded.checkpoint["channel_values"]["note"] == "hello"
        assert loaded.checkpoint["channel_values"]["raw"] == b"\x00\xff"
        assert loaded.metadata["step"] == 4
        listed = list(saver.list(_config("legacy"), filter={"step": 4}))
        assert [item.checkpoint["id"] for item in listed] == ["cp-legacy"]
        typed = saver.get_tuple(_config("legacy-json"))
        assert typed is not None
        assert typed.checkpoint["channel_values"]["raw"] == b"\x00\xff"
        with pytest.raises(CheckpointCorruptionError, match="format"):
            saver.get_tuple(_config("legacy-msgpack"))
        with pytest.raises(CheckpointCorruptionError, match="format"):
            saver.get_tuple(_config("legacy-envelope"))
        with pytest.raises(CheckpointCorruptionError, match="format"):
            saver.get_tuple(_config("legacy-id"))
        with pytest.raises(CheckpointCorruptionError, match="missing channel"):
            saver.get_tuple(_config("legacy-missing"))

        assert len(_owners(executor)) == owners
        after = {thread: _checkpoint_text(executor, thread) for thread in before}
        assert after == before
        assert before["legacy"]["type"] is None
        assert before["legacy-json"]["type"] == "json"
    finally:
        connection.close()


def test_unresolved_channel_rejects_before_publication(tmp_path: Path) -> None:
    connection, executor, store, _saver = _open(tmp_path)
    counting = _Counting(store)
    saver = D1CheckpointSaver(executor, counting, workspace_id=HOUSE)
    try:
        with pytest.raises(CheckpointConflictError, match="unresolved channel"):
            saver.put(
                _config("unresolved"),
                _checkpoint("cp-unresolved", {}, {"note": 1}),
                {"source": "loop", "step": 1},
                {},
            )
        assert _checkpoints(executor) == []
        assert _owners(executor) == []
        assert counting.puts == []
    finally:
        connection.close()


def test_scan_cap_errors_instead_of_truncating(tmp_path: Path) -> None:
    connection, _executor, _store, saver = _open(tmp_path)
    try:
        for index in range(501):
            _put(saver, f"{index:04d}", {}, {})
        with pytest.raises(CheckpointScanError):
            list(saver.list(_config()))
    finally:
        connection.close()


def test_replay_rollback_and_lost_ack(tmp_path: Path) -> None:
    connection, executor, store, _saver = _open(tmp_path)
    recording = _Recording(executor)
    counting = _Counting(store)
    saver = D1CheckpointSaver(recording, counting, workspace_id=HOUSE)  # type: ignore[arg-type]
    try:
        recording.mode = "rollback"
        with pytest.raises(ExecutorError):
            _put(saver, "cp-replay", {"note": b"same"}, {"note": 1})
        assert _checkpoints(executor) == []
        recording.mode = None
        first = _put(saver, "cp-replay", {"note": b"same"}, {"note": 1})
        puts = len(counting.puts)
        second = _put(saver, "cp-replay", {"note": b"same"}, {"note": 1})
        assert second["configurable"]["checkpoint_id"] == first["configurable"]["checkpoint_id"]
        assert len(counting.puts) == puts
        with pytest.raises(CheckpointConflictError):
            _put(saver, "cp-replay", {"note": b"other"}, {"note": 1})
        assert saver.get_tuple(first).checkpoint["channel_values"]["note"] == b"same"  # type: ignore[union-attr]

        fresh = D1CheckpointSaver(recording, counting, workspace_id=HOUSE)  # type: ignore[arg-type]
        recording.mode = "lose"
        lost = _put(fresh, "cp-lost", {"note": b"acked"}, {"note": 1}, thread="lost-thread")
        assert lost["configurable"]["checkpoint_id"] == "cp-lost"
        again = _put(fresh, "cp-lost", {"note": b"acked"}, {"note": 1}, thread="lost-thread")
        assert again == lost
        with pytest.raises(CheckpointConflictError):
            _put(fresh, "cp-lost", {"note": b"diverged"}, {"note": 1}, thread="lost-thread")
        text = executor.execute(
            'SELECT "checkpoint" FROM "checkpoints" WHERE "checkpoint_id" = ?',
            ("cp-lost",),
        )[0]["checkpoint"]
        executor.execute('DELETE FROM "checkpoint_blobs" WHERE "thread_id" = ?', ("lost-thread",))
        with pytest.raises(CheckpointCorruptionError):
            _put(fresh, "cp-lost", {"note": b"acked"}, {"note": 1}, thread="lost-thread")
        assert (
            executor.execute(
                'SELECT "checkpoint" FROM "checkpoints" WHERE "checkpoint_id" = ?',
                ("cp-lost",),
            )[0]["checkpoint"]
            == text
        )
    finally:
        connection.close()


def test_publication_batch_rechecks_owner_after_puts(tmp_path: Path) -> None:
    connection, executor, store, _saver = _open(tmp_path)
    recording = _Recording(executor)
    counting = _Counting(store)
    saver = D1CheckpointSaver(recording, counting, workspace_id=HOUSE)  # type: ignore[arg-type]
    try:
        _put(saver, "cp-batch", {"note": b"body"}, {"note": 1})
        assert counting.puts
        published = [
            batch
            for batch in recording.batches
            if any('INSERT INTO "checkpoints"' in sql for sql in batch)
        ]
        assert len(published) == 1
        sql = "\n".join(published[0])
        assert "checkpoint_thread_owners" in sql
        assert 'INSERT INTO "checkpoint_blobs"' in sql
        assert 'INSERT INTO "archive_objects"' in sql
        assert recording.batches.index(published[0]) > 0
    finally:
        connection.close()


def test_async_get_tuple_raises_not_implemented(tmp_path: Path) -> None:
    connection, _executor, _store, saver = _open(tmp_path)
    try:
        with pytest.raises(NotImplementedError):
            asyncio.run(saver.aget_tuple(_config()))
    finally:
        connection.close()


def test_get_next_version_is_the_integer_increment(tmp_path: Path) -> None:
    connection, _executor, _store, saver = _open(tmp_path)
    try:
        assert saver.get_next_version(None, None) == 1
        assert saver.get_next_version(1, None) == 2
        with pytest.raises(NotImplementedError):
            saver.get_next_version("1", None)
    finally:
        connection.close()


def test_redaction_wrapper_persists_mcp_identity_without_token(tmp_path: Path) -> None:
    from digigraph.graph.mcp_checkpoint_redact import McpTokenRedactingCheckpointer

    connection, executor, store, inner = _open(tmp_path, "fake")
    try:
        wrapped = McpTokenRedactingCheckpointer(inner)
        values = {
            "mcp_servers": [
                {"id": "s", "url": "https://mcp.example/mcp", "token": TOKEN, "auth": "bearer"}
            ]
        }
        saved = wrapped.put(
            _config(),
            _checkpoint("cp-mcp", values, {"mcp_servers": 1}),
            {"source": "loop", "step": 1},
            {"mcp_servers": 1},
        )
        wrapped.put_writes(
            saved,
            [("mcp_servers", [{"id": "s", "url": "https://mcp.example/mcp", "token": TOKEN}])],
            "task-1",
            "path",
        )
        loaded = inner.get_tuple(saved)
        assert loaded is not None
        stored = loaded.checkpoint["channel_values"]["mcp_servers"][0]
        assert stored["id"] == "s"
        assert stored["url"] == "https://mcp.example/mcp"
        assert "token" not in stored
        assert stored["auth"] == "bearer"
        pending = loaded.pending_writes or []
        assert pending[0][1] == "mcp_servers"
        assert pending[0][2][0]["url"] == "https://mcp.example/mcp"
        assert "token" not in pending[0][2][0]
        raw = b"".join(store.objects.values())
        assert TOKEN.encode() not in raw
        checkpoint_text = executor.execute('SELECT "checkpoint" FROM "checkpoints"', ())[0][
            "checkpoint"
        ]
        assert TOKEN not in str(checkpoint_text)
    finally:
        connection.close()


def test_resume_rejects_missing_corrupt_foreign_and_unknown_checkpoint(tmp_path: Path) -> None:
    from digigraph.graph.pipeline_builder import NodeSpec, PipelinePhase, build_pipeline

    connection, executor, store, saver = _open(tmp_path)
    calls: list[str] = []

    def node_a(state: dict[str, Any]) -> dict[str, Any]:
        calls.append("A")
        return {"a_count": state.get("a_count", 0) + 1}

    graph = build_pipeline(
        SyntheticState,
        [PipelinePhase("a", [NodeSpec("A", node_a)])],
        checkpointer=saver,
    )
    try:
        with pytest.raises(CheckpointResumeError):
            resume_graph(graph, checkpointer=saver, config=_config("empty"))
        assert calls == []
        saved = _put(saver, "cp-live", {"note": b"body"}, {"note": 1}, thread="live")
        with pytest.raises(CheckpointResumeError):
            resume_graph(
                graph,
                checkpointer=saver,
                config=_config("live", parent="missing-checkpoint"),
            )
        assert calls == []
        private = D1CheckpointSaver(executor, store, workspace_id=PRIVATE)
        private_graph = build_pipeline(
            SyntheticState,
            [PipelinePhase("a", [NodeSpec("A", node_a)])],
            checkpointer=private,
        )
        with pytest.raises(CheckpointOwnershipError):
            resume_graph(private_graph, checkpointer=private, config=_config("live"))
        assert calls == []
        for key in store.list_keys("checkpoints/"):
            path = store.root / key
            path.write_bytes(b"corrupted")
        with pytest.raises(CheckpointCorruptionError):
            resume_graph(graph, checkpointer=saver, config=saved)
        assert calls == []
    finally:
        connection.close()


def run_graph_child(payload: dict[str, str]) -> None:
    """Subprocess entry: crash after A, or resume the same store."""
    from digigraph.graph.pipeline_builder import NodeSpec, PipelinePhase, build_pipeline

    root = Path(payload["root"])
    fail_flag = Path(payload["fail_flag"])
    connection, executor = _database(Path(payload["database"]))
    saver = D1CheckpointSaver(executor, FileBackend(root), workspace_id=HOUSE)

    def node_a(state: dict[str, Any]) -> dict[str, Any]:
        return {
            "a_count": int(state.get("a_count", 0)) + 1,
            "cutoff": "2026-11-14T00:00:00Z",
            "pin": "pinned-state",
        }

    def node_b(state: dict[str, Any]) -> dict[str, Any]:
        if fail_flag.exists():
            raise RuntimeError("b failed")
        return {"b_count": int(state.get("b_count", 0)) + 1, "publication": "published"}

    graph = build_pipeline(
        SyntheticState,
        [
            PipelinePhase("a", [NodeSpec("A", node_a)]),
            PipelinePhase("b", [NodeSpec("B", node_b)]),
        ],
        checkpointer=saver,
    )
    config = _config(payload["thread"])
    initial = {"a_count": 0, "b_count": 0, "cutoff": "", "pin": "", "publication": ""}
    if payload["mode"] == "crash":
        graph.invoke(initial, config)
        return
    result = resume_graph(graph, checkpointer=saver, config=config)
    Path(payload["output"]).write_text(json.dumps(result), encoding="utf-8")
    connection.close()


def _spawn_graph(payload: dict[str, str]) -> subprocess.CompletedProcess[str]:
    env = {
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": f"{ROOT}:{ROOT}/digiquant/src:{ROOT}/digibase/src:{ROOT}/digigraph/src:{ROOT}/digillm/src",
        "PATH": "/usr/bin:/bin",
    }
    script = (
        "import json, sys\n"
        "from importlib.machinery import SourceFileLoader\n"
        "module = SourceFileLoader('task5_graph', sys.argv[1]).load_module()\n"
        "module.run_graph_child(json.loads(sys.argv[2]))\n"
    )
    return subprocess.run(
        [PYTHON, "-c", script, str(Path(__file__).resolve()), json.dumps(payload)],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )


def test_subprocess_resume_retries_b_and_matches_baseline(tmp_path: Path) -> None:
    database = tmp_path / "meta.sqlite"
    objects = tmp_path / "objects"
    fail_flag = tmp_path / "fail-b"
    fail_flag.write_text("1", encoding="utf-8")
    output = tmp_path / "resumed.json"
    baseline_output = tmp_path / "baseline.json"
    common = {"root": str(objects), "database": str(database), "fail_flag": str(fail_flag)}
    crashed = _spawn_graph({**common, "mode": "crash", "thread": "job", "output": str(output)})
    assert crashed.returncode != 0
    assert "b failed" in crashed.stderr
    fail_flag.unlink()
    resumed = _spawn_graph({**common, "mode": "resume", "thread": "job", "output": str(output)})
    assert resumed.returncode == 0, resumed.stderr
    uninterrupted = _spawn_graph(
        {
            **common,
            "mode": "crash",
            "thread": "baseline",
            "output": str(baseline_output),
            "fail_flag": str(tmp_path / "absent"),
        }
    )
    assert uninterrupted.returncode == 0, uninterrupted.stderr
    connection, _executor, _store, saver = _open_existing(database, objects)
    try:
        saved = saver.get_tuple(_config("baseline"))
        assert saved is not None
        values = saved.checkpoint["channel_values"]
        resumed_state = json.loads(output.read_text(encoding="utf-8"))
        assert resumed_state["a_count"] == 1
        assert resumed_state["b_count"] == 1
        assert resumed_state["cutoff"] == values["cutoff"] == "2026-11-14T00:00:00Z"
        assert resumed_state["pin"] == values["pin"] == "pinned-state"
        assert resumed_state["publication"] == values["publication"] == "published"
        assert all(
            type(version) is int for version in saved.checkpoint["channel_versions"].values()
        )
    finally:
        connection.close()


def _open_existing(
    database: Path, objects: Path
) -> tuple[sqlite3.Connection, SQLiteExecutor, FileBackend, D1CheckpointSaver]:
    connection = sqlite3.connect(database, timeout=30)
    executor = SQLiteExecutor(connection)
    store = FileBackend(objects)
    return connection, executor, store, D1CheckpointSaver(executor, store, workspace_id=HOUSE)


if __name__ == "__main__":
    run_graph_child(json.loads(sys.argv[1]))
