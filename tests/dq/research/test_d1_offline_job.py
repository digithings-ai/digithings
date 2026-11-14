"""Bounded synthetic consumption. D1 requires an already-running loopback fixture."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import pytest
from digigraph.graph.pipeline_builder import NodeSpec, PipelinePhase
from digiquant.data.store import D1Executor, build_persistence
from digiquant.data.store.d1_schema import schema_sql
from digiquant.ops.checkpoint_archive import FileBackend, archive_documents, read_archived_document
from digiquant.ops.checkpoint_resume import resume_graph
from digiquant.research import graph as research_graph
from digiquant.research import supabase_io
from digiquant.research.state import ResearchState

from tests.dq.data.conftest_d1 import sql_statements
from tests.dq.data.test_persistence import HOUSE, PRIVATE, database

pytest_plugins = ["tests.dq.data.conftest_d1"]
pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def forbid_cloud(monkeypatch):
    import psycopg
    import supabase
    from digiquant.data.store import client

    def forbidden(*args, **kwargs):
        raise AssertionError("cloud constructor forbidden")

    monkeypatch.setattr(supabase, "create_client", forbidden)
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(supabase_io, "build_client", forbidden)
    monkeypatch.setattr(client, "build_digiquant_client", forbidden)
    monkeypatch.setenv("DIGIQUANT_OVERLAY_PERSIST", "1")


@pytest.fixture(params=["sqlite", "d1"] if os.getenv("D1_LOCAL_TEST") == "1" else ["sqlite"])
def resources(request, tmp_path):
    store = FileBackend(tmp_path / "objects")
    if request.param == "sqlite":
        path = tmp_path / "metadata.sqlite"
        connection = database(path)

        def reopen():
            nonlocal connection
            connection.close()
            import sqlite3

            connection = sqlite3.connect(path, check_same_thread=False)

        yield (
            "sqlite",
            lambda workspace: build_persistence(
                backend="sqlite", workspace_id=workspace, connection=connection, archive_store=store
            ),
            reopen,
        )
        connection.close()
        return
    # Never start Wrangler. Caller supplies a disposable, already-running test worker.
    import httpx

    url = os.getenv("D1_LOCAL_TEST_URL", "")
    parsed = urlparse(url)
    if parsed.hostname not in ("127.0.0.1", "::1", "localhost"):
        pytest.fail("local D1 unavailable: supply an already-running loopback D1_LOCAL_TEST_URL")
    with httpx.Client(base_url=url, trust_env=False, timeout=10) as client:
        executor = D1Executor(lambda payload: client.post("/", json=payload))
        executor.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)", ())
        for statement in sql_statements(schema_sql()):
            executor.execute(statement, ())
        from digiquant.dashboard.tenancy import system_workspace_id

        for workspace in (HOUSE, PRIVATE, str(system_workspace_id())):
            executor.execute("INSERT INTO workspaces VALUES (?)", (workspace,))
        yield (
            "d1",
            lambda workspace: build_persistence(
                backend="d1", workspace_id=workspace, executor=executor, archive_store=store
            ),
            lambda: None,
        )


def test_publish_prior_archive_hydrate(resources):
    kind, factory, _ = resources
    bundles = [factory(workspace) for workspace in (HOUSE, PRIVATE)]
    payload = {
        "headline": "synthetic",
        "n": None,
        "safe": 9007199254740991,
        "decimal": "0.1000000000000000001",
        "real": 0.125,
    }
    for workspace, bundle in zip((HOUSE, PRIVATE), bundles, strict=True):
        ids = []
        for day in ("2026-11-12", "2026-11-13"):
            kwargs = dict(
                client=bundle.client,
                document_key="document-deltas/target",
                payload=payload,
                doc_type=None,
                run_type="delta",
                title=kind,
                date_str=day,
                workspace_id=workspace,
            )
            first = supabase_io.publish_document(**kwargs)
            assert supabase_io.publish_document(**kwargs).row_id == first.row_id
            ids.append(first.row_id)
        assert len(set(ids)) == 2
        prior = supabase_io.load_prior_context(
            client=bundle.client, run_date=date(2026, 11, 14), workspace_id=workspace
        )
        assert prior.latest_segments["document-deltas/target"]["payload"] == payload
        assert archive_documents(bundle.client, bundle.archive_store, workspace) == 1
        assert archive_documents(bundle.client, bundle.archive_store, workspace) == 0
        assert (
            read_archived_document(
                bundle.client,
                bundle.archive_store,
                workspace_id=workspace,
                document_key="document-deltas/target",
                date_str="2026-11-12",
            )
            == payload
        )
        rows = bundle.client.table("documents").select("*").execute().data
        assert len(rows) == 2
        assert {row["workspace_id"] for row in rows} == {workspace}
        assert {str(row["id"]) for row in rows} == set(ids)


def test_fresh_research_graph_crash_reopen_resume(resources, monkeypatch):
    _, factory, reopen = resources
    fail = [True]
    calls = []
    cutoff = datetime(2026, 11, 14, 7, 8, 9, 123456, tzinfo=timezone.utc)

    def preflight(state):
        calls.append(str(state.run_id))
        return {"knowledge_cutoff_at": cutoff, "research_state_pin": {"n": None, "v": 0.125}}

    def finish(state):
        if fail[0]:
            raise RuntimeError("synthetic crash")
        assert state.knowledge_cutoff_at == cutoff
        return {"research_state_status": "complete"}

    monkeypatch.setattr(research_graph, "build_preflight_node", lambda deps: preflight)
    monkeypatch.setattr(
        research_graph,
        "build_triage_phase",
        lambda deps: PipelinePhase("finish", [NodeSpec("finish", finish)]),
    )
    for name in ("build_phase1", "build_phase2", "build_phase3", "build_phase4", "build_phase6"):
        monkeypatch.setattr(
            research_graph,
            name,
            lambda name=name: PipelinePhase(name, [NodeSpec(name, lambda state: {})]),
        )
    for name in ("build_phase5", "build_phase7"):
        monkeypatch.setattr(research_graph, name, lambda: [])
    deps = research_graph.ResearchGraphDeps(preflight=None)
    for number, workspace in enumerate((HOUSE, PRIVATE)):
        for ns in ("",):
            fail[0] = True
            bundle = factory(workspace)
            config = {
                "configurable": {"thread_id": f"job-{number}-{ns or 'root'}", "checkpoint_ns": ns}
            }
            graph = research_graph.build_research_graph(deps=deps, checkpointer=bundle.checkpointer)
            state = ResearchState(run_type="delta", run_date=date(2026, 11, 14))
            with pytest.raises(RuntimeError, match="synthetic crash"):
                graph.invoke(state, config)
            before = len(calls)
            bundle.close()
            reopen()
            # Reconstruct all consumers; read durable state through a fresh saver.
            reopened = factory(workspace)
            graph = research_graph.build_research_graph(
                deps=deps, checkpointer=reopened.checkpointer
            )
            fail[0] = False
            result = resume_graph(graph, checkpointer=reopened.checkpointer, config=config)
            assert result["run_id"] == state.run_id
            assert result["research_state_status"] == "complete"
            assert result["knowledge_cutoff_at"] == cutoff
            assert result["research_state_pin"] == {"n": None, "v": 0.125}
            assert len(calls) == before


def test_sandbox_network_contract():
    profile = Path(__file__).resolve().parents[1] / "data" / "fixtures" / "loopback.sb"
    sandbox = shutil.which("sandbox-exec")
    if sandbox is None:
        if sys.platform == "darwin":
            pytest.fail("sandbox-exec is required to apply the loopback network profile")
        pytest.skip("sandbox-exec is macOS-only; Linux CI cannot apply the loopback profile")
    script = """
