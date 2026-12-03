# Self-hosting digithings

This is the reference document for running the digithings AI infrastructure **on your own machine**. It merges and replaces [LOCAL_STACK.md](LOCAL_STACK.md) (the previous "local full stack" note, kept as a stub that points here).

**Measured against `develop` at `28f65195a` (2026-10-10).** Every command in this document was checked against that tree: paths, Makefile targets, environment variable names, Compose profiles and file links. Where a command is a *target of the self-host plan* and does **not** exist yet, it says so in the same sentence. Nothing in this document changes production.

Related reading: [ARCHITECTURE.md](../ARCHITECTURE.md) (hub versus verticals) · [DEPLOYMENT.md](DEPLOYMENT.md) (production) · [SECURITY.md](../SECURITY.md) · [LICENSING.md](LICENSING.md) (third-party obligations).

---

## 1. What self-hosting means here

The digithings AI infrastructure has **two first-class deployment variants**:

| Variant | Where it runs | Who runs it | Status |
|---------|---------------|-------------|--------|
| **Hosted** | Cloudflare Workers, Durable Objects, R2, Queues | digithings operations | **production only** |
| **Self-host** | your machine: Docker Compose, local processes, `wrangler dev` | you, and the digithings team on their own machines | reference variant, **in progress** |

The self-host variant is **not a dev hack or a substitute**. It is the variant that proves the software works without Cloudflare, and it is the **pre-production gate**: user interfaces, MCP servers and APIs are verified fully connected locally before anything is deployed to Cloudflare.

Four properties define the target state:

