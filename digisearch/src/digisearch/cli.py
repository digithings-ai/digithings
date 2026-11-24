"""digisearch CLI. Typer-based. Entry point: digisearch."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as _package_version
from pathlib import Path
from typing import TYPE_CHECKING

import typer

from digisearch.indexes.backends.sqlite_exact import MAX_TOP_K

if TYPE_CHECKING:
    from digisearch.core.models import SearchResponse

app = typer.Typer(help="digisearch – RAG, document search for Digi ecosystem")


def _digisearch_version() -> str:
    try:
        return _package_version("digisearch")
    except PackageNotFoundError:
        from digisearch import __version__

        return __version__


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"digisearch {_digisearch_version()}")
        raise typer.Exit()


@app.callback()
def _main_options(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show package version and exit.",
    ),
) -> None:
    return


def _ingest_paths(paths: list[Path], index: str, chunker_name: str | None) -> int:
    """Ingest *paths*, echoing one line per file. Returns total chunks created.

    Exits non-zero when a candidate file was offered but **nothing** was
    ingested. ``ingest_paths(skip_errors=True)`` logs and skips every parse or
    embed failure, so a total failure — e.g. an embedding provider that cannot
    be reached — returns ``(0, [])`` and would otherwise exit 0. A caller such
    as the stack's Chroma seed then marks an *empty* index as seeded and serves
    confident "no results" forever (#5045).
    """
    from digisearch.pipeline.ingest import IngestError, ingest_paths

    try:
        total, results = ingest_paths(
            paths,
            index_name=index,
            chunker_name=chunker_name,
            skip_errors=True,
        )
    except IngestError as exc:
        typer.echo(f"Ingest failed: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc
    for result in results:
        name = Path(result.source).name if result.source else result.doc_id
        typer.echo(f"Ingested {name}: {result.chunks_created} chunks")
    if paths and not results:
        typer.echo(
            f"Nothing ingested into {index!r} from {len(paths)} candidate file(s): "
            "every parse or embed failed.",
            err=True,
        )
        raise typer.Exit(code=1)
    return total


def _resolve_source(source: Path) -> list[Path]:
    """Expand *source* to the file list to ingest, exiting non-zero if unusable.

    A missing or empty source is an error, not a zero-chunk success: the seed
    scripts pass a seed directory per index, so a typo there would otherwise
    leave that index permanently empty while reporting success.
    """
    if not source.exists():
        typer.echo(f"Ingest source does not exist: {source}", err=True)
        raise typer.Exit(code=1)
    sources = sorted(source.rglob("*")) if source.is_dir() else [source]
    paths = [p for p in sources if p.is_file()]
    if not paths:
        typer.echo(f"Ingest source has no files: {source}", err=True)
        raise typer.Exit(code=1)
    return paths


@app.command()
def ingest(
    index: str = typer.Option("default", "--index", "-i", help="Index name"),
    source: Path = typer.Argument(..., help="File or directory to ingest"),
    chunker: str | None = typer.Option(
        None,
        "--chunker",
        "-c",
        help="semantic | token | recursive | fixed (default: DIGISEARCH_CHUNKER or semantic)",
    ),
) -> None:
    """Ingest documents into an index (stub in-process). Loads ``{stem}.yaml`` / ``.yml`` sidecars."""
    paths = _resolve_source(source)
    total = _ingest_paths(paths, index, chunker)
    typer.echo(f"Total chunks: {total}")


@app.command("ingest-url")
def ingest_url_cmd(
    url: str = typer.Argument(..., help="URL to fetch and ingest"),
    index: str = typer.Option("default", "--index", "-i", help="Index name"),
) -> None:
    """Fetch one URL and ingest it into an index (thin adapter over ingest_url)."""
    from digisearch.pipeline.ingest import IngestError
    from digisearch.pipeline.url_ingest import ingest_url

    try:
        result = ingest_url(url, index_name=index)
    except IngestError as exc:
        typer.echo(f"URL ingest failed: {exc.message}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Ingested {result.doc_id}: {result.chunks_created} chunks")


@app.command("ingest-batch")
def ingest_batch(
    index: str = typer.Option("default", "--index", "-i", help="Index name"),
    directory: Path = typer.Argument(
        ..., help="Directory of PDFs/Markdown and optional YAML sidecars"
    ),
    chunker: str | None = typer.Option(
        None,
        "--chunker",
        "-c",
        help="semantic | token | recursive | fixed (default: DIGISEARCH_CHUNKER or semantic)",
    ),
) -> None:
    """Batch-ingest every supported file under a directory (PDF + YAML sidecar pattern)."""
    paths = _resolve_source(directory)
    total = _ingest_paths(paths, index, chunker)
    typer.echo(f"Total chunks: {total}")


@app.command("discover-crossref")
def discover_crossref(
    doi: str = typer.Argument(..., help="DOI or https://doi.org/... URL"),
) -> None:
    """Fetch Crossref metadata and print a YAML snippet for a sidecar ``metadata:`` block."""
    import yaml

    from digisearch.discovery.crossref import fetch_crossref_work, work_to_evidence_metadata

    msg = fetch_crossref_work(doi)
    meta = work_to_evidence_metadata(msg)
    typer.echo(yaml.safe_dump({"metadata": meta}, default_flow_style=False, allow_unicode=True))


def _index_is_empty(index_name: str, response: SearchResponse) -> bool | None:
    """Return True if the index has 0 chunks (empty/unknown), False if populated, None if unknown."""
    from digisearch.backend_require import _env_truthy
    from digisearch.core.standard_hits import BACKEND_SQLITE, BACKEND_STUB
    from digisearch.search._stub import _sqlite_backend_for, get_stub_index
    from digisearch.tenant_index_scope import parse_index_list

    backend = response.backend
    try:
        names = response.index_names or parse_index_list(index_name or "default")
    except ValueError:
        return None
    if backend == BACKEND_STUB:
        stub = get_stub_index()
        return all(not stub.get(name) for name in names)
    if backend == BACKEND_SQLITE:
        try:
            return all(_sqlite_backend_for(name).count() == 0 for name in names)  # type: ignore[attr-defined]
        except Exception:
            return None
    if backend == "multi" and _env_truthy("DIGISEARCH_ALLOW_STUB"):
        stub = get_stub_index()
        return all(not stub.get(name) for name in names)
    return None


@app.command()
def query(
    index: str = typer.Option("default", "--index", "-i"),
    text: str = typer.Option(..., "--text", "-t"),
    mode: str = typer.Option("hybrid", "--mode", "-m"),
    top_k: int = typer.Option(10, "--top-k", "-k", min=1, max=MAX_TOP_K),
) -> None:
    """Run a search query."""
    from digisearch.core.models import Query
    from digisearch.embedding.factory import normalize_query_mode
    from digisearch.search._stub import query_index

    try:
        mode = normalize_query_mode(mode)
    except ValueError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    q = Query(text=text, top_k=top_k, mode=mode)
    response = query_index(q, index_name=index)
    if not response.results:
        if _index_is_empty(index, response):
            typer.echo(
                f"No results for {text!r} in index {index!r} (index is empty or unknown).",
                err=True,
            )
        else:
            typer.echo(f"No results for {text!r} in index {index!r}.", err=True)
        return
    for i, r in enumerate(response.results, 1):
        typer.echo(f"[{i}] score={r.score:.2f} {r.chunk.content[:200]}...")


@app.command()
def serve(
    config: Path | None = typer.Option(None, "--config", "-c"),
    port: int = typer.Option(8002, "--port", "-p"),
) -> None:
    """Start HTTP API server."""
    import os

    import uvicorn

    # The server reads its config through DIGISEARCH_CONFIG_PATH at import time,
    # so the flag has to be exported before uvicorn imports the app module.
    if config is not None:
        os.environ["DIGISEARCH_CONFIG_PATH"] = str(config)
    uvicorn.run("digisearch.server:app", host="0.0.0.0", port=port)


@app.command()
def mcp(
    config: Path | None = typer.Option(None, "--config", "-c"),
    port: int | None = typer.Option(None, "--port", "-p"),
) -> None:
    """Start MCP server (real backend only; fails loud without one)."""
    import os

    from digisearch.client import DigiSearch
    from digisearch.core.config import DigiSearchConfig
    from digisearch.mcp_server import create_mcp_with_indexes, run_mcp

    resolved = port if port is not None else int(os.environ.get("DIGISEARCH_MCP_PORT", "8765"))
    cfg = DigiSearchConfig.from_config(config) if config else DigiSearchConfig.from_env()
    client: DigiSearch = DigiSearch(cfg)
    create_mcp_with_indexes(client)
    run_mcp(port=resolved)


index_app = typer.Typer(help="Index operations")


@index_app.command("build")
def index_build() -> None:
    """No-op placeholder: documents are written by ``ingest``."""
    typer.echo("Index build: use ingest to add documents to indexes")


@index_app.command("inspect")
def index_inspect(
    index: str = typer.Option("default", "--index", "-i"),
) -> None:
    """Inspect an index."""
    from digisearch.search._stub import get_stub_index

    idx = get_stub_index()
    typer.echo(f"Indexes: {list(idx.keys())}")
    if index in idx:
        typer.echo(f"  {index}: {len(idx[index])} chunks")


app.add_typer(index_app, name="index")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
