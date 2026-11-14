"""Task 4: safe object publication and guarded legacy archival.

FileBackend and the existing FakeR2 double are the object stores. Metadata
is the SQLite executor. No local D1, network, or cloud call.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from pathlib import Path

import pytest
from digiquant.dashboard.tenancy import house_workspace_id, system_workspace_id
from digiquant.data.store.d1_codecs import encode_column
from digiquant.data.store.d1_executor import BoundStatement, CommitOutcomeUnknown
from digiquant.data.store.d1_schema import schema_sql
from digiquant.ops.checkpoint_archive import (
    ArchiveManifest,
    ArchiveVerifyError,
    FileBackend,
    UnsafeKeyError,
    archive_documents,
    archive_thread,
    blob_key,
    compress_payload,
    document_key,
    read_archived_document,
)

from tests.dq.data.conftest_d1 import sql_statements
from tests.dq.data.test_r2_history import FakeR2

pytestmark = pytest.mark.unit

HOUSE = str(house_workspace_id())
SYSTEM = str(system_workspace_id())
PRIVATE = "33333333-3333-4333-8333-333333333333"
THREAD = "thread-58"


class CountingStore:
    """Count puts and gets. The inner store keeps the bytes."""

    def __init__(self, inner: object) -> None:
        self.inner = inner
        self.puts: list[tuple[str, bytes]] = []
        self.gets: list[str] = []

    def put(self, key: str, data: bytes) -> None:
        self.puts.append((key, bytes(data)))
        self.inner.put(key, data)  # type: ignore[attr-defined]

    def get(self, key: str) -> bytes:
        self.gets.append(key)
        return self.inner.get(key)  # type: ignore[attr-defined]

    def delete(self, key: str) -> None:
        self.inner.delete(key)  # type: ignore[attr-defined]

    def list_keys(self, prefix: str) -> list[str]:
        return self.inner.list_keys(prefix)  # type: ignore[attr-defined]


class CorruptGet:
    """Return bad bytes on get number ``nth`` (1-based). Stored bytes stay."""

    def __init__(self, inner: object, nth: int = 1) -> None:
        self.inner = inner
        self.nth = nth
        self.reads = 0
        self.puts: list[tuple[str, bytes]] = []

    def put(self, key: str, data: bytes) -> None:
        self.puts.append((key, bytes(data)))
        self.inner.put(key, data)  # type: ignore[attr-defined]

    def get(self, key: str) -> bytes:
        data = self.inner.get(key)  # type: ignore[attr-defined]
        self.reads += 1
        if self.reads == self.nth:
            return b"\x00corrupt"
        return data

    def delete(self, key: str) -> None:
        self.inner.delete(key)  # type: ignore[attr-defined]

    def list_keys(self, prefix: str) -> list[str]:
        return self.inner.list_keys(prefix)  # type: ignore[attr-defined]


class ScriptedExecutor:
    """Delegate to a real executor, then fail or mutate selected statements."""

    def __init__(self, inner: object) -> None:
        self.inner = inner
        self.fail_pointer = False
        self.lose_pointer_ack = False
        self.fail_null = False
        self.change_blob: tuple[str, bytes] | None = None
        self.before_null = None
        self.after_document_read = None

    def execute(self, sql: str, params: object) -> list[dict[str, object]]:
        return self.batch((BoundStatement(sql, tuple(params)),))[0]  # type: ignore[arg-type]

    def batch(self, statements: object) -> list[list[dict[str, object]]]:
        batch = tuple(statements)  # type: ignore[arg-type]
        if self.before_null is not None and any(_null_update(statement.sql) for statement in batch):
            hook = self.before_null
            self.before_null = None
            hook()
        if self.change_blob and any(_null_update(statement.sql) for statement in batch):
            thread_id, blob = self.change_blob
            self.change_blob = None
            self.inner.execute(  # type: ignore[attr-defined]
                'UPDATE "checkpoint_blobs" SET "blob" = ? WHERE "thread_id" = ?',
                (blob, thread_id),
            )
        if self.fail_pointer and any(_pointer_insert(statement.sql) for statement in batch):
            self.fail_pointer = False
            raise RuntimeError("registry failure")
        if self.fail_null and any(_null_update(statement.sql) for statement in batch):
            self.fail_null = False
            raise RuntimeError("null failure")
        result = self.inner.batch(batch)  # type: ignore[attr-defined]
        if self.lose_pointer_ack and any(_pointer_insert(statement.sql) for statement in batch):
            self.lose_pointer_ack = False
            raise CommitOutcomeUnknown("batch", "commit")
        if self.after_document_read is not None and any(
            _document_payload_select(statement.sql) for statement in batch
        ):
            hook = self.after_document_read
            self.after_document_read = None
            hook()
        return result


def _pointer_insert(sql: str) -> bool:
    compact = " ".join(sql.split()).lower()
    return compact.startswith('insert into "archive_objects"')


def _null_update(sql: str) -> bool:
    compact = " ".join(sql.split()).lower()
    return compact.startswith("update") and ("blob" in compact or "payload" in compact)


def _document_payload_select(sql: str) -> bool:
    compact = " ".join(sql.split()).lower()
    return compact.startswith("select") and 'from "documents"' in compact and '"payload"' in compact


def _open(path: str | Path) -> tuple[sqlite3.Connection, object]:
    from digiquant.data.store.d1_executor import SQLiteExecutor

    connection = sqlite3.connect(path, timeout=5)
    executor = SQLiteExecutor(connection)
    present = {
        row["name"]
        for row in executor.execute("SELECT name FROM sqlite_master WHERE type = 'table'", ())
    }
    if "workspaces" not in present:
        executor.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)", ())
    if "documents" not in present:
        for statement in sql_statements(schema_sql()):
            executor.execute(statement, ())
    for workspace in (HOUSE, SYSTEM, PRIVATE):
        executor.execute(
            "INSERT INTO workspaces (id) SELECT ? WHERE NOT EXISTS "
            "(SELECT 1 FROM workspaces WHERE id = ?)",
            (workspace, workspace),
        )
    return connection, executor


def _bind(executor: object, store: object, workspace: str = HOUSE) -> tuple[object, object]:
    from digiquant.data.store.d1 import D1MetadataClient
    from digiquant.ops.archive_publication import ObjectPublisher

    client = D1MetadataClient(executor, workspace_id=workspace)
    publisher = ObjectPublisher(executor, store, workspace_id=workspace)
    client.archive_publisher = publisher
    return client, publisher


def _own(executor: object, thread_id: str = THREAD, workspace: str = HOUSE) -> None:
    executor.execute(  # type: ignore[attr-defined]
        'INSERT INTO "checkpoint_thread_owners" ("thread_id", "workspace_id") VALUES (?, ?)',
        (thread_id, workspace),
    )


def _blob(
    executor: object,
    *,
    thread_id: str = THREAD,
    namespace: str = "",
    channel: str = "phase",
    version: str = "v1",
    blob: bytes = b"live-blob",
    type_: str = "json",
) -> None:
    executor.execute(  # type: ignore[attr-defined]
        'INSERT INTO "checkpoint_blobs" '
        '("thread_id", "checkpoint_ns", "channel", "version", "type", "blob") '
        "VALUES (?, ?, ?, ?, ?, ?)",
        (thread_id, namespace, channel, version, type_, blob),
    )


def _write(
    executor: object,
    *,
    thread_id: str = THREAD,
    namespace: str = "",
    checkpoint_id: str = "cp",
    task_id: str = "task",
    idx: int = 0,
    channel: str = "ch",
    blob: bytes = b"live-write",
) -> None:
    executor.execute(  # type: ignore[attr-defined]
        'INSERT INTO "checkpoint_writes" ("thread_id", "checkpoint_ns", "checkpoint_id", '
        '"task_id", "idx", "channel", "type", "blob") VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (thread_id, namespace, checkpoint_id, task_id, idx, channel, "json", blob),
    )


def _document(
    executor: object,
    *,
    document: str,
    day: str,
    payload: dict[str, object],
    workspace: str = HOUSE,
    doc_type: str = "Daily Digest",
) -> None:
    encoded = encode_column("documents", "payload", payload)
    executor.execute(  # type: ignore[attr-defined]
        'INSERT INTO "documents" '
        '("id", "date", "title", "doc_type", "document_key", "payload", "workspace_id") '
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (f"{workspace}:{document}:{day}", day, document, doc_type, document, encoded, workspace),
    )


def _claims(executor: object) -> list[dict[str, object]]:
    return executor.execute(  # type: ignore[attr-defined]
        'SELECT "r2_key", "workspace_id", "source_table", "source_key", "sha256", "size", '
        '"state" FROM "archive_key_claims" ORDER BY "r2_key"',
        (),
    )


def _pointers(executor: object) -> list[dict[str, object]]:
    return executor.execute(  # type: ignore[attr-defined]
        'SELECT "source_table", "source_key", "r2_key", "sha256", "size", "owner" '
        'FROM "archive_objects" ORDER BY "r2_key"',
        (),
    )


def _stored_blob(executor: object, thread_id: str = THREAD) -> bytes | None:
    rows = executor.execute(  # type: ignore[attr-defined]
        'SELECT "blob" FROM "checkpoint_blobs" WHERE "thread_id" = ?',
        (thread_id,),
    )
    assert len(rows) == 1
    blob = rows[0]["blob"]
    assert blob is None or isinstance(blob, bytes)
    return blob


def _canonical(table: str, source_key: dict[str, object]) -> str:
    encoded = encode_column("archive_key_claims", "source_key", source_key)
    assert isinstance(encoded, str)
    return encoded


@pytest.fixture(params=["file", "r2"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> CountingStore:
    if request.param == "file":
        return CountingStore(FileBackend(tmp_path / "objects"))
    return CountingStore(FakeR2())


@pytest.fixture
def db(tmp_path: Path) -> tuple[sqlite3.Connection, object]:
    return _open(tmp_path / "meta.sqlite")


def test_same_hash_retry_reverifies_without_a_second_upload(db, store: CountingStore) -> None:
    from digiquant.ops.archive_publication import ObjectPublisher, PreparedObject

    _connection, executor = db
    _own(executor)
    _client, publisher = _bind(executor, store)
    assert isinstance(publisher, ObjectPublisher)
    source_key = {
        "version": "v1",
        "channel": "phase",
        "checkpoint_ns": "",
        "thread_id": THREAD,
    }
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    first = publisher.prepare("checkpoint_blobs", source_key, key, b"live-blob")
    second = publisher.prepare(
        "checkpoint_blobs",
        {"thread_id": THREAD, "checkpoint_ns": "", "channel": "phase", "version": "v1"},
        key,
        b"live-blob",
    )

    assert isinstance(first, PreparedObject)
    assert second == first
    assert first.source_key == _canonical("checkpoint_blobs", source_key)
    assert json.loads(first.source_key) == {
        "channel": "phase",
        "checkpoint_ns": "",
        "thread_id": THREAD,
        "version": "v1",
    }
    assert "type" not in json.loads(first.source_key)
    assert len(store.puts) == 1
    assert len(store.gets) >= 2
    assert store.inner.get(key) == compress_payload(b"live-blob")
    assert hashlib.sha256(store.inner.get(key)).hexdigest() == first.sha256
    claim = _claims(executor)
    assert claim == [
        {
            "r2_key": key,
            "workspace_id": HOUSE,
            "source_table": "checkpoint_blobs",
            "source_key": first.source_key,
            "sha256": first.sha256,
            "size": first.size,
            "state": "verified",
        }
    ]
    statement = publisher.pointer_statement(first)
    executor.execute(statement.sql, statement.params)
    again = publisher.prepare("checkpoint_blobs", source_key, key, b"live-blob")
    assert again == first
    assert len(store.puts) == 1


def test_reordered_source_key_is_one_canonical_claim(db, store: CountingStore) -> None:
    _connection, executor = db
    _own(executor)
    _client, publisher = _bind(executor, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    forward = {"thread_id": THREAD, "checkpoint_ns": "ns", "channel": "phase", "version": "v1"}
    reverse = {"version": "v1", "channel": "phase", "checkpoint_ns": "ns", "thread_id": THREAD}
    first = publisher.prepare("checkpoint_blobs", forward, key, b"same")
    second = publisher.prepare("checkpoint_blobs", reverse, key, b"same")

    assert first == second
    assert first.source_key == _canonical("checkpoint_blobs", reverse)
    assert len(_claims(executor)) == 1
    assert len(store.puts) == 1


def test_namespace_collision_keeps_prior_bytes_and_disjoint_namespaces_both_land(
    db, store: CountingStore
) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    _connection, executor = db
    _own(executor)
    _client, publisher = _bind(executor, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    payload = b"same-bytes"
    first = publisher.prepare(
        "checkpoint_blobs",
        {"thread_id": THREAD, "checkpoint_ns": "", "channel": "phase", "version": "v1"},
        key,
        payload,
    )
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare(
            "checkpoint_blobs",
            {"thread_id": THREAD, "checkpoint_ns": "other", "channel": "phase", "version": "v1"},
            key,
            payload,
        )
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare(
            "checkpoint_blobs",
            {"thread_id": THREAD, "checkpoint_ns": "other", "channel": "phase", "version": "v1"},
            key,
            payload,
        )

    assert len(store.puts) == 1
    assert store.inner.get(key) == compress_payload(payload)
    assert len(_claims(executor)) == 1
    assert _claims(executor)[0]["source_key"] == first.source_key
    for namespace, channel in (("", "root"), ("alpha", "left"), ("beta", "right")):
        disjoint = blob_key(THREAD, "checkpoint_blobs", channel, f"{channel}/v1")
        prepared = publisher.prepare(
            "checkpoint_blobs",
            {
                "thread_id": THREAD,
                "checkpoint_ns": namespace,
                "channel": channel,
                "version": "v1",
            },
            disjoint,
            f"ns-{namespace}-{channel}".encode(),
        )
        assert prepared.key == disjoint
    assert len(store.puts) == 4
    assert {row["r2_key"] for row in _claims(executor)} == {
        key,
        blob_key(THREAD, "checkpoint_blobs", "root", "root/v1"),
        blob_key(THREAD, "checkpoint_blobs", "left", "left/v1"),
        blob_key(THREAD, "checkpoint_blobs", "right", "right/v1"),
    }


def test_delimiter_collision_writes_nothing_for_the_second_identity(
    db, store: CountingStore
) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    _connection, executor = db
    _own(executor)
    _client, publisher = _bind(executor, store)
    first_key = blob_key(THREAD, "checkpoint_writes", "a/b", "c/task/0")
    second_key = blob_key(THREAD, "checkpoint_writes", "a", "b/c/task/0")
    assert first_key == second_key
    payload = b"shared"
    first_identity = {
        "thread_id": THREAD,
        "checkpoint_ns": "",
        "checkpoint_id": "c",
        "task_id": "task",
        "idx": 0,
    }
    prepared = publisher.prepare("checkpoint_writes", first_identity, first_key, payload)
    assert "channel" not in json.loads(prepared.source_key)
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare(
            "checkpoint_writes",
            {
                "thread_id": THREAD,
                "checkpoint_ns": "",
                "checkpoint_id": "b/c",
                "task_id": "task",
                "idx": 0,
            },
            second_key,
            payload,
        )

    assert len(store.puts) == 1
    assert store.inner.get(first_key) == compress_payload(payload)
    assert len(_claims(executor)) == 1


def test_ordinary_pending_write_replay_returns_none_without_upload(
    db, store: CountingStore
) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    _connection, executor = db
    _own(executor)
    _client, publisher = _bind(executor, store)
    key = blob_key(THREAD, "checkpoint_writes", "ch", "cp/task/0")
    identity = {
        "thread_id": THREAD,
        "checkpoint_ns": "",
        "checkpoint_id": "cp",
        "task_id": "task",
        "idx": 0,
    }
    original = publisher.prepare("checkpoint_writes", identity, key, b"first")
    replay = publisher.prepare("checkpoint_writes", identity, key, b"second")
    assert replay is None
    assert publisher.prepare("checkpoint_writes", identity, key, b"second") is None
    assert len(store.puts) == 1
    assert store.inner.get(key) == compress_payload(b"first")
    assert _claims(executor)[0]["sha256"] == original.sha256
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare(
            "checkpoint_writes",
            {**identity, "task_id": "other"},
            key,
            b"second",
        )
    special = blob_key(THREAD, "checkpoint_writes", "ch", "cp/task/-1")
    publisher.prepare("checkpoint_writes", {**identity, "idx": -1}, special, b"inline")
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare("checkpoint_writes", {**identity, "idx": -1}, special, b"changed")
    assert store.inner.get(key) == compress_payload(b"first")
    assert store.inner.get(special) == compress_payload(b"inline")


def test_concurrent_conflicting_hashes_publish_one_object(tmp_path: Path) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError, ObjectPublisher

    path = tmp_path / "race.sqlite"
    connection, executor = _open(path)
    _own(executor)
    connection.close()
    inner = FileBackend(tmp_path / "race-objects")
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    started = threading.Event()
    release = threading.Event()

    class Gated(CountingStore):
        def put(self, object_key: str, data: bytes) -> None:
            if object_key == key and not started.is_set():
                started.set()
                assert release.wait(5)
            super().put(object_key, data)

    gated = Gated(inner)
    outcome: list[object] = []

    def loser() -> None:
        assert started.wait(5)
        _conn, other = _open(path)
        _client, publisher = _bind(other, gated)
        try:
            outcome.append(
                publisher.prepare(
                    "checkpoint_blobs",
                    {
                        "thread_id": THREAD,
                        "checkpoint_ns": "other",
                        "channel": "phase",
                        "version": "v1",
                    },
                    key,
                    b"right-hand",
                )
            )
        except Exception as exc:  # captured for the assertion below
            outcome.append(exc)
        finally:
            release.set()
            _conn.close()

    worker = threading.Thread(target=loser)
    worker.start()
    winner_conn, winner_executor = _open(path)
    _client, winner = _bind(winner_executor, gated)
    prepared = winner.prepare(
        "checkpoint_blobs",
        {"thread_id": THREAD, "checkpoint_ns": "", "channel": "phase", "version": "v1"},
        key,
        b"left-hand",
    )
    worker.join(5)
    assert not worker.is_alive()
    assert isinstance(winner, ObjectPublisher)
    assert len(outcome) == 1
    assert isinstance(outcome[0], ArchiveConflictError)
    assert len(gated.puts) == 1
    assert inner.get(key) == compress_payload(b"left-hand")
    assert _claims(winner_executor)[0]["sha256"] == prepared.sha256
    assert _claims(winner_executor)[0]["state"] == "verified"
    with pytest.raises(ArchiveConflictError, match="conflict"):
        winner.prepare(
            "checkpoint_blobs",
            {
                "thread_id": THREAD,
                "checkpoint_ns": "other",
                "channel": "phase",
                "version": "v1",
            },
            key,
            b"right-hand",
        )
    assert len(gated.puts) == 1
    assert inner.get(key) == compress_payload(b"left-hand")
    winner_conn.close()


def test_old_registry_without_a_claim_verifies_the_existing_object(
    db, store: CountingStore
) -> None:
    connection, executor = db
    _own(executor)
    payload = {"body": "legacy"}
    _document(executor, document="brief", day="2026-01-01", payload=payload)
    _document(executor, document="brief", day="2026-01-03", payload={"body": "live"})
    key = document_key(HOUSE, "2026-01-01", "brief")
    raw = compress_payload(json.dumps(payload, sort_keys=True).encode())
    store.inner.put(key, raw)
    source_key = _canonical(
        "documents",
        {"workspace_id": HOUSE, "document_key": "brief", "date": "2026-01-01"},
    )
    digest = hashlib.sha256(raw).hexdigest()
    connection.execute("DROP TRIGGER archive_objects_verified_insert")
    connection.execute(
        'INSERT INTO "archive_objects" '
        '("source_table", "source_key", "r2_key", "sha256", "size", "owner") '
        "VALUES (?, ?, ?, ?, ?, 'house')",
        ("documents", source_key, key, digest, len(raw)),
    )
    connection.commit()
    trigger = next(
        statement
        for statement in sql_statements(schema_sql())
        if "CREATE TRIGGER archive_objects_verified_insert" in statement
    )
    connection.execute(trigger)
    connection.commit()
    puts_before = len(store.puts)
    client, _publisher = _bind(executor, store)

    archived = archive_documents(client, store, HOUSE, owner="house")

    assert archived == 1
    assert len(store.puts) == puts_before
    assert store.inner.get(key) == raw
    claim = _claims(executor)
    assert len(claim) == 1
    assert claim[0]["state"] == "verified"
    assert claim[0]["workspace_id"] == HOUSE
    assert claim[0]["source_key"] == source_key
    pointer = _pointers(executor)
    assert pointer[0]["source_key"] == source_key
    assert pointer[0]["owner"] == "house"
    rows = executor.execute(
        'SELECT "date", "payload" FROM "documents" ORDER BY "date"',
        (),
    )
    assert rows[0]["payload"] is None
    assert json.loads(rows[1]["payload"]) == {"body": "live"}
    replay = archive_documents(client, store, HOUSE, owner="house")
    assert replay == 0
    assert store.inner.get(key) == raw


def test_house_label_does_not_authorize_a_foreign_registry_row(db, store: CountingStore) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    connection, executor = db
    key = document_key(HOUSE, "2026-01-01", "brief")
    raw = compress_payload(b'{"body":"foreign"}')
    store.inner.put(key, raw)
    foreign = _canonical(
        "documents",
        {"document_key": "brief", "date": "2026-01-01", "workspace_id": PRIVATE},
    )
    connection.execute("DROP TRIGGER archive_objects_verified_insert")
    connection.execute(
        'INSERT INTO "archive_objects" '
        '("source_table", "source_key", "r2_key", "sha256", "size", "owner") '
        "VALUES (?, ?, ?, ?, ?, 'house')",
        ("documents", foreign, key, hashlib.sha256(raw).hexdigest(), len(raw)),
    )
    connection.commit()
    trigger = next(
        statement
        for statement in sql_statements(schema_sql())
        if "CREATE TRIGGER archive_objects_verified_insert" in statement
    )
    connection.execute(trigger)
    connection.commit()
    _client, publisher = _bind(executor, store)
    with pytest.raises(ArchiveConflictError, match="conflict"):
        publisher.prepare(
            "documents",
            {"workspace_id": HOUSE, "document_key": "brief", "date": "2026-01-01"},
            key,
            b'{"body":"foreign"}',
        )

    assert store.puts == []
    assert store.inner.get(key) == raw
    assert _claims(executor) == []
    assert _pointers(executor)[0]["owner"] == "house"
    assert _pointers(executor)[0]["source_key"] == foreign


@pytest.mark.parametrize("backend_name", ["file", "r2"])
def test_corrupt_read_back_leaves_the_pending_claim_and_retry_completes(
    db, tmp_path: Path, backend_name: str
) -> None:
    backend = FileBackend(tmp_path / "file-objects") if backend_name == "file" else FakeR2()
    corrupt = CorruptGet(backend, nth=1)
    connection, executor = db
    _own(executor)
    _blob(executor)
    client, _publisher = _bind(executor, corrupt)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    with pytest.raises(ArchiveVerifyError, match="read-back"):
        archive_thread(client, corrupt, THREAD)
    assert _stored_blob(executor) == b"live-blob"
    assert _pointers(executor) == []
    claim = _claims(executor)
    assert claim[0]["state"] == "pending"
    assert backend.get(key) == compress_payload(b"live-blob")
    manifest = archive_thread(client, corrupt, THREAD)
    assert isinstance(manifest, ArchiveManifest)
    assert manifest.entries[0].key == key
    assert _stored_blob(executor) is None
    assert _claims(executor)[0]["state"] == "verified"
    assert len(corrupt.puts) == 1
    assert backend.get(key) == compress_payload(b"live-blob")
    connection.close()


def test_lost_reservation_and_lost_pointer_ack_complete_on_retry(db, store: CountingStore) -> None:
    connection, executor = db
    _own(executor)
    _blob(executor)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    raw = compress_payload(b"live-blob")
    source_key = _canonical(
        "checkpoint_blobs",
        {"thread_id": THREAD, "checkpoint_ns": "", "channel": "phase", "version": "v1"},
    )
    executor.execute(
        'INSERT INTO "archive_key_claims" ("r2_key", "workspace_id", "source_table", '
        '"source_key", "sha256", "size", "state") VALUES (?, ?, ?, ?, ?, ?, ?)',
        (
            key,
            HOUSE,
            "checkpoint_blobs",
            source_key,
            hashlib.sha256(raw).hexdigest(),
            len(raw),
            "pending",
        ),
    )
    scripted = ScriptedExecutor(executor)
    scripted.lose_pointer_ack = True
    client, _publisher = _bind(scripted, store)
    with pytest.raises(CommitOutcomeUnknown):
        archive_thread(client, store, THREAD, owner="house")
    assert _stored_blob(executor) == b"live-blob"
    assert _claims(executor)[0]["state"] == "verified"
    assert len(_pointers(executor)) == 1
    assert store.inner.get(key) == raw
    manifest = archive_thread(client, store, THREAD, owner="house")
    assert isinstance(manifest, ArchiveManifest)
    assert len(manifest.entries) == 1
    assert _stored_blob(executor) is None
    assert store.inner.get(key) == raw
    assert archive_thread(client, store, THREAD).entries == ()
    connection.close()


def test_registry_failure_leaves_the_source_live_and_retry_publishes(
    db, store: CountingStore
) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor)
    scripted = ScriptedExecutor(executor)
    scripted.fail_pointer = True
    client, _publisher = _bind(scripted, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    with pytest.raises(RuntimeError, match="registry failure"):
        archive_thread(client, store, THREAD)
    assert _stored_blob(executor) == b"live-blob"
    assert _pointers(executor) == []
    assert _claims(executor)[0]["state"] == "verified"
    assert store.inner.get(key) == compress_payload(b"live-blob")
    manifest = archive_thread(client, store, THREAD)
    assert len(manifest.entries) == 1
    assert _stored_blob(executor) is None
    assert _pointers(executor)[0]["owner"] == HOUSE
    assert _pointers(executor)[0]["r2_key"] == key
    assert len(store.puts) == 1


def test_null_failure_leaves_pointer_and_live_source(db, store: CountingStore) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor)
    scripted = ScriptedExecutor(executor)
    scripted.fail_null = True
    client, _publisher = _bind(scripted, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    with pytest.raises(RuntimeError, match="null failure"):
        archive_thread(client, store, THREAD)
    assert _stored_blob(executor) == b"live-blob"
    assert len(_pointers(executor)) == 1
    assert store.inner.get(key) == compress_payload(b"live-blob")
    manifest = archive_thread(client, store, THREAD)
    assert len(manifest.entries) == 1
    assert _stored_blob(executor) is None
    assert len(store.puts) == 1


def test_changed_source_stays_live_and_retry_does_not_replace_it(db, store: CountingStore) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError, ConcurrentChangeError

    _connection, executor = db
    _own(executor)
    _blob(executor, blob=b"original")
    scripted = ScriptedExecutor(executor)
    scripted.change_blob = (THREAD, b"changed-generation")
    client, _publisher = _bind(scripted, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_thread(client, store, THREAD)
    assert _stored_blob(executor) == b"changed-generation"
    assert store.inner.get(key) == compress_payload(b"original")
    assert len(_pointers(executor)) == 1
    with pytest.raises(ArchiveConflictError, match="conflict"):
        archive_thread(client, store, THREAD)
    assert _stored_blob(executor) == b"changed-generation"
    assert store.inner.get(key) == compress_payload(b"original")
    assert len(store.puts) == 1


def test_imported_unowned_thread_fails_before_put(db, store: CountingStore) -> None:
    from digiquant.ops.archive_publication import ArchiveConflictError

    connection, executor = db
    # The owner-insert trigger refuses a new unowned row. An import drops that
    # guard for the historical insert, then puts it back before publication.
    connection.execute("DROP TRIGGER checkpoint_blobs_owner_insert")
    connection.execute(
        'INSERT INTO "checkpoint_blobs" '
        '("thread_id", "checkpoint_ns", "channel", "version", "type", "blob") '
        "VALUES (?, ?, ?, ?, ?, ?)",
        (THREAD, "", "phase", "v1", "json", b"unowned"),
    )
    connection.commit()
    trigger = next(
        statement
        for statement in sql_statements(schema_sql())
        if "CREATE TRIGGER checkpoint_blobs_owner_insert" in statement
    )
    connection.execute(trigger)
    connection.commit()
    client, _publisher = _bind(executor, store)
    with pytest.raises(ArchiveConflictError, match="unowned"):
        archive_thread(client, store, THREAD)
    assert store.puts == []
    assert _claims(executor) == []
    assert _stored_blob(executor) == b"unowned"


def test_document_deltas_path_is_preserved_and_aliases_are_rejected(
    db, store: CountingStore
) -> None:
    _connection, executor = db
    payload = {"body": "kept"}
    _document(executor, document="document-deltas/target", day="2026-01-01", payload=payload)
    _document(
        executor,
        document="document-deltas/target",
        day="2026-01-04",
        payload={"body": "newest"},
    )
    client, publisher = _bind(executor, store)
    key = document_key(HOUSE, "2026-01-01", "document-deltas/target")
    assert key == f"documents/{HOUSE}/2026-01-01/document-deltas/target.zst"
    archived = archive_documents(client, store, HOUSE)
    assert archived == 1
    assert store.puts[0][0] == key
    assert store.inner.get(key) == compress_payload(json.dumps(payload, sort_keys=True).encode())
    hydrated = read_archived_document(
        client,
        store,
        workspace_id=HOUSE,
        document_key="document-deltas/target",
        date_str="2026-01-01",
    )
    assert hydrated == payload
    for unsafe in (
        "document-deltas/../target",
        "document-deltas/./target",
        "document-deltas//target",
        ".filebackend-tmp-secret",
        "a\\b",
        "a\x00b",
        "/abs",
    ):
        unsafe_key = document_key(HOUSE, "2026-01-02", unsafe)
        with pytest.raises(UnsafeKeyError):
            publisher.prepare(
                "documents",
                {"workspace_id": HOUSE, "document_key": unsafe, "date": "2026-01-02"},
                unsafe_key,
                b"nope",
            )
    assert len(store.puts) == 1


def test_invalid_sibling_key_preflights_before_any_put(db, store: CountingStore) -> None:
    _connection, executor = db
    _document(executor, document="document-deltas/../secret", day="2026-01-01", payload={"n": 1})
    _document(executor, document="document-deltas/../secret", day="2026-01-05", payload={"n": 2})
    _document(executor, document="ok-note", day="2026-01-01", payload={"n": 3})
    _document(executor, document="ok-note", day="2026-01-05", payload={"n": 4})
    client, _publisher = _bind(executor, store)
    with pytest.raises(UnsafeKeyError, match="dot"):
        archive_documents(client, store, HOUSE)
    assert store.puts == []
    payloads = executor.execute(
        'SELECT "payload" FROM "documents" ORDER BY "document_key", "date"', ()
    )
    assert all(row["payload"] is not None for row in payloads)


def test_document_hydration_warns_for_one_object_and_returns_the_sibling(
    db, store: CountingStore, caplog: pytest.LogCaptureFixture
) -> None:
    _connection, executor = db
    _document(executor, document="good", day="2026-01-01", payload={"ok": True})
    _document(executor, document="good", day="2026-01-08", payload={"ok": False})
    _document(executor, document="bad", day="2026-01-01", payload={"ok": True})
    _document(executor, document="bad", day="2026-01-08", payload={"ok": False})
    client, _publisher = _bind(executor, store)
    assert archive_documents(client, store, HOUSE) == 2
    bad_key = document_key(HOUSE, "2026-01-01", "bad")
    store.inner.put(bad_key, b"\x01not-the-object")
    caplog.set_level("WARNING")
    missing = read_archived_document(
        client, store, workspace_id=HOUSE, document_key="bad", date_str="2026-01-01"
    )
    found = read_archived_document(
        client, store, workspace_id=HOUSE, document_key="good", date_str="2026-01-01"
    )
    assert missing is None
    assert found == {"ok": True}
    assert "failed verification" in caplog.text


def test_guarded_dispatch_uses_the_publisher_and_historical_keys(db, store: CountingStore) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor, namespace="", channel="phase", version="v1", blob=b"blob-bytes")
    _write(executor)
    client, publisher = _bind(executor, store)
    manifest = archive_thread(client, store, THREAD, owner="house")
    blob_object = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    write_object = blob_key(THREAD, "checkpoint_writes", "ch", "cp/task/0")
    assert isinstance(manifest, ArchiveManifest)
    assert {entry.key for entry in manifest.entries} == {blob_object, write_object}
    assert _stored_blob(executor) is None
    writes = executor.execute('SELECT "blob" FROM "checkpoint_writes"', ())
    assert writes == [{"blob": None}]
    assert {row["workspace_id"] for row in _claims(executor)} == {HOUSE}
    assert {row["owner"] for row in _pointers(executor)} == {HOUSE}
    assert publisher.workspace_id == HOUSE
    assert all(row["state"] == "verified" for row in _claims(executor))


class _S3Error(Exception):
    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.response = {
            "Error": {"Code": code},
            "ResponseMetadata": {"HTTPStatusCode": status},
        }


class S3ShapedStore:
    """Dict store whose missing key is an S3 NoSuchKey, not KeyError."""

    def __init__(self, inner: object) -> None:
        self.inner = inner
        self.puts: list[tuple[str, bytes]] = []

    def put(self, key: str, data: bytes) -> None:
        self.puts.append((key, bytes(data)))
        self.inner.put(key, data)  # type: ignore[attr-defined]

    def get(self, key: str) -> bytes:
        try:
            return self.inner.get(key)  # type: ignore[attr-defined]
        except KeyError as exc:
            raise _S3Error("NoSuchKey", 404) from exc


class S3DeniedStore:
    def __init__(self) -> None:
        self.puts: list[str] = []

    def get(self, key: str) -> bytes:
        raise _S3Error("AccessDenied", 403)

    def put(self, key: str, data: bytes) -> None:
        self.puts.append(key)


def test_s3_missing_key_reserves_puts_and_verifies(db) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor)
    shaped = S3ShapedStore(FakeR2())
    client, _publisher = _bind(executor, shaped)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    manifest = archive_thread(client, shaped, THREAD)
    assert len(manifest.entries) == 1
    assert len(shaped.puts) == 1
    assert shaped.inner.get(key) == compress_payload(b"live-blob")
    assert _claims(executor) == [
        {
            "r2_key": key,
            "workspace_id": HOUSE,
            "source_table": "checkpoint_blobs",
            "source_key": _claims(executor)[0]["source_key"],
            "sha256": hashlib.sha256(compress_payload(b"live-blob")).hexdigest(),
            "size": len(compress_payload(b"live-blob")),
            "state": "verified",
        }
    ]
    assert _stored_blob(executor) is None


def test_s3_access_denied_propagates_without_put(db) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor)
    denied = S3DeniedStore()
    client, _publisher = _bind(executor, denied)
    with pytest.raises(_S3Error, match="AccessDenied"):
        archive_thread(client, denied, THREAD)
    assert denied.puts == []
    assert _stored_blob(executor) == b"live-blob"
    claims = _claims(executor)
    assert len(claims) == 1
    assert claims[0]["state"] == "pending"
    assert _pointers(executor) == []


def test_document_replacement_between_payload_and_id_is_not_cleared(
    db, store: CountingStore
) -> None:
    """Replacement after the candidate read must not become the cleanup target."""
    from digiquant.ops.archive_publication import ConcurrentChangeError

    _connection, executor = db
    payload = {"body": "kept"}
    old_id = f"{HOUSE}:note:2026-01-01"
    new_id = f"{old_id}:replacement"
    _document(executor, document="note", day="2026-01-01", payload=payload)
    _document(executor, document="note", day="2026-01-02", payload={"body": "newest"})
    scripted = ScriptedExecutor(executor)

    def replace() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "documents" SET "id" = ? WHERE "id" = ?',
            (new_id, old_id),
        )

    scripted.after_document_read = replace
    client, _publisher = _bind(scripted, store)
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_documents(client, store, HOUSE)
    rows = executor.execute(
        'SELECT "id", "doc_type", "payload" FROM "documents" WHERE "date" = ?',
        ("2026-01-01",),
    )
    assert rows == [
        {
            "id": new_id,
            "doc_type": "Daily Digest",
            "payload": encode_column("documents", "payload", payload),
        }
    ]


def test_document_replacement_is_not_cleared(db, store: CountingStore) -> None:
    from digiquant.ops.archive_publication import ConcurrentChangeError

    _connection, executor = db
    payload = {"body": "kept"}
    old_id = f"{HOUSE}:note:2026-01-01"
    new_id = f"{old_id}:replacement"
    _document(executor, document="note", day="2026-01-01", payload=payload)
    _document(executor, document="note", day="2026-01-02", payload={"body": "newest"})
    scripted = ScriptedExecutor(executor)

    def replace() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "documents" SET "id" = ? WHERE "id" = ?',
            (new_id, old_id),
        )

    scripted.before_null = replace
    client, _publisher = _bind(scripted, store)
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_documents(client, store, HOUSE)
    rows = executor.execute(
        'SELECT "id", "doc_type", "payload" FROM "documents" WHERE "date" = ?',
        ("2026-01-01",),
    )
    assert rows == [
        {
            "id": new_id,
            "doc_type": "Daily Digest",
            "payload": encode_column("documents", "payload", payload),
        }
    ]


def test_already_null_checkpoint_matches_only_the_original_generation(
    db, store: CountingStore
) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor, blob=b"original", type_="json")
    scripted = ScriptedExecutor(executor)

    def clear_same_generation() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "checkpoint_blobs" SET "blob" = NULL WHERE "thread_id" = ?',
            (THREAD,),
        )

    scripted.before_null = clear_same_generation
    client, _publisher = _bind(scripted, store)
    manifest = archive_thread(client, store, THREAD)
    assert len(manifest.entries) == 1
    assert _stored_blob(executor) is None
    kept = executor.execute(
        'SELECT "type", "channel" FROM "checkpoint_blobs" WHERE "thread_id" = ?',
        (THREAD,),
    )
    assert kept == [{"type": "json", "channel": "phase"}]


def test_already_null_document_matches_only_the_original_generation(
    db, store: CountingStore
) -> None:
    _connection, executor = db
    old_id = f"{HOUSE}:note:2026-01-01"
    _document(executor, document="note", day="2026-01-01", payload={"body": "kept"})
    _document(executor, document="note", day="2026-01-02", payload={"body": "newest"})
    scripted = ScriptedExecutor(executor)

    def clear_same_generation() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "documents" SET "payload" = NULL WHERE "id" = ?',
            (old_id,),
        )

    scripted.before_null = clear_same_generation
    client, _publisher = _bind(scripted, store)
    assert archive_documents(client, store, HOUSE) == 1
    rows = executor.execute(
        'SELECT "id", "doc_type", "payload" FROM "documents" WHERE "date" = ?',
        ("2026-01-01",),
    )
    assert rows == [{"id": old_id, "doc_type": "Daily Digest", "payload": None}]


def test_changed_checkpoint_type_with_null_blob_is_concurrent(tmp_path: Path) -> None:
    from digiquant.ops.archive_publication import ConcurrentChangeError

    _connection, executor = _open(tmp_path / "type-change.sqlite")
    _own(executor)
    _blob(executor, blob=b"original", type_="json")
    store = CountingStore(FileBackend(tmp_path / "type-objects"))
    scripted = ScriptedExecutor(executor)

    def change_type() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "checkpoint_blobs" SET "type" = ?, "blob" = NULL WHERE "thread_id" = ?',
            ("msgpack", THREAD),
        )

    scripted.before_null = change_type
    client, _publisher = _bind(scripted, store)
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_thread(client, store, THREAD)
    rows = executor.execute(
        'SELECT "type", "blob" FROM "checkpoint_blobs" WHERE "thread_id" = ?',
        (THREAD,),
    )
    assert rows == [{"type": "msgpack", "blob": None}]


def test_changed_write_channel_with_null_blob_is_concurrent(db, tmp_path: Path) -> None:
    from digiquant.ops.archive_publication import ConcurrentChangeError

    _connection, executor = db
    _own(executor)
    _write(executor, blob=b"pending")
    store = CountingStore(FileBackend(tmp_path / "channel-objects"))
    scripted = ScriptedExecutor(executor)

    def change_channel() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "checkpoint_writes" SET "channel" = ?, "blob" = NULL WHERE "thread_id" = ?',
            ("other", THREAD),
        )

    scripted.before_null = change_channel
    client, _publisher = _bind(scripted, store)
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_thread(client, store, THREAD)
    rows = executor.execute(
        'SELECT "channel", "type", "blob" FROM "checkpoint_writes" WHERE "thread_id" = ?',
        (THREAD,),
    )
    assert rows == [{"channel": "other", "type": "json", "blob": None}]


def test_changed_document_generation_with_null_payload_is_concurrent(
    db, store: CountingStore
) -> None:
    from digiquant.ops.archive_publication import ConcurrentChangeError

    _connection, executor = db
    old_id = f"{HOUSE}:note:2026-01-01"
    new_id = f"{old_id}:other"
    _document(executor, document="note", day="2026-01-01", payload={"body": "kept"})
    _document(executor, document="note", day="2026-01-02", payload={"body": "newest"})
    scripted = ScriptedExecutor(executor)

    def replace() -> None:
        executor.execute(  # type: ignore[attr-defined]
            'UPDATE "documents" SET "id" = ?, "doc_type" = ?, "payload" = NULL WHERE "id" = ?',
            (new_id, "Daily Delta", old_id),
        )

    scripted.before_null = replace
    client, _publisher = _bind(scripted, store)
    with pytest.raises(ConcurrentChangeError, match="concurrent-change"):
        archive_documents(client, store, HOUSE)
    rows = executor.execute(
        'SELECT "id", "doc_type", "payload" FROM "documents" WHERE "date" = ?',
        ("2026-01-01",),
    )
    assert rows == [{"id": new_id, "doc_type": "Daily Delta", "payload": None}]


def test_oversized_raw_payload_is_rejected_before_mutation(db, tmp_path: Path) -> None:
    _connection, executor = db
    _own(executor)
    _blob(executor, blob=b"small")
    raw = b"\x00" * (16 * 1024 * 1024 + 1)
    store = CountingStore(FileBackend(tmp_path / "raw-objects"))
    client, publisher = _bind(executor, store)
    key = blob_key(THREAD, "checkpoint_blobs", "phase", "phase/v1")
    with pytest.raises(ValueError, match="archival payload limit"):
        publisher.prepare(
            "checkpoint_blobs",
            {
                "thread_id": THREAD,
                "checkpoint_ns": "",
                "channel": "phase",
                "version": "v1",
            },
            key,
            raw,
        )
    assert store.puts == []
    assert store.gets == []
    assert _claims(executor) == []

    class HugeReader:
        def fetch_row(self, table: str, key_row: dict[str, object]) -> dict[str, object]:
            return {
                "thread_id": THREAD,
                "checkpoint_ns": "",
                "channel": "phase",
                "version": "v1",
                "type": "json",
                "blob": raw,
            }

    with pytest.raises(ValueError, match="archival payload limit"):
        archive_thread(client, store, THREAD, payload_reader=HugeReader())
    assert store.puts == []
    assert _claims(executor) == []
    assert _stored_blob(executor) == b"small"


def test_cleanup_sql_over_the_request_cap_publishes_nothing(db, tmp_path: Path) -> None:
    from digiquant.data.store.d1_executor import ExecutorError

    _connection, executor = db
    _own(executor)
    # 262_000 0xFF bytes still fit an insert and a select. The cleanup CAS is
    # the longer statement, and that request crosses the 1 MiB executor cap.
    heavy = b"\xff" * 262_000
    _blob(executor, channel="phase", blob=b"small")
    _blob(executor, channel="heavy", blob=heavy)
    store = CountingStore(FileBackend(tmp_path / "sql-objects"))
    client, _publisher = _bind(executor, store)
    with pytest.raises(ExecutorError, match="preflight"):
        archive_thread(client, store, THREAD)
    assert store.puts == []
    assert _claims(executor) == []
    assert _pointers(executor) == []
    rows = executor.execute(
        'SELECT "channel", length("blob") AS size FROM "checkpoint_blobs" ORDER BY "channel"',
        (),
    )
    assert rows == [{"channel": "heavy", "size": 262_000}, {"channel": "phase", "size": 5}]


def test_zstandard_is_not_imported_at_module_scope() -> None:
    import ast

    source = Path(
        "/Users/chrisstefan/.t3/worktrees/digithings/t3-c1b69580/digiquant/src/digiquant/ops/archive_publication.py"
    ).read_text()
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.Import):
            assert all(alias.name != "zstandard" for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module != "zstandard"
