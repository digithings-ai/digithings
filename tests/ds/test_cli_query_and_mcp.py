"""Unit tests for digisearch CLI version, top_k validation (CLI + MCP), and empty-query output.

Covers digithings#62 acceptance defects:
1. ``digisearch --version`` / ``-V`` prints ``digisearch <version>`` from package metadata and exits 0.
2. ``top_k`` validated as ``1 <= top_k <= MAX_TOP_K`` on CLI ``query`` (exit 2, BadParameter)
   and MCP ``semantic`` / ``search_strategies`` / ``research_turn`` (bounded error, never raises).
3. CLI ``query`` writes one explicit notice line to stderr (keeping stdout clean for hits),
   exits 0, and distinguishes an empty/unknown index from a populated index with no hit.
"""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import re
from pathlib import Path

import pytest
from digisearch.cli import app as cli_app
from digisearch.core.models import MAX_TOP_K, Chunk, SearchResponse
from digisearch.research_ingest import RESEARCH_INDEX_NAME
from digisearch.search._stub import _SQLITE_BACKENDS, _stub_add_chunks, get_stub_index
from typer.testing import CliRunner

from digisearch import mcp_server

pytestmark = pytest.mark.unit

runner = CliRunner()

_ANSI_SGR_RE = re.compile(r"\x1b\[[0-9;]*m")


def _strip_ansi(text: str) -> str:
    """Remove ANSI SGR colour codes only, leaving all other bytes untouched."""
    return _ANSI_SGR_RE.sub("", text)


def _plain_box(text: str) -> str:
    """Strip colour and collapse whitespace only for Typer's rich usage-error box.

    That box wraps the validation message across lines and splits ``--top-k``
    into separately styled spans, so these assertions match on the message
    content rather than its layout. All other CLI assertions stay byte-for-byte
    strict apart from colour and use :func:`_strip_ansi`.
    """
    return " ".join(_strip_ansi(text).split())


class _FixedEmbedder:
    model_id = "test-fixed"
    dimensions = 3
    version = "1"

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [[1.0, 0.0, 0.0] for _ in texts]


@pytest.fixture
def _stub_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGISEARCH_ALLOW_STUB", "1")
    monkeypatch.delenv("DIGISEARCH_INDEX_BACKEND", raising=False)
    monkeypatch.setattr(mcp_server, "_digisearch_client", None)


@pytest.fixture
def seeded_stub_index(_stub_env: None) -> str:
    idx = "cli_mcp_validation_idx"
    stub = get_stub_index()
    stub[idx] = [
        Chunk(
            id="c-solar-1",
            content="Revenue growth increased by twenty percent. The company sells solar panels.",
            doc_id="doc-solar",
            embedding=None,
            metadata={"source": "unit"},
        )
    ]
    yield idx
    stub.pop(idx, None)


# --- Defect 1: --version / -V ------------------------------------------------


@pytest.mark.parametrize("flag", ["--version", "-V"])
def test_cli_version_flag_prints_package_metadata_and_exits_zero(flag: str) -> None:
    expected = f"digisearch {importlib.metadata.version('digisearch')}"
    result = runner.invoke(cli_app, [flag])
    assert result.exit_code == 0, _strip_ansi(result.output)
    assert _strip_ansi(result.stdout).strip() == expected


@pytest.mark.parametrize("args", [["--version", "query"], ["-V", "unknown-subcommand"]])
def test_cli_version_runs_before_subcommand_parsing(args: list[str]) -> None:
    expected = f"digisearch {importlib.metadata.version('digisearch')}"
    result = runner.invoke(cli_app, args)
    assert result.exit_code == 0, _strip_ansi(result.output)
    assert _strip_ansi(result.stdout).strip() == expected


def test_cli_does_not_invent_health_subcommand() -> None:
    result = runner.invoke(cli_app, ["health"])
    assert result.exit_code == 2


