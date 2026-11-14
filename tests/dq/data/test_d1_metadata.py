"""Task 3 contract: bounded metadata client over the shared source tables.

Calls the unchanged research publishers and prior-context loader. Local D1 is
selected only with D1_LOCAL_TEST=1, through the Task 2 harness.
"""

from __future__ import annotations

import hashlib
import importlib
from datetime import date

import pytest
from digiquant.dashboard.overlay.persist import is_private_workspace
from digiquant.dashboard.tenancy import house_workspace_id, system_workspace_id
from digiquant.data.store.d1_codecs import encode_column
from digiquant.ops.checkpoint_archive import compress_payload
from digiquant.research.supabase_io import (
    load_prior_context,
    publish_daily_snapshot,
    publish_document,
)

pytest_plugins = ["tests.dq.data.conftest_d1"]
pytestmark = pytest.mark.unit

HOUSE = str(house_workspace_id())
SYSTEM = str(system_workspace_id())
PRIVATE = "33333333-3333-4333-8333-333333333333"
_DELETABLE = (
    "archive_objects",
    "checkpoint_writes",
    "checkpoint_blobs",
    "checkpoints",
    "documents",
    "daily_snapshots",
)


class RecordingExecutor:
    """Fails the test if a rejected builder reaches SQL."""

    def __init__(self) -> None:
        self.calls: list[object] = []

    def execute(self, sql: str, params: object) -> list[dict[str, object]]:
        self.calls.append(sql)
        raise AssertionError("executor execute was called")

    def batch(self, statements: object) -> list[list[dict[str, object]]]:
        self.calls.append(statements)
        raise AssertionError("executor batch was called")


@pytest.fixture
def metadata():
    return importlib.import_module("digiquant.data.store.d1")


@pytest.fixture
def executor(sql_backend):
    from digiquant.data.store.d1_schema import schema_sql

    from tests.dq.data.conftest_d1 import sql_statements

    api = importlib.import_module("digiquant.data.store.d1_executor")
    bound = sql_backend(api)
    present = {
        row["name"]
        for row in bound.execute("SELECT name FROM sqlite_master WHERE type = 'table'", ())
    }
    if "workspaces" not in present:
        bound.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)", ())
    if "documents" not in present:
        for statement in sql_statements(schema_sql()):
            bound.execute(statement, ())
    for workspace in (HOUSE, SYSTEM, PRIVATE):
        bound.execute(
            "INSERT INTO workspaces (id) SELECT ? WHERE NOT EXISTS "
            "(SELECT 1 FROM workspaces WHERE id = ?)",
            (workspace, workspace),
        )
    for table in _DELETABLE:
        bound.execute(f'DELETE FROM "{table}"', ())
    return bound


def _client(metadata, executor, workspace_id: str):
    return metadata.D1MetadataClient(executor, workspace_id=workspace_id)


def _publish(client, *, workspace_id: str, document_key: str, date_str: str, title: str):
    return publish_document(
        client=client,
        document_key=document_key,
        payload={"segment": "macro", "date": date_str, "headline": title},
        doc_type=None,
        run_type="baseline",
        title=title,
        date_str=date_str,
        category="output",
        workspace_id=workspace_id,
    )


def _snapshot(client, *, workspace_id: str, date_str: str, headline: str):
    return publish_daily_snapshot(
        client=client,
        date_str=date_str,
        snapshot={"segment": "macro", "date": date_str, "headline": headline},
        run_type="baseline",
        digest_markdown=headline,
        workspace_id=workspace_id,
    )


def test_publish_replays_keep_stable_artifact_ids(metadata, executor):
    client = _client(metadata, executor, HOUSE)
    first = _publish(
        client, workspace_id=HOUSE, document_key="brief", date_str="2026-01-10", title="one"
    )
    second = _publish(
        client, workspace_id=HOUSE, document_key="brief", date_str="2026-01-10", title="two"
    )
    snap = _snapshot(client, workspace_id=HOUSE, date_str="2026-01-20", headline="digest")
    again = _snapshot(client, workspace_id=HOUSE, date_str="2026-01-20", headline="digest")

    assert first.table == "documents"
    assert first.row_id == second.row_id
    assert first.row_id != "brief"
    assert snap.table == "daily_snapshots"
    assert snap.row_id == again.row_id
    assert snap.row_id != "2026-01-20"
    stored = executor.execute("SELECT id, title FROM documents", ())
    assert stored == [{"id": first.row_id, "title": "two"}]


