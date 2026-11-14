"""Task 1 contract: synthetic SQLite mirror evidence, never local-D1 evidence.

These tests catch lost source constraints, mutable claims/owners, false pointer
publication and lossy wire conversions. Expectations come from recorded Phase 0
DDL and the corrected #58 plan, not from production schema/codec constants.
"""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import sqlite3
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from uuid import UUID

import pytest

pytestmark = pytest.mark.unit
# Explicit house/system ids from the existing tenancy helpers; private is synthetic.
HOUSE = "6b753576-ced9-5319-9bfa-c5d0aacd9319"
SYSTEM = "1105372f-4109-5815-be5a-21091ccfc8ad"
PRIVATE = "33333333-3333-4333-8333-333333333333"
DOC = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def schema():
    name = "digiquant.data.store.d1_schema"
    assert importlib.util.find_spec(name) is not None, "packaged schema API is missing"
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(Path.cwd())
    return module


@pytest.fixture
def codecs():
    name = "digiquant.data.store.d1_codecs"
    assert importlib.util.find_spec(name) is not None, "column codecs are missing"
    module = importlib.import_module(name)
    assert Path(module.__file__).resolve().is_relative_to(Path.cwd())
    return module


@pytest.fixture
def db(schema):
    with sqlite3.connect(":memory:") as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        # Parent identity belongs to the caller; fixture has no other columns.
        connection.execute("CREATE TABLE workspaces(id TEXT PRIMARY KEY)")
        connection.executemany(
            "INSERT INTO workspaces VALUES (?)", [(HOUSE,), (SYSTEM,), (PRIVATE,)]
        )
        connection.executescript(schema.schema_sql())
        yield connection


def test_schema_resource_boundary_and_digest(schema, tmp_path, monkeypatch):
    artifact = files("digiquant.data.store").joinpath("d1_schema.sql").read_bytes()
    monkeypatch.chdir(tmp_path)
    assert schema.schema_sql().encode("utf-8") == artifact
    assert schema.schema_digest() == hashlib.sha256(artifact).hexdigest()
    # SQL composes with the real caller parent; never supplies a replacement.
    bare = sqlite3.connect(":memory:")
    try:
        bare.executescript(schema.schema_sql())
        assert (
            bare.execute("SELECT name FROM sqlite_master WHERE name='workspaces'").fetchone()
            is None
        )
    finally:
        bare.close()


@pytest.mark.parametrize(
    ("table", "columns", "pk"),
    [
        (
            "documents",
            "id date title doc_type phase category segment sector run_type document_key content payload workspace_id",
            "id",
        ),
        (
            "daily_snapshots",
            "id date run_type baseline_date created_at updated_at snapshot digest_markdown",
            "id",
        ),
        (
            "archive_objects",
            "id source_table source_key r2_key sha256 size owner archived_at status",
            "id",
        ),
        (
            "checkpoints",
            "thread_id checkpoint_ns checkpoint_id parent_checkpoint_id type checkpoint metadata",
            "thread_id checkpoint_ns checkpoint_id",
        ),
        (
            "checkpoint_blobs",
            "thread_id checkpoint_ns channel version type blob",
            "thread_id checkpoint_ns channel version",
        ),
        (
            "checkpoint_writes",
            "thread_id checkpoint_ns checkpoint_id task_id idx channel type blob task_path",
            "thread_id checkpoint_ns checkpoint_id task_id idx",
        ),
    ],
)
def test_exact_source_columns_and_primary_keys(db, table, columns, pk):
    info = db.execute(f"PRAGMA table_info({table})").fetchall()
    assert [r["name"] for r in info] == columns.split()
    assert [r["name"] for r in sorted(info, key=lambda r: r["pk"]) if r["pk"]] == pk.split()


def insert_document(db, **overrides):
    row = dict(
        id=DOC,
        date="2026-11-14",
        title="Synthetic",
        document_key="document-deltas/target",
        workspace_id=HOUSE,
    )
    row.update(overrides)
    db.execute(
        f"INSERT INTO documents ({','.join(row)}) VALUES ({','.join('?' for _ in row)})",
        tuple(row.values()),
    )


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("phase", 0),
        ("phase", 10),
        ("doc_type", "unknown"),
        ("category", "unknown"),
        ("run_type", "monthly"),
        ("payload", "{bad"),
        ("workspace_id", "missing"),
        ("title", None),
        ("date", None),
        ("document_key", None),
        ("workspace_id", None),
    ],
)
def test_document_source_constraints(db, column, value):
    with pytest.raises(sqlite3.IntegrityError):
        insert_document(db, **{column: value})


