# Digi Ecosystem – Testing

How the suite is laid out, what the markers mean, and the commands that work from a fresh clone. See [CONTRIBUTING.md](../CONTRIBUTING.md) for requirements.

## Layout

`pytest.ini` collects from `tests/`, `digillm/tests/`, `digifetch/tests/` and `digisearch/tests/`. Inside `tests/`, one directory per component:

| Directory | Covers |
|---|---|
| `tests/dq/` | digiquant — models, backtest, data, optimize, export, pipeline, brokers, FastAPI |
| `tests/ds/` | digisearch — embedding egress, index chunks, MCP SDK, retrieval, route registry |
| `tests/dg/` | digigraph — models, workflow, graph, API, LLM, checkpoints |
| `tests/digigraph/` | digigraph — route registry, `execute_python` sandbox, ART-9 chat |
| `tests/dk/` | digikey — JWT, API keys, blocklist, scopes, CORS |
| `tests/dv/` | digivault — D1 store, frontmatter, backlinks, CLI |
| `tests/dvo/` | digivoice — capture, catalog, bindings, agent CLI |
| `tests/db/` | digibase — control plane, middleware, event emit, request masking |
| `tests/dsm/` | digitrace — CORS, `/healthz`, `/metrics`, OTel attributes, dual export |
| `tests/dsk/` | digiskills — compiler, ingest, frontmatter, CLI |
| `tests/dc/` | digibot — audit, heartbeat, scheduler, packaging |
| `tests/scripts/` | `scripts/` — guards, shims, and generated-surface checks |
| `tests/agents/` | the agent surface — `agents.yml` profiles, tier routing |
| `tests/baseline/` | the `baseline` gate — imports, schemas, CLI help, vendor content |
| `tests/config/` | compose, model catalog and config-contract checks |
| `tests/contracts/` | cross-service HTTP surfaces and the OpenAPI documents |
| `tests/integration/` | auth contract and request-id hops across services |
| `tests/provider_review/` | provider-review tooling |
| `tests/fixtures/` | shared doubles (canonical `FakeSupabaseClient` in `fake_supabase.py`) |

Root files: `test_e2e.py` and `test_e2e_contract.py` (stack tests, below), `test_ci_config.py`, `test_live_llm_guard.py`, and `conftest.py`, which installs the paid-LLM guard for every session.

## Markers

Registered in `pytest.ini`:

| Marker | Meaning |
|---|---|
| `unit` | No network, no Docker. Safe to run anywhere. |
| `integration` | Uses HTTP (TestClient or a live server). |
| `e2e` | Full stack: digigraph + digiquant must be up (LiteLLM checked on **127.0.0.1:4000** or **`LITELLM_URL`**). |
| `staging_e2e` | Execution tenancy against real Stripe/Cloudflare/Alpaca credentials; fails loud when they are absent rather than faking them. |
| `baseline` | Always-green gate: imports, schemas, CLI help. No external dependencies. |
| `slow` | Slow tests (e.g. a full backtest). |
| `quarantine` | Known-broken tests, excluded from the baseline gate. |
| `deselected` | Intentionally out of the default `-m unit` run (integration-only or pending stack). |
| `alpaca_paper` | Live Alpaca paper API; needs `ALPACA_PAPER_KEY_ID`/`SECRET`, never runs in CI. |

## Run tests

The toolchain is uv with Python 3.12. Install the interpreter once per machine, then use the `make` targets — they run every workspace member first, from the committed `uv.lock`:

```bash
uv python install 3.12

make test-unit        # unit tests + the digichat Vitest suite
make test-baseline    # the fast always-green gate
make test-e2e         # end-to-end; needs the stack (below)
make test             # everything
```

Bare `pytest` from the repo root does not work on a fresh clone: it collects `digillm/tests` and dies on a missing `openai`. If you need pytest directly, use the same form the targets use:

```bash
# All unit tests
uv run --all-packages --all-extras --frozen pytest -m unit -v

# One component
uv run --all-packages --all-extras --frozen pytest tests/dq -v

# Everything except e2e (no Docker required)
uv run --all-packages --all-extras --frozen pytest -m "not e2e" -v
```

## E2E

1. Start the stack:
   ```bash
   docker compose up -d
   ```
2. Wait for health (or use `docker compose ps`).
3. Run e2e:
   ```bash
   make test-e2e
   ```
4. Or point the tests at servers that are already running:
   ```bash
   export DIGIQUANT_URL=http://127.0.0.1:8001
   export DIGIGRAPH_URL=http://127.0.0.1:8000
   make test-e2e
   ```

If the stack is not up, e2e tests are **skipped** (no failure).

## CI

Two workflows, split by host — the split and its rationale are in [docs/agents/PUBLIC_CI_SPLIT.md](../docs/agents/PUBLIC_CI_SPLIT.md):

| Workflow | Host | When | Jobs |
|---|---|---|---|
| [`.forgejo/workflows/public-ci-light.yml`](../.forgejo/workflows/public-ci-light.yml) | Forgejo | every PR and every push to `develop` | `scope`, `lint`, `unit-affected`, `gate` |
| [`.github/workflows/public-ci.yml`](../.github/workflows/public-ci.yml) | GitHub | PRs into `main` and pushes to `main` | `scope`, `lint`, `secrets`, `unit`, `no-chroma`, `tui`, `licence`, `gate` |

Forgejo reads `.forgejo/workflows/` when that directory exists and hides `.github/workflows/` entirely, so the light workflow is the only producer of the `Public CI / gate` check on `develop`. `unit-affected` runs the pytest paths a diff maps to (`scripts/ci/unit_affected.py`), and exits 2 on a path the map does not know rather than running nothing.

The full GitHub suite adds what the light one leaves out: gitleaks and the PII guard (`secrets`), the whole unit suite, the Chroma-free public runtime (`no-chroma`), the Bun and Vitest front-end suites (`tui`), and the published-image licence gate (`licence`). `gate` fails unless every job in its workflow succeeded or was skipped.

Run locally before push:

```bash
make test-unit
make test-baseline
make doc-check                         # internal markdown links
python3 scripts/agents_init.py --check # generated agent surface is current
```