# --- Defect 2: CLI query --top-k validation ----------------------------------


@pytest.mark.parametrize("bad_top_k", ["0", "-1", "-3", str(MAX_TOP_K + 1)])
def test_cli_query_rejects_out_of_range_top_k(seeded_stub_index: str, bad_top_k: str) -> None:
    result = runner.invoke(
        cli_app,
        ["query", "--index", seeded_stub_index, "--text", "solar", "--top-k", bad_top_k],
    )
    assert result.exit_code == 2, _strip_ansi(result.output)
    combined = _plain_box(result.stderr or result.output)
    assert "--top-k" in combined
    assert "1" in combined and str(MAX_TOP_K) in combined


@pytest.mark.parametrize("good_top_k", ["1", str(MAX_TOP_K)])
def test_cli_query_accepts_boundary_top_k(seeded_stub_index: str, good_top_k: str) -> None:
    result = runner.invoke(
        cli_app,
        ["query", "--index", seeded_stub_index, "--text", "solar", "--top-k", good_top_k],
    )
    assert result.exit_code == 0, _strip_ansi(result.output)
    assert "[1] score=" in _strip_ansi(result.stdout)
    assert "solar panels" in _strip_ansi(result.stdout)
    assert _strip_ansi(result.stderr) == ""


# --- Defect 2: MCP top_k validation ------------------------------------------


@pytest.mark.parametrize("bad_top_k", [0, -1, -3, MAX_TOP_K + 1, False, True])
def test_mcp_semantic_rejects_invalid_top_k_with_bounded_error(
    seeded_stub_index: str, bad_top_k: int | bool
) -> None:
    out = mcp_server.semantic(
        text="solar",
        index_name=seeded_stub_index,
        top_k=bad_top_k,  # type: ignore[arg-type]
    )
    assert isinstance(out, str)
    assert out.startswith("[digisearch query error:")
    assert "top_k" in out
    assert "1" in out and str(MAX_TOP_K) in out


def test_mcp_semantic_recovers_after_invalid_top_k(seeded_stub_index: str) -> None:
    err = mcp_server.semantic(text="solar", index_name=seeded_stub_index, top_k=0)
    assert err.startswith("[digisearch query error:")

    ok_min = mcp_server.semantic(text="solar", index_name=seeded_stub_index, top_k=1)
    assert "solar panels" in ok_min

    ok_max = mcp_server.semantic(text="solar", index_name=seeded_stub_index, top_k=MAX_TOP_K)
    assert "solar panels" in ok_max


@pytest.mark.parametrize("bad_top_k", [0, -1, -5, MAX_TOP_K + 1, False, True])
def test_mcp_search_strategies_rejects_invalid_top_k_without_raising(
    _stub_env: None, bad_top_k: int | bool
) -> None:
    out = mcp_server.search_strategies(
        query="solar",
        top_k=bad_top_k,  # type: ignore[arg-type]
    )
    assert isinstance(out, list)
    assert len(out) == 1
    assert isinstance(out[0], dict)
    assert "error" in out[0]
    assert "top_k" in out[0]["error"]
    assert "1" in out[0]["error"] and str(MAX_TOP_K) in out[0]["error"]


def test_mcp_search_strategies_accepts_valid_top_k(_stub_env: None) -> None:
    idx = f"{RESEARCH_INDEX_NAME}_top_k_test"
    stub = get_stub_index()
    stub[idx] = [
        Chunk(
            id="r-1",
            content="Solar panel momentum strategy shows strong revenue growth.",
            doc_id="doc-r1",
            embedding=None,
            metadata={"source": "research"},
        )
    ]
    try:
        out = mcp_server.search_strategies(query="momentum", top_k=1, index_name=idx)
        assert len(out) == 1
        assert "error" not in out[0]
        assert out[0]["chunk_id"] == "r-1"
    finally:
        stub.pop(idx, None)