@pytest.mark.parametrize(
    ("column", "values"),
    [
        ("phase", [None, *range(1, 10)]),
        ("run_type", [None, "baseline", "delta"]),
        (
            "category",
            [
                None,
                "synthesis",
                "macro",
                "asset-class",
                "equity",
                "sector",
                "alt-data",
                "institutional",
                "portfolio",
                "delta",
                "output",
                "rollup",
                "deep-dive",
                "learning",
                "planner",
            ],
        ),
        (
            "doc_type",
            [
                None,
                "Daily Digest",
                "Daily Delta",
                "Weekly Rollup",
                "Monthly Summary",
                "Deep Dive",
                "Research Delta",
                "Research Baseline Manifest",
                "Document Delta",
                "Research Changelog",
                "Rebalance Decision",
                "Asset Recommendation",
                "Deliberation Transcript",
                "Deliberation Session Index",
                "Market Thesis Exploration",
                "Thesis Vehicle Map",
                "PM Allocation Memo",
                "PM Direction Memo",
                "Commit Run",
                "Sector Report",
                "Evolution Sources",
                "Evolution Quality Log",
                "Evolution Proposals",
                "Pipeline Review",
                "Custom Research",
                "Beliefs",
                "Attention Plan",
            ],
        ),
    ],
)
def test_all_source_enum_values_remain_accepted(db, column, values):
    for index, value in enumerate(values):
        insert_document(db, id=str(index), document_key=str(index), **{column: value})


def test_natural_conflicts_preserve_ids_and_workspace_isolation(db):
    insert_document(db)
    db.execute(
        "INSERT INTO documents(id,date,title,document_key,workspace_id) VALUES (?,?,?,?,?) ON CONFLICT(workspace_id,date,document_key) DO UPDATE SET title=excluded.title",
        ("replacement", "2026-11-14", "Updated", "document-deltas/target", HOUSE),
    )
    assert tuple(db.execute("SELECT id,title FROM documents").fetchone()) == (DOC, "Updated")
    insert_document(db, id="system", workspace_id=SYSTEM)
    insert_document(db, id="private", workspace_id=PRIVATE)
    assert db.execute("SELECT count(*) FROM documents").fetchone()[0] == 3
    with pytest.raises(sqlite3.IntegrityError):
        insert_document(db, document_key="other")
    assert len(db.execute("PRAGMA foreign_key_list(documents)").fetchall()) == 1


def test_snapshot_unique_defaults_and_timestamp_triggers(db):
    db.execute(
        "INSERT INTO daily_snapshots(id,date,run_type,created_at,updated_at) VALUES ('snap','2026-11-14','baseline','2000-01-01T00:00:00Z',NULL)"
    )
    first = dict(db.execute("SELECT * FROM daily_snapshots").fetchone())
    assert first["updated_at"].endswith("Z")
    db.execute(
        "INSERT INTO daily_snapshots(id,date,run_type) VALUES ('new','2026-11-14','delta') ON CONFLICT(date) DO UPDATE SET run_type=excluded.run_type,updated_at='2001-01-01T00:00:00.123456Z'"
    )
    row = dict(db.execute("SELECT * FROM daily_snapshots").fetchone())
    assert (row["id"], row["created_at"], row["updated_at"]) == (
        "snap",
        first["created_at"],
        "2001-01-01T00:00:00.123456Z",
    )
    db.execute("UPDATE daily_snapshots SET digest_markdown='changed'")
    assert db.execute("SELECT updated_at FROM daily_snapshots").fetchone()[0] != row["updated_at"]
    for sql in [
        "INSERT INTO daily_snapshots(id,date,run_type) VALUES ('other','2026-11-14','delta')",
        "INSERT INTO daily_snapshots(id,date,run_type) VALUES ('snap','2026-11-15','delta')",
        "INSERT INTO daily_snapshots(id,date,run_type) VALUES ('bad','2026-11-15','monthly')",
        "UPDATE daily_snapshots SET snapshot='invalid'",
    ]:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)