def test_prior_rows_are_workspace_scoped_and_snapshots_are_shared(metadata, executor, monkeypatch):
    monkeypatch.setenv("DIGIQUANT_OVERLAY_PERSIST", "1")
    house = _client(metadata, executor, HOUSE)
    private = _client(metadata, executor, PRIVATE)
    _publish(house, workspace_id=HOUSE, document_key="brief", date_str="2026-01-10", title="house")
    _publish(
        private,
        workspace_id=PRIVATE,
        document_key="brief",
        date_str="2026-01-11",
        title="private",
    )
    _snapshot(house, workspace_id=HOUSE, date_str="2026-01-20", headline="shared")
    run_date = date(2026, 2, 1)

    house_prior = load_prior_context(
        client=house, run_date=run_date, workspace_id=HOUSE, documents_lookback_days=30
    )
    private_prior = load_prior_context(
        client=private, run_date=run_date, workspace_id=PRIVATE, documents_lookback_days=30
    )

    assert set(house_prior.latest_segments) == {"brief"}
    assert house_prior.latest_segments["brief"]["payload"]["headline"] == "house"
    assert private_prior.latest_segments["brief"]["payload"]["headline"] == "private"
    assert [row["date"] for row in house_prior.last_snapshots] == ["2026-01-20"]
    assert [row["snapshot"]["headline"] for row in private_prior.last_snapshots] == ["shared"]
    narrowed = (
        house.table("documents")
        .select("document_key")
        .in_("document_key", ["brief", "missing"])
        .order("date", desc=False)
        .limit(10)
        .execute()
    )
    assert narrowed.data == [{"document_key": "brief"}]
    with pytest.raises(ValueError):
        load_prior_context(client=house, run_date=run_date, workspace_id=PRIVATE)


def test_private_snapshot_writes_are_refused_for_house_and_system_paths(metadata, executor):
    private = _client(metadata, executor, PRIVATE)
    system = _client(metadata, executor, SYSTEM)
    assert is_private_workspace(PRIVATE)
    assert not is_private_workspace(HOUSE)
    assert not is_private_workspace(SYSTEM)
    with pytest.raises(ValueError, match="overlay workspaces must not upsert"):
        _snapshot(private, workspace_id=PRIVATE, date_str="2026-04-03", headline="nope")
    with pytest.raises(ValueError):
        private.table("daily_snapshots").upsert(
            {
                "date": "2026-04-03",
                "run_type": "baseline",
                "snapshot": {"segment": "macro", "headline": "direct"},
            },
            on_conflict="date",
        ).execute()
    published = _snapshot(system, workspace_id=SYSTEM, date_str="2026-04-02", headline="system")
    assert published.row_id
    assert executor.execute("SELECT date FROM daily_snapshots", ()) == [{"date": "2026-04-02"}]