@pytest.mark.parametrize("bad_top_k", [0, -2, MAX_TOP_K + 1])
def test_mcp_research_turn_rejects_invalid_top_k_without_raising(
    seeded_stub_index: str, bad_top_k: int
) -> None:
    fn = getattr(mcp_server, "research_turn", None)
    assert fn is not None
    raw = fn(user_message="solar", index_name=seeded_stub_index, top_k=bad_top_k)
    payload = json.loads(raw)
    assert "error" in payload
    assert "top_k" in payload["error"]
    assert "1" in payload["error"] and str(MAX_TOP_K) in payload["error"]


# --- Defect 3: CLI query no-results vs empty/unknown index -------------------


def test_cli_query_no_hit_in_populated_index_writes_stderr_only(
    seeded_stub_index: str,
) -> None:
    result = runner.invoke(
        cli_app,
        ["query", "--index", seeded_stub_index, "--text", "zzzzzznothingmatches"],
    )
    assert result.exit_code == 0, _strip_ansi(result.output)
    assert _strip_ansi(result.stdout) == ""
    lines = _strip_ansi(result.stderr).strip().splitlines()
    assert len(lines) == 1
    assert "No results" in lines[0]
    assert "zzzzzznothingmatches" in lines[0]
    assert seeded_stub_index in lines[0]
    assert "empty or unknown" not in lines[0]


@pytest.mark.parametrize("empty_idx", ["unknown_never_created_idx", "explicitly_empty_idx"])
def test_cli_query_empty_or_unknown_index_is_distinguishable_stub(
    _stub_env: None, empty_idx: str
) -> None:
    stub = get_stub_index()
    stub.pop(empty_idx, None)
    if empty_idx == "explicitly_empty_idx":
        stub[empty_idx] = []
    try:
        result = runner.invoke(
            cli_app,
            ["query", "--index", empty_idx, "--text", "revenue growth"],
        )
        assert result.exit_code == 0, _strip_ansi(result.output)
        assert _strip_ansi(result.stdout) == ""
        lines = _strip_ansi(result.stderr).strip().splitlines()
        assert len(lines) == 1
        assert "No results" in lines[0]
        assert "revenue growth" in lines[0]
        assert empty_idx in lines[0]
        assert "empty or unknown" in lines[0]
    finally:
        stub.pop(empty_idx, None)