@pytest.mark.parametrize(
    ("name", "columns"),
    [
        ("checkpoint_blobs_thread_id_idx", ["thread_id"]),
        ("checkpoint_writes_thread_id_idx", ["thread_id"]),
        ("checkpoints_thread_id_idx", ["thread_id"]),
        ("idx_archive_objects_owner_table", ["owner", "source_table"]),
        ("idx_docs_category_date", ["category", "date"]),
        ("idx_docs_date", ["date"]),
        ("idx_docs_doc_type_date", ["doc_type", "date"]),
        ("idx_docs_segment", ["segment"]),
        ("idx_documents_workspace_date", ["workspace_id", "date"]),
        ("idx_documents_workspace_key_date", ["workspace_id", "document_key", "date"]),
        ("idx_snapshots_date", ["date"]),
        ("idx_snapshots_run_type_date", ["run_type", "date"]),
    ],
)
def test_source_btree_indexes(db, name, columns):
    assert [r["name"] for r in db.execute(f"PRAGMA index_info({name})")] == columns
    info = db.execute(f"PRAGMA index_xinfo({name})").fetchall()
    for r in info:
        if r["name"] == "date":
            assert r["desc"] == 1


def claim(
    db,
    *,
    key="objects/synthetic",
    workspace=HOUSE,
    source="documents",
    identity=None,
    state="pending",
    digest="a" * 64,
    size=2,
):
    import json

    identity = (
        identity
        if identity is not None
        else dict(workspace_id=workspace, date="2026-11-14", document_key="document-deltas/target")
    )
    db.execute(
        "INSERT INTO archive_key_claims VALUES (?,?,?,?,?,?,?)",
        (
            key,
            workspace,
            source,
            json.dumps(identity, sort_keys=True, separators=(",", ":")),
            digest,
            size,
            state,
        ),
    )


def pointer(db, *, key="objects/synthetic", identity=None, digest="a" * 64, size=2):
    import json

    identity = (
        identity
        if identity is not None
        else dict(workspace_id=HOUSE, date="2026-11-14", document_key="document-deltas/target")
    )
    db.execute(
        "INSERT INTO archive_objects(source_table,source_key,r2_key,sha256,size) VALUES (?,?,?,?,?)",
        (
            "documents",
            json.dumps(identity, sort_keys=True, separators=(",", ":")),
            key,
            digest,
            size,
        ),
    )


def test_claim_lifecycle_guards_registry_and_owner(db):
    with pytest.raises(sqlite3.IntegrityError):
        pointer(db)  # no reservation
    claim(db)
    with pytest.raises(sqlite3.IntegrityError):
        pointer(db)  # not verified
    db.execute("UPDATE archive_key_claims SET state='verified'")
    pointer(db)
    row = db.execute("SELECT * FROM archive_objects").fetchone()
    assert (row["id"], row["owner"], row["status"]) == (1, "house", "archived")
    assert row["archived_at"].endswith("Z")
    for sql in [
        "UPDATE archive_key_claims SET state='pending'",
        "UPDATE archive_key_claims SET sha256='" + "b" * 64 + "'",
        "UPDATE archive_key_claims SET workspace_id='" + PRIVATE + "'",
        "DELETE FROM archive_key_claims",
        "UPDATE archive_objects SET size=3",
    ]:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
    for kwargs in [
        dict(key="other"),
        dict(digest="b" * 64),
        dict(size=3),
        dict(
            identity=dict(
                workspace_id=PRIVATE, date="2026-11-14", document_key="document-deltas/target"
            )
        ),
    ]:
        with pytest.raises(sqlite3.IntegrityError):
            pointer(db, **kwargs)
    with pytest.raises(sqlite3.IntegrityError):
        claim(db, key="foreign", workspace=HOUSE, identity={"workspace_id": PRIVATE})


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(digest="A" * 64),
        dict(digest="a" * 63),
        dict(digest="g" * 64),
        dict(size=-1),
        dict(state="expired"),
        dict(workspace="unknown"),
        dict(identity=[]),
        dict(identity=None, source="checkpoint_blobs"),
    ],
)
def test_invalid_claims_fail_closed(db, kwargs):
    with pytest.raises(sqlite3.IntegrityError):
        claim(db, **kwargs)