- **Documented** — this document, plus the config contract.
- **Reproducible** — the same steps, the same environment variable names, on macOS and on Linux.
- **Open source** — the repo is MIT licensed (see [Licence notes](#19-licence-notes)).
- **Modular** — each module opts in through a Compose profile; you run only what you need.

**Cloudflare is production only.** There is no hosted development stack, because it would duplicate infrastructure cost. Development, review and verification happen self-hosted.

### The one config contract

Both variants read the **same environment variable names**, the same service URL and port schema, and the same secrets manifest. A variant supplies *values*; it never invents a *name*. Without this, the two variants drift apart and local verification stops predicting production behaviour. CI parity checks exist to fail when they do drift — see [Parity with the hosted variant](#18-parity-with-the-hosted-variant).

---

## 2. What works today, and what the plan adds

The self-host work is split into ten slices. **At `28f65195a` only the documentation slice has landed.** This table is the honest state, not the target state.

| Slice | Deliverable | State at `28f65195a` |
|-------|-------------|---------------------|
| S1 | Inventory and config contract (`config/contract/`) | **not landed** — the directory does not exist |
| S2 | Supabase running locally | **not landed** — the digiquant schema ships privately; see [Database (Supabase)](#database-supabase) |
| S3 | `wrangler dev` plus a container-to-Compose-service shim | **not landed** |
| S4 | Compose backend services brought up as a set | **not landed** |
| S5 | Secrets rendering (`.dev.vars` / `.env.local`) | **not landed** |
| S6 | Synthetic data seeding | **not landed** |
| S7 | One command (`make local-stack`, `dt up`) plus health | **not landed** — no `local-stack` target and no `dt` command exist |
| S8 | User interfaces and MCP pointed at the local stack | **not landed** |
| S9 | CI parity checks | **not landed** |
| S10 | This document | **this change** |

**Until S7 lands, bring the stack up with the commands in this document** (`make up` or `make stack-local`). They are the supported paths today.

Two known conditions, both CONFIRMED at `28f65195a`:

- The `docker-compose.yml` header comment mentions `docker compose --profile hardened up`. **No `hardened` profile exists in the file.** The profiles that do exist are listed below.
- `.gitignore` already ignores `.env.local` (rule `.env*` at `.gitignore:116`), but **`.dev.vars` is not ignored**. Wrangler reads `.dev.vars` for local secrets, so until S5 adds the rule, a stray `git add .dev.vars` would stage real secrets. Owned by S5.

---

## 3. Modular profiles

Every optional service in [`docker-compose.yml`](../docker-compose.yml) sits behind a Compose profile. The unprofiled services are the core set and start with a plain `make up`.

| Profile | Services it adds | Opt in with |
|---------|------------------|-------------|
| *(none — core)* | `digikey-blocklist-redis`, `digikey`, `ollama`, `digitrace`, `digigraph`, `digiquant`, `digisearch`, `searxng`, `valkey`, `litellm` | `make up` |
| `digichat` | `digichat-db` (Postgres 16), `digichat` | `docker compose --profile digichat up -d` |
| `digivault` | `digivault` | `docker compose --profile digivault up -d` |
| `digisearch-mcp` | `digisearch-mcp` (port 8765) | `docker compose --profile digisearch-mcp up` |
| `digivault-mcp` | `digivault-mcp` | `docker compose --profile digivault-mcp up` |
| `omniroute` | `omniroute-auth-guard`, `omniroute` (port 20128) | `docker compose --profile omniroute up` |
| `litellm-cache` | `redis` | `docker compose --profile litellm-cache up -d` |
| `heartbeat` | `heartbeat` | `make up-heartbeat` |
| `observability` | `prometheus`, `grafana` | `make up-observability` |
| `otel` | `otel-collector` | `docker compose --profile otel up -d` |

The plan adds a **higher level** of modularity on top: named profiles (`core`, `quant`, `chat`, `trace`, `all`) selected by a single `dt up --profile <name>` command, plus a reverse proxy that gives the local stack the same path routing as production through hostnames like `*.digithings.localhost`. That is a target of S3 and S7, not something you can run today.

---

## 4. Prerequisites

### Common to both platforms

- **Docker** with Compose v2 (`docker compose version`).
- **Node.js** and **npm** (the Node workspaces at the repository root).
- **uv** (the Python package and environment manager).
- **Git**.

Optional, per feature: the **Supabase CLI** (local database), **wrangler** (`npm exec wrangler`, or install it globally) to run Workers locally, **Ollama** or **LiteLLM** for a local model route, and the **Caddy** or **Traefik** reverse proxy when you want production-style hostnames.

### Database (Supabase)

- The core services (digigraph, digisearch, digikey, digichat and LiteLLM) run without Supabase. digichat uses the `digichat-db` Postgres container in Compose, and digikey defaults to SQLite.
- digiquant's research store and portfolio writers read and write Supabase through `CORE_SUPABASE_URL` and `CORE_SUPABASE_SERVICE_KEY`. With those unset, the reads return nothing, and a real research run refuses to start. `--dry-run` still works.
- The digiquant schema and its migrations are not in this repository. To use those paths, point the two variables at a Supabase project you provision and own. `make supabase-migrations-check` reports that there is nothing to check.

Check what is missing before you start:

```bash
docker compose version
node --version
uv --version
git --version
```

The plan adds a preflight that runs exactly this check and also asserts free disk space (20 GB or more) before it does anything. Until then, run it yourself.

### macOS

- Docker Desktop, or Colima (`brew install colima docker`).
- The **Keychain** is the local secret store — see [Secrets](#15-secrets).
- Model server: `ollama serve`, or the macOS Ollama app on the same port 11434.

### Linux

- Docker Engine with the Compose plugin, or Docker Desktop.
- No Keychain. Use `pass`, a 1Password CLI, or a plain `.env` file you fill in by hand — see [Secrets](#15-secrets).
- Model server: `ollama serve` as a systemd unit, or LiteLLM in Compose.
- For port 80/443 hostnames with the reverse proxy, point the proxy at high ports and map them, so you do not need root to bind.

---

## 5. Architecture

```mermaid
flowchart TB
  subgraph host [Host]
    Browser[Browser]
    Next[digichat_Next_BFF]
  end
  subgraph stack [Docker_or_local_process]
    DK[digikey_8005]
    LM[LiteLLM_4000]
    DG[digigraph_8000]
    DQ[digiquant_8001]
    DS[digisearch_8002]
    SM[digitrace_8003]
    Oll[Ollama_optional]
    Omni[OmniRoute_optional]
  end
  Browser --> Next
  Next -->|"JWT_or_legacy_key"| DG
  Next --> DK
  DG --> LM
  DG --> DQ
  DG --> DS
  DG --> SM
  LM --> Oll
  LM --> Omni
  DG --> DK
  DQ --> DK
  DS --> DK
```

**Auth cohesion.** Protected services expect `DIGIKEY_JWKS_URL` (or `DIGIKEY_PUBLIC_KEY_PEM`) and `Authorization: Bearer <JWT>` with the right scopes ([digikey/ARCHITECTURE.md](../digikey/ARCHITECTURE.md)). digichat uses **`DIGIKEY_URL` + `DIGIKEY_BFF_TOKEN`** (session exchange), or a **`dgk_live_`** key for development — never silent anonymous access to the hub.

**LLM and proxy funnel.** When **`DIGIKEY_LITELLM_PROXY_KEY`** matches LiteLLM's admission secret, digikey's token response can include **`litellm_proxy_api_key`**, and digichat forwards **`X-LiteLLM-Proxy-Key`** to digigraph. See [Security notes](#16-security-notes) and [SECURITY.md](../SECURITY.md).

**Where the Workers fit.** In production, the edge is Cloudflare: `digithings-stack` (the hub Worker, with Durable Objects and R2), `digithings-digichat`, `dashboard-api`, `digithings-cron`, and `digiquant-runner`, plus `digithings-web` (R4 `digithings-ai/digithings-web`), which is not live. Self-hosted, those run under `wrangler dev`, and the container classes they call are proxied to the Compose services above. **That mapping is a target of S3** — today you run the backend services directly, as described in the next section, and the Workers locally only where you need them.

---

## 6. Paths compared

| Path | Command | digikey | Best for |
|------|---------|---------|----------|
| **A — Compose core** | `make up` | container `:8005` | The default. Closest to production-style service wiring; digisearch uses the Chroma volume `digisearch_chroma`. |
| **A′ — Profile A bundle** | `make digichat-profile-a-bundle-up` | inside one stack image `:8005` | The website digichat and Cloudflare parity: one supervisord container instead of many services. See `apps/digithings-stack-cloudflare/README.md`. |
| **B — Host processes** | `make stack-local` | process `:8005` ([scripts/run_stack_local.sh](../scripts/run_stack_local.sh)) | The fastest backend edit-and-run cycle, no Docker. Same ports as Compose (4000, 8000–8005). |
| **C — digichat in Docker** | `docker compose --profile digichat up -d` | `DIGIKEY_URL=http://digikey:8005` | Postgres plus the UI container, when you do not want Node on the host. |

**digichat on the host** (hot reload): `make digichat-dev`, with `.env.local` pointing at `127.0.0.1` URLs. See the [digichat configuration](#12-digichat-configuration) table.

Path A is the recommended path for anything you want to keep. Path B is the fastest loop while you are changing Python services. They use the same ports and the same environment variable names, which is what makes them interchangeable.

---

## 7. Path A — Docker Compose

### 7.1 Root `.env`

- **The root `.env` is yours.** `dt up` writes it (mode 600, git-ignored) so docker compose can read it, and it keeps the values you put in it: a value you set survives the next bring-up, also when the rendered secrets carry the same name. The rendered `.dev.vars` fill in the keys you have not set, so a rotated secret still reaches compose. The local values below always win over both. Which values are yours is remembered in a managed block at the bottom of the same file (digests only, never values). The block is written with the values in one atomic write, so it can never describe a file that is no longer there; delete it and the render decides for the names it claims - the values it does not claim stay yours.
- **digikey:** `DIGIKEY_ADMIN_TOKEN`, `DIGIKEY_BFF_TOKEN` (random), and `DIGIKEY_ALLOW_EPHEMERAL_KEY=1` so the local JWKS rotates on restart.
- **Local-only digikey database:** `dt up` writes a per-checkout root `.env` (mode 600, git-ignored) that pins `DIGIKEY_DATABASE_URL` to the container-local SQLite path `sqlite:////data/digikey.db` and sets `DIGIKEY_ALLOW_EPHEMERAL_KEY=1`. These local values **always win** over the rendered ones, so a local stack never picks up the shared Postgres DSN from the config contract. The SQLite file itself lives in the Compose project's named `digikey_data` volume: it survives restarts, is shared with any other stack in the same Compose project, and `docker compose down -v` resets it.
- **Local-only digisearch monitor store:** the same per-checkout `.env` pins `DIGISEARCH_MONITORS_DB` to the container-local SQLite path `/data/monitors/.digisearch/monitors.sqlite3` — the store the digisearch service resolves through `DIGI_WORKSPACE=/data/monitors`, kept on the `digisearch_monitors` volume. The `digisearch-mcp` service resolves the same store on the same volume, so a watch created through MCP is the same watch. The config contract renders a Postgres DSN on port 54329 for this key, which the SQLite monitor store cannot open and which is not a service the local stack owns, so the local override wins.
- **LiteLLM:** [`config/litellm.yaml`](../config/litellm.yaml) points at local Ollama on `http://ollama:11434` and, if you want it, at Ollama Cloud through `OLLAMA_API_KEY`. Set `LITELLM_MASTER_KEY` and `LITELLM_PROXY_API_KEY` for the digigraph to proxy Bearer. If neither a proxy key nor `OPENAI_API_KEY` is set, a declared trusted local LiteLLM base (the `:4000` defaults) sends the development sentinel `sk-no-key-required`, so a no-auth loopback stack still runs; a direct or vendor base fails fast instead (#3788 / #3939).
- **Optional funnel:** set `DIGIKEY_LITELLM_PROXY_KEY` to the same value as `LITELLM_MASTER_KEY` (Compose defaults this when unset).
- **Local Ollama models only:** set `DIGI_MODEL_MODES_FILE=model_modes.local.yaml` and mount `DIGI_CONFIG_PATH` at `/app/config` for digigraph (see [`config/model_modes.local.yaml`](../config/model_modes.local.yaml)).

### 7.2 Start

```bash
make up
```

Wait for healthy **digikey**, **litellm**, **digiquant**, **digisearch**, **digitrace** and **digigraph**.

### 7.3 Bootstrap digikey

Issue a **`dgk_live_`** development key with `POST /v1/admin/keys` and `DIGIKEY_ADMIN_TOKEN`, or use the CLI:

```bash
python -m digikey.cli issue-key ...
```

See [digikey/README.md](../digikey/README.md).

---

## 8. Path B — `make stack-local` (host processes, no Docker)

Use this for the fastest edit-and-run cycle: no containers, standard loopback ports. [scripts/run_stack_local.sh](../scripts/run_stack_local.sh) starts **digikey** (SQLite by default, at **`./.local_digikey.sqlite`**), optional **LiteLLM**, **digiquant**, **digisearch**, **digitrace** and **digigraph**, with `DIGIKEY_JWKS_URL=http://127.0.0.1:8005/.well-known/jwks.json` for the services that verify tokens.

Pair it with **digichat on the host**: `make digichat-dev`, and `digichat/.env.local` using the same **`DIGIKEY_BFF_TOKEN`** as the repository-root `.env`.

```bash
make stack-local
# ... work ...
make stack-local-stop
```

`make stack-local-stop` ([scripts/stop_stack_local.sh](../scripts/stop_stack_local.sh)) kills the processes recorded in `.local_stack_pids`.

Notes:

- If **`CHROMA_PATH`** is unset, the script exports **`DIGISEARCH_ALLOW_STUB=1`**. That is a substring stub: fine for smoke tests, not for retrieval quality. See [Seeding digisearch](#103-seeding-digisearch).
- **LLM URL:** the repository-root `.env` often sets `OPENAI_API_BASE=http://host.docker.internal:11434/v1` so that Compose can reach Ollama on the host. `run_stack_local.sh` rewrites `host.docker.internal` to `127.0.0.1` so digigraph, also on the host, can connect.
- Issue a development `dgk_live_` key after digikey reports healthy.

---

## 9. Authentication and JWT scopes

| Purpose | Scopes |
|---------|--------|
| Full local development | `*` (development only — never in production) |
| Hub, quant and search | `digigraph:workflow`, `digigraph:chat`, `digiquant:backtest`, `digiquant:optimize`, `digisearch:query` |
| Seeding search | add **`digisearch:ingest`** (or `*`) |

Store **`DIGIKEY_BFF_TOKEN`** in `.env`. That is the value digichat uses for the **`grant_type=bff_session`** exchange ([digikey/ARCHITECTURE.md](../digikey/ARCHITECTURE.md)).

Self-hosting does not relax this: the local stack uses the same token exchange, the same scopes and the same issuer/audience rules as production. That is what makes a local pass meaningful.

---

## 10. Data

### 10.1 digiquant data

Compose mounts [digiquant/data](../digiquant/data). Make sure a `{SYMBOL}.csv` file exists for each symbol you backtest. [scripts/run_stack_local.sh](../scripts/run_stack_local.sh) writes tiny synthetic files when the directory is empty.

### 10.2 digisearch corpora

- **In-repository seeds:** [digisearch/seeds/](../digisearch/seeds/), for example `digiclone_gold_brief.md`. Ingest them with `make seed-digisearch-local` once the stack is up.
- **EDGAR sample (financial disclosure text, local development, optional):** a slice of [**EDGAR-CORPUS**](https://huggingface.co/datasets/eloukas/edgar-corpus) — SEC 10-K–style sections, **not** academic quant papers, and **not committed to git**. Install the extra with `pip install -e "./digisearch[edgar-corpus]"`, then run `make export-edgar-digisearch-dev`, which writes `digisearch/devdata/edgar_sample/edgar_*.md` plus YAML sidecars. Compose mounts that directory read-only at **`/data/edgar_dev_corpus`**. Ingest into index **`edgar_dev`** with `make seed-digisearch-edgar-dev` when digisearch runs in Docker (paths inside the container), or `make seed-digisearch-edgar-dev-host` when it runs on the host. Then set **`DIGISEARCH_INDEX=edgar_dev`** in `.env` so digigraph queries the same Chroma collection — [`docker-compose.yml`](../docker-compose.yml) passes that variable to digigraph. Citation: Loukas et al., *EDGAR-CORPUS*, ECONLP 2021. Record your use in [SECURITY.md](../SECURITY.md) if you go beyond a small development slice.
- **Other large corpora are not bundled** (custom mail archives, for example). Ingest them with `POST /ingest` into a dedicated index, and record the licence and personal-data position in [SECURITY.md](../SECURITY.md).
- **Paths inside the container:** digisearch uses **`CHROMA_PATH=/data/chroma`** (a persistent volume). Seed files are copied into the digisearch image at `/app/digisearch/seeds` so ingestion works from inside the container with `DIGISEARCH_SEED_REMOTE_PREFIX=/app/digisearch/seeds`. EDGAR exports use `DIGISEARCH_SEED_REMOTE_PREFIX=/data/edgar_dev_corpus` instead.

### 10.3 Seeding digisearch

1. Issue or reuse a **`dgk_live_`** key with **`digisearch:ingest`** (or `*`).
2. From the repository root:

```bash
export DIGISEARCH_SEED_API_KEY=dgk_live_...

# digisearch on the host (paths are absolute paths on this machine):
make seed-digisearch-local

# digisearch in Docker (paths inside the container; seeds baked at /app/digisearch/seeds):
DIGISEARCH_SEED_REMOTE_PREFIX=/app/digisearch/seeds DIGISEARCH_URL=http://127.0.0.1:8002 \
  make seed-digisearch-local

# EDGAR development corpus -> index edgar_dev (after export-edgar-digisearch-dev):
export DIGISEARCH_SEED_API_KEY=dgk_live_...
make seed-digisearch-edgar-dev
# Host digisearch: make seed-digisearch-edgar-dev-host
```

Implementation: [scripts/seed_digisearch_local.py](../scripts/seed_digisearch_local.py) (digikey token, then `POST /ingest` per file). Export: [scripts/export_edgar_corpus_dev.py](../scripts/export_edgar_corpus_dev.py).

### 10.4 Chroma round trip

`DIGISEARCH_ALLOW_STUB=1` does **not** persist vectors. For an end-to-end ingest-to-query check, use real Chroma: either set `CHROMA_PATH` on the host, or use the Compose volume.

Test queries, once seeded, with a JWT that has `digisearch:query`:

```bash
TOKEN=...  # from POST /v1/oauth/token
curl -s -X POST http://127.0.0.1:8002/query \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"text":"gold carry systematic trading","index_name":"default","mode":"hybrid","top_k":5}'

curl -s -X POST http://127.0.0.1:8002/query \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"text":"digiclone briefing","index_name":"default","mode":"vector","top_k":5}'
```

### 10.5 No client data, ever

Self-hosting seeds **synthetic data only**. Never copy production rows, and never copy client data into a local stack. The plan allows an optional sanitised snapshot of schema *statistics* from the core database, never rows.

---

## 11. Health checks

Run these after the stack comes up. All six are cheap and none of them needs a production credential.

| Step | Command or action | Pass |
|------|-------------------|------|
| 1 | `curl -s http://127.0.0.1:8005/health` | digikey up |
| 2 | `curl -s http://127.0.0.1:8002/health` (Bearer if the deployment requires it) | digisearch up |
| 3 | `POST /query` with a JWT carrying `digisearch:query` | non-empty hits after seeding (not for stub-only smoke) |
| 4 | `curl -s http://127.0.0.1:8001/health` | digiquant up |
| 5 | digichat `GET /api/health` | enabled services **ok** |
| 6 | Chat in the user interface | a streamed reply; traces and sources if `DIGICHAT_TRACE_UI=1` |

The plan replaces this manual list with `dt status` / `make local-stack-health`, which also covers the database, every Worker `/healthz`, `dashboard-api`, MCP `tools/list`, a digitrace ingest round trip and an R2/KV/D1 put-and-get, and which exits non-zero on failure so CI can reuse it. That is S7.

The digigraph probe follows the port the digigraph really serves, through `DT_DIGIGRAPH_PORT` (default `8000`, the port compose publishes). On a host where `8000` already belongs to another stack the probe reads that other service and reports a healthy digigraph as FAIL — measured on a Mac with another stack on `8000`: `8000` answered `204` (a woodpecker server) while the real digigraph on `18000` answered `200`. Point the probe at the right port:

```bash
DT_DIGIGRAPH_PORT=18000 make local-stack-health
```

Three things about the knob. The gate reads the **process environment**, not the root `.env`, so export it or prefix the command as above. It takes a port number: plain decimal digits, `1`–`65535`, no sign and no surrounding whitespace, so `" 18000 "` is **not** a port and is refused like any other value that is not one. An empty value keeps the default `8000`. A value that is not one is **refused** — the gate fails and names `DT_DIGIGRAPH_PORT` — because a value that is not a port does not make the URL unparseable, it makes it point somewhere else: `8000@evil.com` would send the probe to `evil.com`, with `127.0.0.1:8000` read as userinfo. The refused value is never templated and never silently replaced by `8000`. The resolved URL is then checked to still be the loopback probe on that port, so a template that pointed elsewhere would be refused too. And it is not the `DIGIGRAPH_PORT` in the root `.env` — that contract key ("the port the digigraph dev server binds to") is a different name, and nothing reads it today.

The port digigraph actually listens on is set elsewhere, so the two have to agree: the host dev server takes `DG_PORT` (`scripts/run_local.sh`, default `18000`), and the no-Docker stack takes `PORT_GRAPH` (`scripts/run_stack_local.sh`, default `8000`, the same ports as compose).

One rule, wherever the port comes from: a port is plain decimal digits, `1`–`65535`, no sign and no surrounding whitespace. A contract row in `config/contract/services.yaml` that carries its own `port:` is read by the same validator, so a row whose port is not one is **refused** the same way — the row **fails** the gate and names the row and the value, it never falls back to a built-in URL, and it never crashes the gate with a stack trace. A row without a `port:` keeps the built-in URL and its knob.

The contract is read as the text that was written, so the YAML resolver cannot turn a bad port into a good one: `port: 8_000` is the text `8_000` and is refused, not the number `8000` that YAML 1.1 would have made of it. A port also has to read back the way it is written, so `port: 017` is refused — the file would otherwise mean two different ports. A row that carries a `port:` is checked even when it also carries a `url:`, and when both are valid the `url:` wins. A row whose `url:` points off the machine is refused, because the gate only probes `127.0.0.1`, and a row whose `url:`, `health_path:` or `requires:` is not text is refused rather than guessed at. A refused row is checked in **every** profile, so a bad row cannot hide behind a profile, and a row the contract does not name is still reported, as `contract row <n>`. A contract file that is neither readable YAML nor JSON is a clean error, not a stack trace.

A contract row may carry a `method:` only as `GET` or `POST`. A health check reads, or writes a nonce it reads back; a row naming another verb is refused, not changed to `GET`, because a silently probed GET would report a verdict on a request nobody wrote. Two transport rules apply to every probe whatever the row says. A redirect is a failure and is never followed: the gate validated the URL the catalogue names, and a followed redirect would report a verdict about an address nobody named. And the probe ignores `http_proxy`/`all_proxy`, so a proxy in the shell cannot move a loopback probe somewhere else after that check. A URL that is printed — in `dt urls`, in the `dt status` table or its `--json` payload, or in a refusal message — has any userinfo replaced by `***@`: the address stays readable, and a credential a row carried does not reach a terminal, a ticket or CI output.

---

## 12. digichat configuration

| Variable | Example (host, Compose backends) |
|----------|----------------------------------|
| `AUTH_SECRET` | `openssl rand -base64 32` |
| `AUTH_URL` | `http://127.0.0.1:3000` |
| `DIGIKEY_URL` | `http://127.0.0.1:8005` |
| `DIGIKEY_BFF_TOKEN` | the same secret as digikey's `DIGIKEY_BFF_TOKEN` |
| `DIGIGRAPH_INTERNAL_URL` | `http://127.0.0.1:8000` |
| `DIGIQUANT_INTERNAL_URL` | `http://127.0.0.1:8001` |
| `DIGISEARCH_INTERNAL_URL` | `http://127.0.0.1:8002` |
| `DIGITRACE_INTERNAL_URL` | `http://127.0.0.1:8003` |
| `DIGICHAT_ENABLED_SERVICES` | `digigraph,digisearch,digiquant,digitrace` |
| `DIGICHAT_DEV_AUTH` | `1` for password login without OIDC |

**Path C (digichat in a container):** Compose sets `DIGIGRAPH_INTERNAL_URL=http://digigraph:8000`, `DIGIKEY_URL=http://digikey:8005` and **`DIGISEARCH_INTERNAL_URL=http://digisearch:8002`** for federated health parity. Same variable names, container hostnames — that is the contract in miniature.

---

## 13. Optional MCP servers and optional model gateways

**digisearch MCP:** `docker compose --profile digisearch-mcp up`, on port **8765**. For IDE and OpenClaw clients; digigraph and digichat normally speak HTTP to digisearch directly.

**digivault MCP:** `docker compose --profile digivault-mcp up`, on port **8769**.

Both MCP servers bind every interface **inside** their container: `DIGISEARCH_MCP_HOST` and `DIGIVAULT_MCP_HOST`, default `0.0.0.0`, set in `docker-compose.yml` the same way the other MCP services set theirs. A process that listens on `127.0.0.1` inside the container is unreachable through a published port: the host curl answers nothing at all, and the other containers cannot reach `http://digisearch-mcp:8765/mcp`, the URL the tenantb embed config uses. The host side of both published ports stays on the loopback (`127.0.0.1:8765`, `127.0.0.1:8769`).

To bind elsewhere, write the variable in the root `.env` — compose interpolates it from there and it wins over the default:

```bash
DIGIVAULT_MCP_HOST=127.0.0.1   # in the root .env
```

The servers answer on the FastMCP allowlist: `127.0.0.1`, `localhost` and the service name (`digisearch-mcp`, `digivault-mcp`). A request carrying any other `Host` header is refused, so the machine's LAN name does not reach them — use the loopback address or the service name.

**OmniRoute (optional):** `docker compose --profile omniroute up`, on loopback **20128**. It needs `OMNIROUTE_AUTH_PASSWORD` at start — never the vendor default, and note that the default `docker compose config` does not supply it. Overlay: [`config/litellm.omniroute.yaml`](../config/litellm.omniroute.yaml). The house model pins stay on the OpenRouter slugs in `config/litellm.yaml`. See [providers/omniroute.md](providers/omniroute.md).

---

## 14. Local Cloudflare parity (target of S3)

To run the edge locally under `wrangler dev`, Miniflare supplies R2, KV, D1, Queues and Durable Objects. Two things it does not supply, both named as gaps in the plan:

1. **Container classes.** `wrangler dev` cannot run Cloudflare Containers reliably. The plan adds a shim that maps a container class to a Compose service URL, selected by an environment variable (`DT_VARIANT=selfhost`).
2. **Analytics Engine.** There is no Miniflare parity, so a local stub writes to digitrace or Postgres instead.

Cron triggers run under `wrangler dev --test-scheduled`, and service bindings resolve only inside one multi-configuration session (`wrangler dev -c a -c b …`). The plan runs every Worker in one such session so bindings resolve, with fixed ports and `--persist-to .wrangler/state`.

The `digitrace-langfuse` Containers Worker and its Compose file were retired
(never deployed) and removed; see
`docs/ops/digitrace-langfuse.md`. In-house digitrace
over OTLP is the default export; LangSmith remains a supported, optional
integration and is never the default.

---

## 15. Secrets

**Never commit a secret, never paste one into a comment, and never echo one into a log.** Secrets arrive as environment variables; use them by name.

The plan (S5) introduces a single secrets manifest at `config/contract/secrets.yaml` listing, per secret: its name, which consumers need it, whether it is required in the self-host variant or the hosted variant or both, and where the value comes from. `scripts/dt-secrets render` writes `.dev.vars` at mode 0600.

Intended behaviour, so you know what to expect:

- **Keychain first, token files as fallback:** on macOS, `scripts/dt-secrets` reads mapped `digithings-agent.*` Keychain items by exact service and account (the agents keychain `~/Library/Keychains/digithings-agents.keychain-db` when that file exists, then the same exact name on the default keychain). Agents may create or update those items with `dt-secrets store-keychain NAME` (value on stdin; never on a command line). Token files remain a fallback: an explicit name-to-path table, each path exact under `~/.config/digithings` (`forgejo-tokens/<user>.token` or `secrets/<name>.env`). The file must be mode 0600 and owned by the current user. A symlink that leaves that directory is refused. A name with no table entry is an error. A missing file is reported by name and relative path. Token files are not deleted. The tool never prints a value. A contract secret with no mapped file or keychain item is reported missing. Linux has no Keychain path; token files, `pass`, or a 1Password CLI still apply as in the Linux prerequisites.
- **Local-only keys** (the local Supabase anon and service keys, the local digikey root key) are generated locally. They are never copied from production.
- `.dev.vars`, `.dev.vars.local` and `.env.local` are ignored by Git, and the secret scan runs as a pre-commit hook and in CI.

As noted in section 2, `.env.local` is ignored today (rule `.env*`) and **`.dev.vars` is not**. Until S5 lands, check `git status` before you stage anything.

---

## 16. Security notes

- Align **`DIGIKEY_ISSUER`** and **`DIGIKEY_AUDIENCE`** across containers and host. `http://127.0.0.1:8005` and `http://digikey:8005` must match what the tokens actually carry ([digikey/ARCHITECTURE.md](../digikey/ARCHITECTURE.md)).
- **`X-LiteLLM-Proxy-Key`** is sensitive: loopback only, or TLS plus a trusted backend-for-frontend.
- **`/v1/research_turn`** on digisearch requires the **`digisearch[agent]`** extra in the image. Rebuild the optional extras per [digisearch/Dockerfile](../digisearch/Dockerfile) if you need that route.
- The local stack is loopback-only by default. Do not bind it to a public interface; do not reuse a local development key, token or `DIGIKEY_ADMIN_TOKEN` anywhere near production.

---

## 17. LLM route sanity

digigraph reads **`OPENAI_API_BASE`** from the environment (the repository `.env`). Host mode rewrites `host.docker.internal` to `127.0.0.1`. Research and chat calls go through that URL.

**Symptom:** a trace or user-interface error like *network connection failed* mentioning **`127.0.0.1:11434`** or **`4000`** — nothing is listening.

**Check:**

```bash
curl -sS http://127.0.0.1:11434/api/tags   # local Ollama
curl -sS http://127.0.0.1:4000/health      # LiteLLM, if you use the host LiteLLM path
```

**Fix, local Ollama:** start the daemon, then retry digichat.

```bash
ollama serve
# macOS: or run the Ollama app, same port 11434
# Linux: run it as a systemd unit
```

Make sure **`config/model_modes.local.yaml`** (or **`DIGI_MODEL_MODES_FILE`**) lists the models LiteLLM would use, for example **`ollama/qwen3:8b`**. digigraph strips the `ollama/` prefix automatically when `OPENAI_API_BASE` targets Ollama's OpenAI API on port 11434, so the runtime model id becomes **`qwen3:8b`**. Pull it with `ollama pull qwen3:8b`, or set `OLLAMA_MODEL=qwen3:8b`.

**Fix, LiteLLM only:** set `OPENAI_API_BASE=http://127.0.0.1:4000/v1` in the repository `.env` and run LiteLLM (see `run_stack_local.sh` and `config/litellm.yaml`).

If LiteLLM or Ollama cannot reach a model — not pulled, missing `OLLAMA_API_KEY` for cloud routes — digigraph fails even while every health endpoint is green. **A green health check is not a working model route.**

---

## 18. Parity with the hosted variant

The parity design is a target of S1 and S9. In outline:

- The **config contract** under `config/contract/` — services, ports, environment variables, secrets, bindings — is the single source of truth.
- **Generators** emit the wrangler `[vars]`, the Compose environment and `.env.example` from it, so the three cannot drift by hand-editing.
- **CI checks:** (a) a contract lint that every wrangler binding and variable, and every Compose environment entry, maps to the contract; (b) `supabase db reset` on a clean PostgreSQL 17 that applies every migration; (c) a nightly and per-pull-request `dt up --profile core` in GitHub Actions, followed by the health and API contract tests, with the same suite run as a read-only smoke test against production after a deploy; (d) a drift report for any new Worker or binding.

Today the drift is real and is item 7 of the plan's gap list: environment variable names differ between wrangler `[vars]`, Compose and `.env.example`. Sections 7 to 13 of this document are the current, hand-maintained equivalent.

---

## 19. Licence notes

**This repository is MIT licensed** — see [LICENSE](../LICENSE). The policy for everything else is [docs/LICENSING.md](LICENSING.md), which is the authoritative record; this section is a summary for people standing up a self-hosted stack.

- **Permissive licences are the default.** Weak copyleft (EPL-2.0, MPL-2.0, CDDL) needs a recorded decision naming the package, version, path, rationale, and that you consume it unmodified. Strong copyleft (GPL, AGPL, SSPL) is **not accepted by default** in shipped artefacts: it needs an explicit human decision recorded in `docs/LICENSING.md`, and the default answer is to replace the dependency.
- **Modifying a dependency changes the analysis.** Adding a line of our code to a copyleft component can change what we owe.
- **There is deliberately no CI licence gate.** The audit is a review-time step. Nothing in the build will fail because a dependency's licence changed.

The audit commands, from `docs/LICENSING.md`:

```bash
npx license-checker --production --summary
npm ls <package>
pip-licenses --format=markdown --with-urls
```

### 19.1 Runtime third-party surfaces a self-hosted stack adds

The inventory in `docs/LICENSING.md` is npm-client-only (verified against `package-lock.json` on 2026-09-13). Bringing the stack up locally also runs **container images**, which are third-party software the repository neither vendors nor pins in general. That surface is **not recorded anywhere in the repository today**. Confirmed against `docker-compose.yml` at `28f65195a`:

| Runtime surface | Source | Licence recorded in the repository? |
|-----------------|--------|-------------------------------------|
| `redis:7-alpine`, `valkey/valkey:9-alpine` | Compose file | no |
| `postgres:16-alpine` (the `digichat` profile database) | Compose file | no |
| `ollama/ollama:latest` | Compose file | no |
| `ghcr.io/digithings-ai/digillm:0.1.0` (digillm, LiteLLM from PyPI) | Compose file | no |
| `searxng/searxng:2026.9.3-a1144dda3` (tag re-pinned 2026-10-13, #3239) | Compose file | no |
| `diegosouzapw/omniroute:3.8.50` (optional profile) | Compose file | no — this one is the only image pinned by digest |
| `prom/prometheus:latest`, `grafana/grafana:latest`, `otel/opentelemetry-collector-contrib:0.109.0` | Compose file | no |
| `busybox:1.36` (OmniRoute auth guard) | Compose file | no |
| `digi-*` images | built from this repository | yes — MIT, via the repository `LICENSE` |
| EDGAR-CORPUS development sample | HuggingFace dataset, not committed | no — dataset terms are not recorded either |

**Reproducibility note, same measurement:** every image above except OmniRoute is referenced by a **tag**, and most by `:latest`. One row has been re-pinned since the 2026-09-13 census: searxng now carries `2026.9.3-a1144dda3`, the release tag for the searxng commit the production container bundle builds from, so the local sidecar and production run the same search engine (#3239). The content behind the remaining `:latest` tags can still change between two runs on the same machine. Only the OmniRoute image is digest-pinned. Pinning the rest, or recording the digests a stack actually ran, is open work and belongs with the self-host slices; this document does not claim bit-reproducible bring-up.

**Trademarks are separate from copyright.** The digithings name and logo are trademarks; see [TRADEMARKS.md](../TRADEMARKS.md). The MIT licence grants no trademark rights.

---

## 20. Superseded documents

- **[LOCAL_STACK.md](LOCAL_STACK.md)** — the previous local-stack note. Its content is merged here; the file is kept only so existing links keep working.
- **plans/2026-09-18-dev-cloudflare-containers.md** — the #3854 proposal for a *hosted development* Cloudflare stack. **Superseded** by the self-host reference stack: Cloudflare is production only, and a second set of Cloudflare accounts would duplicate infrastructure cost. The underlying problem it describes is real and still open — verifying the dashboard popup and digichat end to end without touching production traffic — and the self-host stack is where that verification now happens. Read it for the history, not for the plan.

---

## 21. Cross-links

- [ARCHITECTURE.md](../ARCHITECTURE.md) — hub versus verticals.
- [digikey/ARCHITECTURE.md](../digikey/ARCHITECTURE.md) — token exchange, scopes, JWKS.
- [digigraph/ARCHITECTURE.md](../digigraph/ARCHITECTURE.md) — orchestration.
- [digisearch/ARCHITECTURE.md](../digisearch/ARCHITECTURE.md) — ingest, query, backends.
- [DEPLOYMENT.md](DEPLOYMENT.md) — the production variant.
- [SECURITY.md](../SECURITY.md) — threat model, dependency-audit policy, secret scanning.
- [LICENSING.md](LICENSING.md) — third-party licence obligations.
- `digichat/ARCHITECTURE.md` — the user interface and backend-for-frontend, in the nested digichat repository.