def test_cli_query_empty_index_distinguishable_on_sqlite(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_file = tmp_path / "cli_empty_check.sqlite3"
    monkeypatch.setenv("DIGISEARCH_ALLOW_STUB", "0")
    monkeypatch.setenv("DIGISEARCH_INDEX_BACKEND", "sqlite")
    monkeypatch.setenv("DIGISEARCH_SQLITE_PATH", str(db_file))
    monkeypatch.setattr(
        "digisearch.search._stub._resolved_embedding_provider",
        lambda: _FixedEmbedder(),
    )
    try:
        empty_res = runner.invoke(
            cli_app,
            ["query", "--index", "empty-sqlite", "--text", "revenue growth"],
        )
        assert empty_res.exit_code == 0, _strip_ansi(empty_res.output)
        assert _strip_ansi(empty_res.stdout) == ""
        empty_lines = _strip_ansi(empty_res.stderr).strip().splitlines()
        assert len(empty_lines) == 1
        assert "empty-sqlite" in empty_lines[0]
        assert "empty or unknown" in empty_lines[0]

        # Populate a second index in the same SQLite DB and verify normal hit output stays on stdout.
        from digisearch.search._stub import route_add_chunks

        route_add_chunks(
            "pop-sqlite",
            [
                Chunk(
                    id="sq-1",
                    content="Solar revenue growth hit twenty percent.",
                    doc_id="doc-sq",
                    embedding=[1.0, 0.0, 0.0],
                    metadata={},
                )
            ],
        )
        hit_res = runner.invoke(
            cli_app,
            ["query", "--index", "pop-sqlite", "--text", "revenue growth"],
        )
        assert hit_res.exit_code == 0, _strip_ansi(hit_res.output)
        assert "[1] score=" in _strip_ansi(hit_res.stdout)
        assert "Solar revenue growth" in _strip_ansi(hit_res.stdout)
        assert _strip_ansi(hit_res.stderr) == ""
    finally:
        for key in list(_SQLITE_BACKENDS):
            if key[0] == str(db_file):
                backend = _SQLITE_BACKENDS.pop(key)
                close_fn = getattr(backend, "close", None)
                if callable(close_fn):
                    close_fn()


def test_cli_query_populated_index_with_hits_keeps_stderr_empty(
    _stub_env: None,
) -> None:
    idx = "cli_hits_clean_stderr_idx"
    stub = get_stub_index()
    stub.pop(idx, None)
    _stub_add_chunks(
        idx,
        [
            Chunk(
                id="c-hit",
                content="Solar panels drove revenue growth.",
                doc_id="d-hit",
                embedding=None,
                metadata={},
            )
        ],
    )
    try:
        result = runner.invoke(cli_app, ["query", "--index", idx, "--text", "revenue"])
        assert result.exit_code == 0, _strip_ansi(result.output)
        assert "[1] score=" in _strip_ansi(result.stdout)
        assert "Solar panels" in _strip_ansi(result.stdout)
        assert _strip_ansi(result.stderr) == ""
    finally:
        stub.pop(idx, None)


# --- Review fixes: real MCP wire dispatch (raw validation + schema bounds) ---

_WIRE_INVALID_TOP_K = [True, False, "2", 2.0, 2.5, None, 0, -1, MAX_TOP_K + 1]


def _extract_mcp_result(raw_return: object) -> object:
    if isinstance(raw_return, tuple) and len(raw_return) == 2 and isinstance(raw_return[1], dict):
        return raw_return[1].get("result")
    return raw_return


@pytest.mark.parametrize("bad_top_k", _WIRE_INVALID_TOP_K, ids=lambda v: f"{type(v).__name__}-{v}")
def test_mcp_wire_semantic_rejects_raw_invalid_top_k_without_calling_backend(
    _stub_env: None, monkeypatch: pytest.MonkeyPatch, bad_top_k: object
) -> None:
    called = False

    def _boom(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("query_index must not be called on invalid top_k")

    monkeypatch.setattr(mcp_server, "query_index", _boom)
    raw = asyncio.run(mcp_server.mcp.call_tool("semantic", {"text": "solar", "top_k": bad_top_k}))
    out = _extract_mcp_result(raw)
    assert isinstance(out, str)
    assert out.startswith("[digisearch query error:")
    assert "top_k" in out and "1" in out and str(MAX_TOP_K) in out
    assert not called


@pytest.mark.parametrize("bad_top_k", _WIRE_INVALID_TOP_K, ids=lambda v: f"{type(v).__name__}-{v}")
def test_mcp_wire_search_strategies_rejects_raw_invalid_top_k_without_calling_backend(
    _stub_env: None, monkeypatch: pytest.MonkeyPatch, bad_top_k: object
) -> None:
    called = False

    def _boom(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("_search_strategies_impl must not be called on invalid top_k")

    monkeypatch.setattr(mcp_server, "_search_strategies_impl", _boom)
    raw = asyncio.run(
        mcp_server.mcp.call_tool("search_strategies", {"query": "solar", "top_k": bad_top_k})
    )
    out = _extract_mcp_result(raw)
    assert isinstance(out, list) and len(out) == 1
    assert isinstance(out[0], dict) and "error" in out[0]
    assert (
        "top_k" in out[0]["error"] and "1" in out[0]["error"] and str(MAX_TOP_K) in out[0]["error"]
    )
    assert not called


@pytest.mark.parametrize("bad_top_k", _WIRE_INVALID_TOP_K, ids=lambda v: f"{type(v).__name__}-{v}")
def test_mcp_wire_research_turn_rejects_raw_invalid_top_k_without_calling_backend(
    _stub_env: None, monkeypatch: pytest.MonkeyPatch, bad_top_k: object
) -> None:
    called = False

    def _boom(*args: object, **kwargs: object) -> object:
        nonlocal called
        called = True
        raise AssertionError("_run_research_turn must not be called on invalid top_k")

    monkeypatch.setattr(mcp_server, "_run_research_turn", _boom)
    raw = asyncio.run(
        mcp_server.mcp.call_tool("research_turn", {"user_message": "solar", "top_k": bad_top_k})
    )
    out = _extract_mcp_result(raw)
    assert isinstance(out, str)
    payload = json.loads(out)
    assert "error" in payload
    assert (
        "top_k" in payload["error"]
        and "1" in payload["error"]
        and str(MAX_TOP_K) in payload["error"]
    )
    assert not called


def test_mcp_wire_valid_paths_and_advertised_top_k_schemas(
    seeded_stub_index: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
    for name in ("semantic", "search_strategies", "research_turn"):
        assert name in tools
        prop = tools[name].inputSchema["properties"]["top_k"]
        assert prop.get("type") == "integer"
        assert prop.get("minimum") == 1
        assert prop.get("maximum") == MAX_TOP_K
        assert prop.get("default") == 10

    sem_raw = asyncio.run(
        mcp_server.mcp.call_tool(
            "semantic", {"text": "solar", "index_name": seeded_stub_index, "top_k": 1}
        )
    )
    assert "solar panels" in str(_extract_mcp_result(sem_raw))

    strat_raw = asyncio.run(
        mcp_server.mcp.call_tool(
            "search_strategies", {"query": "solar", "index_name": seeded_stub_index, "top_k": 1}
        )
    )
    strat_out = _extract_mcp_result(strat_raw)
    assert isinstance(strat_out, list) and len(strat_out) == 1
    assert "error" not in strat_out[0]

    monkeypatch.setattr(
        mcp_server, "_run_research_turn", lambda payload: {"ok": True, "top_k": payload["top_k"]}
    )
    rt_raw = asyncio.run(
        mcp_server.mcp.call_tool(
            "research_turn", {"user_message": "solar", "index_name": seeded_stub_index, "top_k": 3}
        )
    )
    assert json.loads(str(_extract_mcp_result(rt_raw))) == {"ok": True, "top_k": 3}


# --- Review fixes: fan-out occupancy & read-only SQLite inspection -----------


def test_cli_query_empty_sqlite_fanout_prints_empty_notice(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    db_file = tmp_path / "fanout_empty.sqlite3"
    monkeypatch.setenv("DIGISEARCH_ALLOW_STUB", "0")
    monkeypatch.setenv("DIGISEARCH_INDEX_BACKEND", "sqlite")
    monkeypatch.setenv("DIGISEARCH_SQLITE_PATH", str(db_file))
    monkeypatch.setattr(
        "digisearch.search._stub._resolved_embedding_provider",
        lambda: _FixedEmbedder(),
    )
    try:
        res = runner.invoke(
            cli_app,
            ["query", "--index", "empty-a,empty-b", "--text", "revenue growth"],
        )
        assert res.exit_code == 0, _strip_ansi(res.output)
        assert _strip_ansi(res.stdout) == ""
        lines = _strip_ansi(res.stderr).strip().splitlines()
        assert len(lines) == 1
        assert "empty-a,empty-b" in lines[0]
        assert "empty or unknown" in lines[0]
    finally:
        for key in list(_SQLITE_BACKENDS):
            if key[0] == str(db_file):
                backend = _SQLITE_BACKENDS.pop(key)
                close_fn = getattr(backend, "close", None)
                if callable(close_fn):
                    close_fn()


def test_cli_query_populated_no_hit_fanout_prints_generic_notice(
    seeded_stub_index: str,
) -> None:
    empty_idx = "fanout_empty_sibling"
    stub = get_stub_index()
    stub.pop(empty_idx, None)
    try:
        res = runner.invoke(
            cli_app,
            ["query", "--index", f"{seeded_stub_index},{empty_idx}", "--text", "zzzznomatch"],
        )
        assert res.exit_code == 0, _strip_ansi(res.output)
        assert _strip_ansi(res.stdout) == ""
        lines = _strip_ansi(res.stderr).strip().splitlines()
        assert len(lines) == 1
        assert "No results" in lines[0]
        assert "empty or unknown" not in lines[0]
    finally:
        stub.pop(empty_idx, None)


def test_cli_query_remote_and_mixed_fanout_never_claim_empty(
    _stub_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import digisearch.search._stub as stub_mod

    # 1. All-remote fan-out even when DIGISEARCH_ALLOW_STUB=1
    monkeypatch.setattr(
        stub_mod,
        "_backends",
        [lambda q, name: SearchResponse(results=[], backend="azure")],
    )
    remote_res = runner.invoke(
        cli_app, ["query", "--index", "remote-a,remote-b", "--text", "revenue"]
    )
    assert remote_res.exit_code == 0, _strip_ansi(remote_res.output)
    assert _strip_ansi(remote_res.stdout) == ""
    remote_lines = _strip_ansi(remote_res.stderr).strip().splitlines()
    assert len(remote_lines) == 1
    assert "No results" in remote_lines[0]
    assert "empty or unknown" not in remote_lines[0]

    # 2. Mixed fan-out: one empty local stub leg + one remote leg -> generic notice
    monkeypatch.setattr(
        stub_mod,
        "_backends",
        [
            lambda q, name: (
                SearchResponse(results=[], backend="azure") if name == "remote-b" else None
            )
        ],
    )
    mixed_res = runner.invoke(
        cli_app, ["query", "--index", "empty-local,remote-b", "--text", "revenue"]
    )
    assert mixed_res.exit_code == 0, _strip_ansi(mixed_res.output)
    assert _strip_ansi(mixed_res.stdout) == ""
    mixed_lines = _strip_ansi(mixed_res.stderr).strip().splitlines()
    assert len(mixed_lines) == 1
    assert "No results" in mixed_lines[0]
    assert "empty or unknown" not in mixed_lines[0]


def test_response_indexes_are_empty_does_not_create_sqlite_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from digisearch.search import response_indexes_are_empty

    missing_db = tmp_path / "uncreated_dir" / "index.sqlite3"
    monkeypatch.setenv("DIGISEARCH_SQLITE_PATH", str(missing_db))
    resp = SearchResponse(
        results=[],
        backend="sqlite",
        index_names=["empty-a"],
        index_backends={"empty-a": "sqlite"},
    )
    assert response_indexes_are_empty(resp) is True
    assert not missing_db.exists()
    assert not missing_db.parent.exists()


def test_response_indexes_are_empty_handles_unreadable_sqlite_gracefully(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from digisearch.search import response_indexes_are_empty

    corrupt_db = tmp_path / "corrupt.sqlite3"
    corrupt_db.write_bytes(b"not a valid sqlite database")
    monkeypatch.setenv("DIGISEARCH_SQLITE_PATH", str(corrupt_db))
    resp = SearchResponse(
        results=[],
        backend="sqlite",
        index_names=["empty-a"],
        index_backends={"empty-a": "sqlite"},
    )
    assert response_indexes_are_empty(resp) is None


def test_neutral_max_top_k_exported_from_core_models() -> None:
    from digisearch.core import models as core_models
    from digisearch.indexes.backends import sqlite_exact

    assert core_models.MAX_TOP_K == sqlite_exact.MAX_TOP_K == MAX_TOP_K == 100