def test_thread_owner_is_required_immutable_and_survives_deletion(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO checkpoints(thread_id,checkpoint_id,checkpoint) VALUES ('thread','cp','{}')"
        )
    db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("thread", HOUSE))
    for ns in ["", "one", "two"]:
        db.execute(
            "INSERT INTO checkpoints(thread_id,checkpoint_ns,checkpoint_id,checkpoint) VALUES (?,?,?,?)",
            ("thread", ns, "cp", "{}"),
        )
        db.execute(
            "INSERT INTO checkpoint_blobs(thread_id,checkpoint_ns,channel,version,type,blob) VALUES (?,?,?,?,?,?)",
            ("thread", ns, "channel", "1", "bytes", b"\x00\xff"),
        )
        db.execute(
            "INSERT INTO checkpoint_writes(thread_id,checkpoint_ns,checkpoint_id,task_id,idx,channel) VALUES (?,?,?,?,?,?)",
            ("thread", ns, "cp", "task", -1, "__error__"),
        )
    assert db.execute("SELECT metadata FROM checkpoints LIMIT 1").fetchone()[0] == "{}"
    assert db.execute("SELECT task_path FROM checkpoint_writes LIMIT 1").fetchone()[0] == ""
    assert db.execute("SELECT blob FROM checkpoint_blobs LIMIT 1").fetchone()[0] == b"\x00\xff"
    for sql in [
        "UPDATE checkpoint_thread_owners SET workspace_id='" + PRIVATE + "'",
        "DELETE FROM checkpoint_thread_owners",
        "UPDATE checkpoints SET thread_id='unowned'",
        "UPDATE checkpoint_blobs SET thread_id='unowned'",
        "UPDATE checkpoint_writes SET thread_id='unowned'",
        "UPDATE checkpoints SET checkpoint='null'",
        "UPDATE checkpoints SET metadata='[]'",
    ]:
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(sql)
    for table in ["checkpoints", "checkpoint_blobs", "checkpoint_writes"]:
        db.execute(f"DELETE FROM {table}")
    assert db.execute("SELECT workspace_id FROM checkpoint_thread_owners").fetchone()[0] == HOUSE


@pytest.mark.parametrize(
    ("table", "column", "value", "encoded"),
    [
        ("documents", "date", date(2026, 11, 14), "2026-11-14"),
        ("documents", "id", UUID(DOC), DOC),
        ("documents", "phase", 9, 9),
        ("checkpoint_writes", "idx", -4, -4),
        ("archive_objects", "id", 9007199254740991, 9007199254740991),
        ("checkpoint_blobs", "blob", b"\x00\xff", b"\x00\xff"),
        (
            "daily_snapshots",
            "created_at",
            "2026-11-14T12:13:14.123456+02:00",
            "2026-11-14T10:13:14.123456Z",
        ),
        (
            "daily_snapshots",
            "updated_at",
            datetime(2026, 11, 14, tzinfo=UTC),
            "2026-11-14T00:00:00Z",
        ),
        (
            "documents",
            "payload",
            {"n": None, "v": "0.1000000000000000001", "b": False, "a": [0, -1, 1.25]},
            '{"a":[0,-1,1.25],"b":false,"n":null,"v":"0.1000000000000000001"}',
        ),
    ],
)
def test_precise_encoding(codecs, table, column, value, encoded):
    assert codecs.encode_column(table, column, value) == encoded
    decoded = codecs.decode_row(table, {column: encoded})[column]
    if column in ("payload", "blob", "phase", "idx", "id") and not isinstance(value, UUID):
        assert decoded == value
    else:
        assert decoded == encoded


def test_sql_null_is_distinct_from_json_null(codecs, db):
    insert_document(db)
    for value, stored in [(None, None), (codecs.JSON_NULL, "null"), ({"n": None}, '{"n":null}')]:
        encoded = codecs.encode_column("documents", "payload", value)
        db.execute("UPDATE documents SET payload=?", (encoded,))
        row = dict(db.execute("SELECT payload FROM documents").fetchone())
        assert row["payload"] == stored
        assert codecs.decode_row("documents", row)["payload"] == value
    assert codecs.encode_column(
        "archive_key_claims", "source_key", {"z": 1, "a": 2}
    ) == codecs.encode_column("archive_key_claims", "source_key", {"a": 2, "z": 1})