def test_foreign_pointer_and_checkpoint_are_rejected(metadata, executor):
    house = _client(metadata, executor, HOUSE)
    published = _publish(
        house, workspace_id=HOUSE, document_key="brief", date_str="2026-01-10", title="live"
    )
    executor.execute(
        "UPDATE documents SET payload = NULL WHERE workspace_id = ? AND document_key = ?",
        (HOUSE, "brief"),
    )
    raw = b'{"headline":"FOREIGN"}'
    blob = compress_payload(raw)
    digest = hashlib.sha256(blob).hexdigest()
    source_key = '{"date":"2026-01-10","document_key":"brief","workspace_id":"' + PRIVATE + '"}'
    executor.execute(
        "INSERT INTO archive_key_claims "
        "(r2_key, workspace_id, source_table, source_key, sha256, size, state) "
        "VALUES (?, ?, 'documents', ?, ?, ?, 'verified')",
        ("objects/foreign", PRIVATE, source_key, digest, len(blob)),
    )
    executor.execute(
        "INSERT INTO archive_objects "
        "(source_table, source_key, r2_key, sha256, size) VALUES ('documents', ?, ?, ?, ?)",
        (source_key, "objects/foreign", digest, len(blob)),
    )
    executor.execute(
        "INSERT INTO checkpoint_thread_owners (thread_id, workspace_id) VALUES (?, ?)",
        ("foreign-thread", PRIVATE),
    )
    executor.execute(
        "INSERT INTO checkpoints "
        "(thread_id, checkpoint_ns, checkpoint_id, checkpoint) VALUES (?, '', 'cp-1', '{}')",
        ("foreign-thread",),
    )

    class Store:
        def get(self, key: str) -> bytes:
            assert key == "objects/foreign"
            return blob

    prior = load_prior_context(
        client=house,
        run_date=date(2026, 2, 1),
        workspace_id=HOUSE,
        store=Store(),
        documents_lookback_days=30,
    )
    assert prior.latest_segments["brief"]["payload"] is None
    with pytest.raises(ValueError):
        house.table("archive_objects").select("*").eq("source_table", "documents").eq(
            "source_key->>workspace_id", PRIVATE
        ).eq("source_key->>document_key", "brief").eq("source_key->>date", "2026-01-10").execute()
    hidden = (
        house.table("archive_objects")
        .select("r2_key")
        .eq("source_table", "documents")
        .eq("source_key->>document_key", "brief")
        .eq("source_key->>date", "2026-01-10")
        .execute()
    )
    assert hidden.data == []
    with pytest.raises(ValueError):
        house.table("checkpoints").select("thread_id").eq("thread_id", "foreign-thread").execute()
    owned = house.table("checkpoints").select("thread_id").limit(10).execute()
    assert owned.data == []
    executor.execute(
        "INSERT INTO checkpoint_thread_owners (thread_id, workspace_id) VALUES (?, ?)",
        ("house-thread", HOUSE),
    )
    written = (
        house.table("checkpoints")
        .insert(
            {
                "thread_id": "house-thread",
                "checkpoint_ns": "",
                "checkpoint_id": "cp-house",
                "checkpoint": {"format": 1},
                "metadata": {},
            }
        )
        .execute()
    )
    assert written.data[0]["checkpoint_id"] == "cp-house"
    visible = (
        house.table("checkpoints").select("checkpoint_id").eq("thread_id", "house-thread").execute()
    )
    assert [row["checkpoint_id"] for row in visible.data] == ["cp-house"]
    with pytest.raises(ValueError):
        house.table("checkpoints").insert(
            {
                "thread_id": "foreign-thread",
                "checkpoint_ns": "",
                "checkpoint_id": "cp-foreign-2",
                "checkpoint": {"format": 1},
            }
        ).execute()
    assert executor.execute(
        "SELECT count(*) AS n FROM checkpoints WHERE thread_id = ?",
        ("foreign-thread",),
    ) == [{"n": 1}]
    assert published.row_id


def test_rejected_operations_do_not_reach_the_executor(metadata):
    guard = RecordingExecutor()
    client = _client(metadata, guard, HOUSE)
    rejected = (
        lambda: client.table("documents; drop table documents").select("*").execute(),
        lambda: client.table("documents").select("date; drop table documents").limit(1).execute(),
        lambda: client.table("documents").select("id").eq("id; drop", "x").execute(),
        lambda: client.table("documents").select("id").order("date; drop", desc=True).execute(),
        lambda: client.table("checkpoint_thread_owners").select("*").execute(),
        lambda: client.table("archive_key_claims").select("*").execute(),
        lambda: client.table("documents").update({"title": "x"}).execute(),
        lambda: client.table("documents").update({"title": "x"}).eq("date", "2026-01-10").execute(),
        lambda: (
            client.table("documents")
            .insert(
                [{"date": "2026-01-10", "title": "t", "document_key": f"k{i}"} for i in range(101)]
            )
            .execute()
        ),
        lambda: client.table("documents").select("id").limit(501).execute(),
        lambda: client.table("documents").select("id").range(0, 500).execute(),
        lambda: (
            client.table("documents")
            .upsert(
                {"date": "2026-01-10", "title": "t", "document_key": "k"},
                on_conflict="id; drop table documents",
            )
            .execute()
        ),
        lambda: client.table("archive_objects").select("sha256").eq("sha256", "ab" * 32).execute(),
        lambda: (
            client.table("archive_objects").select("r2_key").eq("r2_key", "objects/any").execute()
        ),
        lambda: client.table("documents").select("id").eq("workspace_id", PRIVATE).execute(),
        lambda: client.table("no-such-table").select("*").execute(),
    )
    for call in rejected:
        with pytest.raises(ValueError):
            call()
    builder = client.table("documents")
    for name in ("delete", "rpc", "join"):
        with pytest.raises(AttributeError):
            getattr(builder, name)()
    held = [{"date": "2026-01-10", "title": "t", "document_key": "held"}]
    insert = client.table("documents").insert(held)
    held.extend(
        {"date": "2026-01-10", "title": "t", "document_key": f"held-{i}"} for i in range(100)
    )
    upsert_rows = [{"date": "2026-01-10", "title": "t", "document_key": "held-upsert"}]
    upsert = client.table("documents").upsert(upsert_rows)
    upsert_rows.extend(
        {"date": "2026-01-10", "title": "t", "document_key": f"up-{i}"} for i in range(100)
    )
    for call in (insert.execute, upsert.execute):
        with pytest.raises(ValueError, match="mutation batch limit"):
            call()
    assert guard.calls == []


