# digisearch

digisearch is the document-search service in the digithings workspace. It ingests files and URLs, splits them into chunks, embeds the chunks, writes them to an index backend and answers queries over that index. It exposes the same retrieval through a typer CLI (`digisearch`), a FastAPI HTTP server (default port 8002) and an MCP server. The default backend is a local SQLite file with exact cosine scan, so nothing external is needed for local work. Chroma, Azure AI Search and Cloudflare Vectorize are selected with `DIGISEARCH_INDEX_BACKEND`.

This file is the operator quickstart. The design, the full API and the backend contracts are in [ARCHITECTURE.md](ARCHITECTURE.md); agent rules are in [AGENTS.md](AGENTS.md).

## Install

From the repository root:

```bash
uv sync --frozen --all-packages --all-extras
```

That resolves on Linux and on Apple Silicon Macs running macOS 14 or later. The workspace requires `cuda-bindings` only on Linux, so its missing macOS wheel no longer blocks the resolve. The `rerank` and `all` extras still pull `torch` through `sentence-transformers`, and the locked `torch` 2.14.0 has no source distribution and only a `macosx_14_0_arm64` wheel for macOS. On an Intel Mac, or on macOS before 14, exclude those two extras:

```bash
uv sync --frozen --all-packages --all-extras --no-extra rerank --no-extra all
```

The `Makefile` test targets pass the same two exclusions on every Darwin host. The rerank unit tests replace `sentence-transformers` with mocks, so they run without the extras.

The CLI is then `.venv/bin/digisearch` (or `uv run digisearch`).

## Quickstart (offline, local SQLite)

This uses a local model and a local file only. It needs the MiniLM ONNX model in the local cache (`~/.cache/chroma/onnx_models/all-MiniLM-L6-v2`); if it is absent, the first embed tries to download it. The fixed chunker avoids the semantic chunker's embedding pass.

```bash
cd "$(mktemp -d)"
printf 'Revenue growth increased by twenty percent. The company sells solar panels.\n' > example.txt

export DIGISEARCH_INDEX_BACKEND=sqlite
export DIGISEARCH_SQLITE_PATH="$PWD/index.sqlite3"
export DIGISEARCH_CHUNKER=fixed
export DIGISEARCH_EMBEDDING_PROVIDER=minilm

digisearch ingest --index quickstart example.txt
digisearch query --index quickstart --text "revenue growth"
```

Output shape:

```text
Ingested example.txt: 1 chunks
Total chunks: 1
[1] score=0.81 Revenue growth increased by twenty percent. The company sells solar panels.
...
```

Each hit prints as `[rank] score=<relevance, 2 decimals> <first 200 characters of the chunk>...` (for SQLite, `score` is `(1 + cosine) / 2` in `[0, 1]`, not raw cosine); the trailing `...` is always printed, even when the chunk is shorter than 200 characters. `ingest` takes a file or a directory; `ingest-batch` takes a directory.

## Configuration

- `DIGISEARCH_INDEX_BACKEND`: `sqlite` | `chroma` | `azure` | `vectorize` | `stub`. Unset means local SQLite, unless `CHROMA_PATH`/`CHROMA_HOST` or Azure/Cloudflare credentials are present (legacy selection). `stub` needs `DIGISEARCH_ALLOW_STUB=1` and is for unit tests only.
- `DIGISEARCH_SQLITE_PATH`: SQLite file. Unset, it is `$DIGI_WORKSPACE/.digisearch/index.sqlite3` when `DIGI_WORKSPACE` is set, else `.digisearch/index.sqlite3` relative to the working directory.
- `DIGISEARCH_CHUNKER`: `semantic` (default) | `token` | `recursive` | `fixed`. `--chunker` overrides it per command.
- `DIGISEARCH_EMBEDDING_PROVIDER` / `DIGISEARCH_EMBEDDING_MODEL`: embedding provider and model; `DIGISEARCH_EMBED=0` skips the embed step on ingest.
- `DIGISEARCH_CONFIG_PATH` (or `--config` on `serve` and `mcp`): config file. `DIGISEARCH_MCP_PORT` and `DIGISEARCH_MCP_HOST`: MCP bind (defaults `8765`, `127.0.0.1`).

The full variable table is in [ARCHITECTURE.md](ARCHITECTURE.md), section 10.

## HTTP server

```bash
digisearch serve --port 8002
curl -s localhost:8002/health    # {"status":"ok","service":"digisearch"}
curl -s localhost:8002/healthz   # {"ok":true}
```

`/health` and `/healthz` need no auth and are exempt from rate limiting. Both are liveness probes: they do not probe the index backend. Every other route requires a bearer token. With digikey auth configured (`DIGIKEY_JWKS_URL` or `DIGIKEY_PUBLIC_KEY_PEM`), `POST /query` without one returns `401 {"code":"unauthorized","message":"Bearer token required"}`; with auth unconfigured (the bare `digisearch serve` command above), it returns `503 {"code":"auth_not_configured","message":"Set DIGIKEY_JWKS_URL or DIGIKEY_PUBLIC_KEY_PEM for JWT verification"}`. `serve` binds `0.0.0.0`. The OpenAPI schema is at `/openapi.json`.

## MCP

`digisearch mcp` builds a client from the environment (or `--config`) and serves MCP on `--port` (default `DIGISEARCH_MCP_PORT`, else 8765). It registers 16 tools: `semantic`, `web_search`, `search_strategies`, `research_turn`, two `grokipedia_*`, four `monitors_*` and six `websets_*`. Tool schemas are in [ARCHITECTURE.md](ARCHITECTURE.md), section 3.

## Tests

From the repository root (same install as above):

```bash
uv run --frozen --no-sync pytest digisearch/tests -m unit -q
uv run --frozen --no-sync pytest tests/ds -m unit -q
```

The unit tests run offline. Live legs are opt-in through `DIGISEARCH_WEB_SEARCH_LIVE=1` and `DIGISEARCH_WEBSETS_LIVE=1`.

## Known limits

Current behaviour of the CLI:

- `--version` and `-V` print `digisearch <package version>` and exit 0, before subcommand parsing. There is no `health` subcommand; it exits 2. Use `curl` against `/health` on a running server.
- `query --top-k` accepts `1` through `100` (`MAX_TOP_K`). `0`, a negative value, and any value above `100` exit 2. The default is 10.
- A query with no hits prints one stderr line, leaves stdout empty, and exits 0. The line is `No results for '<text>' in index '<index>'.` It adds `(index is empty or unknown)` only when the CLI can confirm that every index it searched is empty or absent, as it can for a local SQLite or stub index. A remote backend that returns no hits gets the plain line. The default SQLite backend has no relevance floor: a populated index always returns the top-K nearest chunks, so an off-topic query still prints low-score hits.
- `index inspect` reads the in-memory stub index, not the configured backend, so it does not list SQLite contents. `index build` is a no-op placeholder that prints guidance.
- The package metadata still points at `ARCHITECTURE.md` as its readme.