import socket, sys
try:
    connection = socket.socket()
    connection.settimeout(0.5)
    connection.connect(("1.1.1.1", 443))
except OSError as exc:
    message = str(exc)
else:
    sys.exit("external connect was permitted")
if "Operation not permitted" not in message:
    sys.exit(message)
for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
    with socket.socket(family) as listener, socket.socket(family) as client:
        listener.bind((address, 0))
        listener.listen()
        client.connect(listener.getsockname())
        accepted, _ = listener.accept()
        accepted.close()
"""
    checked = subprocess.run(
        [sandbox, "-f", str(profile), sys.executable, "-c", script],
        capture_output=True,
        text=True,
    )
    assert checked.returncode == 0, checked.stderr or checked.stdout


def test_namespaces_and_numeric_timestamp_parity(resources):
    from langgraph.checkpoint.base import empty_checkpoint

    _, factory, _ = resources
    for number, workspace in enumerate((HOUSE, PRIVATE)):
        bundle = factory(workspace)
        for version, ns in enumerate(("", "research-a", "research-b"), 1):
            config = {"configurable": {"thread_id": f"namespace-job-{number}", "checkpoint_ns": ns}}
            cp = empty_checkpoint()
            cp["id"] = f"cp-{number}-{ns or 'root'}"
            values = {
                "value": {
                    "n": None,
                    "safe": 9007199254740991,
                    "decimal": "0.1000000000000000001",
                    "bytes": b"\x00\xff",
                    "real": 0.125,
                    "namespace": ns,
                    "timestamp": datetime.fromisoformat("2024-05-06T07:08:09.123456+02:00"),
                }
            }
            cp["channel_values"] = values
            cp["channel_versions"] = {"value": version}
            saved = bundle.checkpointer.put(
                config, cp, {"source": "loop", "step": 1}, {"value": version}
            )
            assert (
                factory(workspace).checkpointer.get_tuple(saved).checkpoint["channel_values"]
                == values
            )
            from digiquant.ops.d1_checkpointer import CheckpointOwnershipError

            with pytest.raises(CheckpointOwnershipError):
                factory(PRIVATE if workspace == HOUSE else HOUSE).checkpointer.get_tuple(config)