def test_update_applies_every_predicate(metadata, executor):
    client = _client(metadata, executor, HOUSE)
    _publish(client, workspace_id=HOUSE, document_key="brief", date_str="2026-01-10", title="one")
    stored = (
        client.table("documents").select("id,title,content").eq("document_key", "brief").execute()
    )
    doc_id = stored.data[0]["id"]

    def content():
        rows = client.table("documents").select("content").eq("id", doc_id).execute()
        return rows.data[0]["content"]

    mismatched = (
        client.table("documents")
        .update({"content": "replacement"})
        .eq("id", doc_id)
        .eq("date", "1999-01-01")
    )
    duplicated = (
        client.table("documents")
        .update({"content": "replacement"})
        .eq("id", doc_id)
        .eq("id", "00000000-0000-4000-8000-000000000001")
    )
    older = (
        client.table("documents")
        .update({"content": "replacement"})
        .eq("id", doc_id)
        .lt("date", "2026-01-01")
    )
    for query in (mismatched, duplicated, older):
        with pytest.raises(ValueError, match="matched no row"):
            query.execute()
        assert content() is None
    changed = (
        client.table("documents")
        .update({"content": "replacement"})
        .eq("id", doc_id)
        .eq("title", "one")
        .execute()
    )
    assert changed.data[0]["content"] == "replacement"
    assert content() == "replacement"


def test_archive_write_requires_verified_claim_and_keeps_id(metadata, executor):
    client = _client(metadata, executor, HOUSE)
    source = {
        "workspace_id": HOUSE,
        "document_key": "brief",
        "date": "2026-01-10",
    }
    row = {
        "source_table": "documents",
        "source_key": source,
        "r2_key": "objects/house/brief",
        "sha256": "ab" * 32,
        "size": 4,
    }
    with pytest.raises(ValueError):
        client.table("archive_objects").insert(row).execute()
    assert executor.execute("SELECT id FROM archive_objects", ()) == []
    executor.execute(
        "INSERT INTO archive_key_claims "
        "(r2_key, workspace_id, source_table, source_key, sha256, size, state) "
        "VALUES (?, ?, 'documents', ?, ?, ?, 'verified')",
        (
            row["r2_key"],
            HOUSE,
            encode_column("archive_objects", "source_key", source),
            row["sha256"],
            row["size"],
        ),
    )
    first = client.table("archive_objects").insert(dict(row)).execute()
    second = client.table("archive_objects").upsert(dict(row), on_conflict="r2_key").execute()
    assert first.data[0]["id"] == second.data[0]["id"]
    assert executor.execute("SELECT count(*) AS n FROM archive_objects", ()) == [{"n": 1}]


def test_inclusive_range_returns_the_bounded_window(metadata, executor):
    client = _client(metadata, executor, HOUSE)
    for day, key in (("2026-05-01", "a"), ("2026-05-02", "b"), ("2026-05-03", "c")):
        _publish(client, workspace_id=HOUSE, document_key=key, date_str=day, title=key)
    window = (
        client.table("documents")
        .select("document_key")
        .order("date", desc=False)
        .range(1, 2)
        .execute()
    )
    assert [row["document_key"] for row in window.data] == ["b", "c"]
    capped = client.table("documents").select("document_key").execute()
    assert len(capped.data) == 3