@pytest.mark.parametrize(
    ("table", "column", "value"),
    [
        ("documents", "payload", {"n": 9007199254740992}),
        ("documents", "payload", -9007199254740992),
        ("documents", "payload", float("nan")),
        ("documents", "payload", float("inf")),
        ("documents", "payload", {1: "bad"}),
        ("documents", "payload", Decimal("0.1")),
        ("documents", "payload", (1, 2)),
        ("documents", "payload", object()),
        ("archive_objects", "id", 9007199254740992),
        ("archive_objects", "size", True),
        ("documents", "phase", 2**31),
        ("checkpoint_writes", "idx", -(2**31) - 1),
        ("documents", "id", "not-uuid"),
        ("documents", "date", "2026-2-01"),
        ("documents", "date", "2026-02-30"),
        ("daily_snapshots", "created_at", "2026-11-14T12:00:00.1234567Z"),
        ("daily_snapshots", "created_at", "2026-11-14T12:00:00"),
        ("daily_snapshots", "created_at", datetime(2026, 11, 14)),  # noqa: DTZ001 — rejection fixture
        (
            "daily_snapshots",
            "created_at",
            datetime(2026, 11, 14, tzinfo=timezone(timedelta(seconds=30))),
        ),
        ("checkpoint_blobs", "blob", [0, 255]),
        ("documents", "title", 7),
        ("checkpoints", "metadata", []),
        ("archive_objects", "source_key", None),
        ("unknown", "id", "x"),
        ("documents", "made_up", "x"),
    ],
)
def test_unsafe_encoding_rejected(codecs, table, column, value):
    with pytest.raises((ValueError, TypeError)):
        codecs.encode_column(table, column, value)


@pytest.mark.parametrize(
    ("table", "row"),
    [
        ("documents", {"payload": "NaN"}),
        ("documents", {"payload": '{"n":9007199254740992}'}),
        ("documents", {"payload": '{"n":1,"n":2}'}),
        ("checkpoints", {"metadata": "null"}),
        ("checkpoint_blobs", {"blob": [0, 255]}),
        ("documents", {"title": 4}),
        ("documents", {"unknown": "x"}),
        ("unknown", {}),
    ],
)
def test_corrupt_decode_rejected(codecs, table, row):
    with pytest.raises((ValueError, TypeError)):
        codecs.decode_row(table, row)


def test_package_modules_contract():
    """Missing artifact API must fail before a caller can apply the schema."""
    assert importlib.util.find_spec("digiquant.data.store.d1_schema") is not None
    assert importlib.util.find_spec("digiquant.data.store.d1_codecs") is not None


@pytest.mark.parametrize("table", ["checkpoints", "checkpoint_blobs", "checkpoint_writes"])
def test_imported_unowned_threads_cannot_be_claimed_or_deleted(db, table):
    # Model historical unowned rows without reading any imported data. Only the
    # fixture disables an insert guard to construct otherwise unreachable state.
    db.execute(f"DROP TRIGGER {table}_owner_insert")
    sql = {
        "checkpoints": "INSERT INTO checkpoints(thread_id,checkpoint_id,checkpoint) VALUES ('imported','cp','{}')",
        "checkpoint_blobs": "INSERT INTO checkpoint_blobs(thread_id,channel,version,type) VALUES ('imported','x','1','empty')",
        "checkpoint_writes": "INSERT INTO checkpoint_writes(thread_id,checkpoint_id,task_id,idx,channel) VALUES ('imported','cp','task',0,'x')",
    }[table]
    db.execute(sql)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("imported", HOUSE))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f"DELETE FROM {table}")
    assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 1


