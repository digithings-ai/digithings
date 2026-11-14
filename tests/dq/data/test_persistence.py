"""Construction validates caller-owned version-1 stores without provisioning."""

import sqlite3

import pytest
from digiquant.dashboard.tenancy import house_workspace_id, system_workspace_id
from digiquant.data.store.d1_schema import schema_sql
from digiquant.ops.checkpoint_archive import FileBackend

from digiquant.data import store as api

pytestmark = pytest.mark.unit
HOUSE = str(house_workspace_id())
PRIVATE = "33333333-3333-4333-8333-333333333333"


def database(path=":memory:"):
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)")
    connection.executemany(
        "INSERT INTO workspaces VALUES (?)", [(HOUSE,), (str(system_workspace_id()),), (PRIVATE,)]
    )
    connection.commit()
    connection.executescript(schema_sql())
    return connection


def test_exports():
    for name in (
        "D1MetadataClient",
        "SQLExecutor",
        "BoundStatement",
        "D1Executor",
        "SQLiteExecutor",
        "build_persistence",
        "PersistenceBundle",
    ):
        assert name in api.__all__
        assert getattr(api, name)


@pytest.mark.parametrize("backend", ["sqlite", "d1"])
def test_explicit_backend_never_reads_supabase(monkeypatch, tmp_path, backend):
    from digiquant.data.store import client
    from digiquant.research import supabase_io

    def forbidden(*a, **kw):
        raise AssertionError("Supabase configuration accessed")

    monkeypatch.setattr(client, "digiquant_credentials", forbidden)
    monkeypatch.setattr(supabase_io.SupabaseConfig, "from_env", forbidden)
    connection = database()
    executor = api.SQLiteExecutor(connection)
    store = FileBackend(tmp_path)
    with api.build_persistence(
        backend=backend, workspace_id=HOUSE, executor=executor, archive_store=store
    ) as bundle:
        assert bundle.client.archive_publisher.store is store
        assert bundle.checkpointer is not None
        assert bundle.archive_store is store
    bundle.close()
    assert connection.execute("SELECT 1").fetchone() == (1,)
    store.put("still-open", b"ok")
    connection.close()


@pytest.mark.parametrize("backend", ["sqlite", "d1"])
def test_missing_resources(backend, tmp_path):
    with pytest.raises(ValueError):
        api.build_persistence(
            backend=backend, workspace_id=HOUSE, archive_store=FileBackend(tmp_path)
        )
    connection = database()
    with pytest.raises(ValueError):
        api.build_persistence(
            backend=backend, workspace_id=HOUSE, executor=api.SQLiteExecutor(connection)
        )
    connection.close()


def test_legacy_factory(monkeypatch):
    from digiquant.data.store import client
    from digiquant.research import supabase_io

    sentinel = object()
    for value in (None, sentinel):
        monkeypatch.setattr(client, "build_digiquant_client", lambda: value)
        bundle = api.build_persistence(backend="supabase", workspace_id=HOUSE)
        assert bundle.client is value
        assert bundle.checkpointer is None
    cfg = supabase_io.SupabaseConfig("unused", "unused")
    monkeypatch.setattr(
        supabase_io, "build_client", lambda config: sentinel if config is cfg else None
    )
    assert (
        api.build_persistence(backend="supabase", workspace_id=HOUSE, supabase_config=cfg).client
        is sentinel
    )


@pytest.mark.parametrize("damage", ["table", "index", "trigger", "parent", "digest", "redactor"])
def test_rejects_invalid_setup(monkeypatch, tmp_path, damage):
    from digigraph.graph import mcp_checkpoint_redact
    from digiquant.data.store import persistence

    connection = database()
    if damage in ("table", "index", "trigger"):
        kind = damage
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type=? AND sql IS NOT NULL AND name != 'workspaces'",
            (kind,),
        ).fetchone()
        connection.execute(f'DROP {kind} "{row[0]}"')
    elif damage == "parent":
        connection.execute("PRAGMA foreign_keys=OFF")
        connection.execute("DROP TABLE workspaces")
        connection.execute("CREATE TABLE workspaces (id TEXT)")
        connection.execute("PRAGMA foreign_keys=ON")
    elif damage == "digest":
        monkeypatch.setattr(persistence, "schema_digest", lambda: "bad")
    else:
        monkeypatch.setattr(mcp_checkpoint_redact, "McpTokenRedactingCheckpointer", None)
    with pytest.raises((ValueError, RuntimeError)):
        api.build_persistence(
            backend="sqlite",
            workspace_id=HOUSE,
            connection=connection,
            archive_store=FileBackend(tmp_path),
        )
    connection.close()


def test_no_provisioning(tmp_path):
    connection = sqlite3.connect(":memory:")
    with pytest.raises(ValueError):
        api.build_persistence(
            backend="sqlite",
            workspace_id=HOUSE,
            connection=connection,
            archive_store=FileBackend(tmp_path),
        )
    assert connection.execute("SELECT name FROM sqlite_master").fetchall() == []
    connection.close()


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE INDEX unexpected_index ON documents(title)",
        "CREATE TRIGGER unexpected_trigger AFTER INSERT ON documents BEGIN DELETE FROM documents; END",
    ],
)
def test_rejects_extra_owned_schema(tmp_path, sql):
    connection = database()
    connection.execute(sql)
    with pytest.raises(ValueError):
        api.build_persistence(
            backend="sqlite",
            workspace_id=HOUSE,
            connection=connection,
            archive_store=FileBackend(tmp_path),
        )
    connection.close()


def test_rejects_ambiguous_resources(tmp_path):
    connection = database()
    executor = api.SQLiteExecutor(connection)
    store = FileBackend(tmp_path)
    with pytest.raises(ValueError):
        api.build_persistence(
            backend="sqlite",
            workspace_id=HOUSE,
            connection=connection,
            executor=executor,
            archive_store=store,
        )
    with pytest.raises(ValueError):
        api.build_persistence(
            backend="d1", workspace_id=HOUSE, connection=connection, archive_store=store
        )
    with pytest.raises(ValueError):
        api.build_persistence(backend="unknown", workspace_id=HOUSE)
    connection.close()


def test_parent_may_have_other_owner_managed_columns(tmp_path):
    connection = database()
    connection.execute("ALTER TABLE workspaces ADD COLUMN display_name TEXT")
    with api.build_persistence(
        backend="sqlite",
        workspace_id=HOUSE,
        connection=connection,
        archive_store=FileBackend(tmp_path),
    ) as bundle:
        assert bundle.client is not None
    connection.close()