def test_sql_blob_and_json_null_roundtrip_and_composite_uniqueness(db, codecs):
    db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("thread", HOUSE))
    for version, value in [("1", b"\x00\xff"), ("2", None), ("3", b"")]:
        db.execute(
            "INSERT INTO checkpoint_blobs(thread_id,channel,version,type,blob) VALUES (?,?,?,?,?)",
            (
                "thread",
                "x",
                version,
                "bytes",
                codecs.encode_column("checkpoint_blobs", "blob", value),
            ),
        )
        row = dict(
            db.execute("SELECT blob FROM checkpoint_blobs WHERE version=?", (version,)).fetchone()
        )
        assert codecs.decode_row("checkpoint_blobs", row)["blob"] == value
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO checkpoint_blobs(thread_id,channel,version,type) VALUES ('thread','x','1','empty')"
        )
    claim(db)
    db.execute("UPDATE archive_key_claims SET state='verified'")
    pointer(db)
    with pytest.raises(sqlite3.IntegrityError):
        pointer(db)
    # Explicit historic integer IDs are preserved; automatic identity advances.
    db.execute("DELETE FROM archive_objects")
    db.execute(
        "INSERT INTO archive_objects(id,source_table,source_key,r2_key,sha256,size) SELECT 500,source_table,source_key,r2_key,sha256,size FROM archive_key_claims"
    )
    assert db.execute("SELECT id FROM archive_objects").fetchone()[0] == 500
    db.execute("DELETE FROM archive_objects")
    pointer(db)
    assert db.execute("SELECT id FROM archive_objects").fetchone()[0] == 501


def test_registry_conflict_blocks_reservation_even_with_house_label(db):
    db.execute("DROP TRIGGER archive_objects_verified_insert")
    pointer(
        db,
        identity={
            "workspace_id": PRIVATE,
            "date": "2026-11-14",
            "document_key": "document-deltas/target",
        },
    )
    assert db.execute("SELECT owner FROM archive_objects").fetchone()[0] == "house"
    with pytest.raises(sqlite3.IntegrityError):
        claim(db)
    assert db.execute("SELECT count(*) FROM archive_key_claims").fetchone()[0] == 0


def test_claim_conflicting_identity_and_replacement_cannot_reassign_key(db):
    claim(db)
    with pytest.raises(sqlite3.IntegrityError):
        claim(db, workspace=PRIVATE)
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT OR REPLACE INTO archive_key_claims SELECT r2_key,?,source_table,source_key,sha256,size,state FROM archive_key_claims",
            (PRIVATE,),
        )
    db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("thread", HOUSE))
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT OR REPLACE INTO checkpoint_thread_owners VALUES (?,?)", ("thread", PRIVATE)
        )
    assert db.execute("SELECT workspace_id FROM checkpoint_thread_owners").fetchone()[0] == HOUSE


@pytest.mark.parametrize("table", ["checkpoints", "checkpoint_blobs", "checkpoint_writes"])
def test_checkpoint_thread_identity_cannot_move_to_a_different_owner(db, table):
    db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("thread", HOUSE))
    db.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("foreign", PRIVATE))
    statements = {
        "checkpoints": "INSERT INTO checkpoints(thread_id,checkpoint_id,checkpoint) VALUES ('thread','cp','{}')",
        "checkpoint_blobs": "INSERT INTO checkpoint_blobs(thread_id,channel,version,type) VALUES ('thread','x','1','empty')",
        "checkpoint_writes": "INSERT INTO checkpoint_writes(thread_id,checkpoint_id,task_id,idx,channel) VALUES ('thread','cp','task',0,'x')",
    }
    db.execute(statements[table])
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(f"UPDATE {table} SET thread_id='foreign'")


def test_exact_numeric_and_timestamp_values_survive_sql_readback(db, codecs):
    payload = {
        "safe": 9007199254740991,
        "negative": -9007199254740991,
        "fraction": 1.25,
        "decimal": "0.1000000000000000001",
        "zero": 0,
        "false": False,
        "null": None,
    }
    insert_document(db, payload=codecs.encode_column("documents", "payload", payload))
    stored = dict(db.execute("SELECT payload FROM documents").fetchone())
    assert codecs.decode_row("documents", stored) == {"payload": payload}
    stamp = codecs.encode_column(
        "daily_snapshots", "created_at", "2026-11-14T12:13:14.123456+02:00"
    )
    db.execute(
        "INSERT INTO daily_snapshots(id,date,run_type,created_at) VALUES (?,?,?,?)",
        (DOC, "2026-11-14", "baseline", stamp),
    )
    row = dict(db.execute("SELECT created_at FROM daily_snapshots").fetchone())
    assert codecs.decode_row("daily_snapshots", row) == {
        "created_at": "2026-11-14T10:13:14.123456Z"
    }
