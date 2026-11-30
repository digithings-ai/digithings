# Agent Guide: digillm

## Purpose

digillm is the **single home for LLM client / API-wrapper / tooling code** in the
monorepo: a standalone, **provider-agnostic** OpenAI-compatible client with
routing, retry/backoff, response caching, the tool-calling loop, structured
output, and strict provider telemetry. It has **no FastAPI / service coupling**
and no hard dependency on `digitrace`; LiteLLM is the house upstream swap layer
via `OPENAI_API_BASE`, not an in-package assumption.

---

## Read First

In this order, before writing any code:

1. [`ARCHITECTURE.md`](ARCHITECTURE.md) — module map, public API, telemetry
   contracts, MCP hosting, and non-goals.
2. [`../AGENTS.md`](../AGENTS.md) — non-negotiable stack-wide rules.
3. [`digigraph/llm_client.py`](../digigraph/src/digigraph/llm_client.py) — the
   primary in-process consumer (grounding prompts and search tooling live
   *there*, not here).

---

## Pre-Flight Checklist

Before making any change to `digillm/`:

- [ ] Read `ARCHITECTURE.md` — Module Map, Public API, and Non-goals.
- [ ] Run `pytest digillm/tests -v --tb=short` — passes before and after.
- [ ] Run `ruff check digillm/src digillm/tests && ruff format --check digillm/src digillm/tests`
      — zero errors.
- [ ] Confirm **`import digillm` stays free of `fastapi` / `Request`** and of any
      provider-specific search module.
- [ ] Confirm new result data is a Pydantic v2 model / TypedDict in `types.py`,
      never a bare `dict`.
- [ ] Confirm there is **no fallback chain**: provider errors surface fail-fast.
- [ ] Confirm `[modes]` / `[trace]` / `[mcp]` stay optional — the base package
      (`openai` + `pydantic`) must install and function without them.

---

## Non-Negotiable Rules

Beyond root `AGENTS.md`:

- **Hard deps are `openai>=1.0` + `pydantic>=2` only.** YAML (`[modes]`),
  LangSmith (`[trace]`), and MCP (`[mcp]`) are opt-in extras; never move them to
  `dependencies`.
- **No FastAPI, no `Request` objects, no service coupling.** digigraph imports
  `digillm` in-process; digillm must never import digigraph back.
- **No vendor search tooling.** No OpenRouter web-search, Exa, xAI Live Search,
  or Responses-API helpers. Grounding prompts belong to consumers; digillm owns
  routing + the tool loop only.
- **Fail-fast, no fallback chain.** A provider error propagates; do not add a
  silent model/provider fallback.
- **BYOK / proxy overrides are context-local.** Use the `overrides.py`
  contextvars and their reset helpers / context managers; never leak a
  per-request key into process-global state.
- **Telemetry is a sink, not a side effect.** `emit_telemetry` is fail-soft and
  must never abort caller work; prompts, responses, search text, API keys, and
  raw exceptions are never fields on a contract (only a sanitized exception
  type).
- **An egress record is evidence, and evidence carries no payload.**
  `EgressRecord` records where a call went and a keyed digest of what went, never
  the content. The digest is off (`"absent"`) without a pepper, which is reported
  honestly rather than substituted with something weaker. (An `absent` record is
  not proof a pepper was missing — the `completion()` cache-hit record has no
  payload to digest and is `absent` either way.) Delivery is fail-soft,
  and the sink writes whether or not an observer is registered.
- **MCP hosting is loopback-only.** `python -m digillm.mcp_server` defaults to
  `127.0.0.1:8768` (`DIGILLM_MCP_PORT` override, `--stdio` for Claude Desktop).
  There is intentionally no supervisord program, stack slot, or Worker route.

---

## Anti-Patterns (do not do these here)

- ❌ Adding a provider-specific search / grounding branch (`openrouter_web_search`,
  `search_parameters`, Responses-API helpers, provider `extra_body` dials).
- ❌ `import fastapi` or accepting a Starlette `Request` anywhere in the package.
- ❌ Adding a required dependency on `digitrace`, `pyyaml`, or `mcp`.
- ❌ Returning bare `dict`s from public functions (use `types.py`).
- ❌ Introducing a retry/fallback chain that hides a provider failure.
- ❌ Writing a per-request BYOK/proxy key into module globals instead of the
  contextvars.
- ❌ Leaking prompts, responses, keys, or raw exception text into telemetry
  records.
- ❌ **Adding a field to an egress record that can hold a value.** `EgressRecord`
  is `frozen` and `extra="forbid"` on purpose: a record that can grow a new field
  can grow a `prompt` field, and a record that carries the prompt is a liability,
  not an audit trail. Provenance ("which call, which provider, which model")
  belongs on the record; content does not.
- ❌ **Letting a missing secret degrade into a weaker but working value.** If
  `DIGILLM_EGRESS_DIGEST_KEY` is unset, records must say
  `digest_algorithm: "absent"` / `payload_digest: null` — never fall back to an
  unkeyed `sha256`, never to a default key, never to "only if it's long enough to
  look like one". An unkeyed hash of a low-entropy payload is a table lookup, and
  the silent fallback is what hides that. Absent-and-honest beats present-and-lying.
  Length is not entropy either: the 32-character gate passes 32 × `a`, so peppers
  must be CSPRNG-generated per environment, never hand-invented.
- ❌ **Accepting a caller-supplied pre-computed digest.** `record_egress` deliberately
  takes no such parameter: any caller-supplied string is indistinguishable from a
  keyed one, which is exactly the hole it refuses to offer. (`compute_payload_digest`'s
  `key=` is a test seam, not a caller feature — it bypasses
  `DIGILLM_EGRESS_DIGEST_KEY` entirely, so production code must not pass it.)
- ❌ **Storing the pepper beside the records it protects.** The key and the JSONL
  ledger must not share a mount, a backup, or a read grant in any shared
  deployment — and a file mode is not a read grant, because no service in
  `docker-compose.yml` declares a `user:`, and none of the Dockerfiles behind the
  five digillm-importing compose services (`digibot`, `digigraph`, `digiquant`,
  `digisearch`, `digitrace`) has a `USER` directive, so those services run as uid
  0 and root reads the ledger whatever its bits say. Only a sink the
  process cannot read back separates them; see
  [ARCHITECTURE.md § Deployment](ARCHITECTURE.md#deployment-the-pepper-must-not-live-next-to-the-ledger).
- ❌ `.md` edits via `ruff format` — Markdown is not source (see root `ruff.toml`).

---

## Test Commands

The suite imports sibling workspace packages (`digisearch.embedding` in
`test_art9_egress.py`) and `mcp` in `test_art9_mcp.py`, so it needs the full workspace
install first — `uv sync --frozen --package digillm` alone collects with 1 error
(`ModuleNotFoundError: No module named 'mcp'`), and `--all-extras` without
`--all-packages` leaves 1 failure on the missing `digisearch` package:

```bash
uv sync --frozen --all-packages --all-extras   # prerequisite for the suite below
```

That full sync resolves on Linux and on Apple Silicon macOS 14 or later.
`digisearch[rerank]` requires `cuda-bindings` only on Linux, but `rerank` and
`all` still pull `torch`, whose locked release ships no source distribution and
only a `macosx_14_0_arm64` wheel for macOS. A scoped sync that adds digisearch
and leaves out those two extras is enough for this suite on any platform, and
installs no `torch`:

```bash
uv sync --frozen --package digillm --package digifetch --package digisearch \
  --all-extras --no-extra rerank --no-extra all
```

`--package digisearch` is required. `pytest digillm/tests` reads
`digillm/pyproject.toml`, not the root `pytest.ini`, so the sibling sources are
not on its `pythonpath`. Without digisearch installed,
`test_local_minilm_never_reaches_this_leaf` fails on the import.

```bash
# Full suite (offline; every provider call is monkeypatched).
pytest digillm/tests -v --tb=short

# Unit-marked subset only (the suite is marked `unit` module-wide).
pytest digillm/tests -m unit -q

# Single file
pytest digillm/tests/test_fail_fast.py -v

# Lint + format
ruff check digillm/src digillm/tests && ruff format --check digillm/src digillm/tests

# Base library installs with no optional extras
uv pip install --dry-run -e digillm/
```

> CI gate: this repository carries two workflows — the full `.github/workflows/public-ci.yml`
> on GitHub and the light `.forgejo/workflows/public-ci-light.yml` on Forgejo
> ([the split](../docs/agents/PUBLIC_CI_SPLIT.md)). The full suite's `unit` job does not run
> `digillm/tests`: it installs with `uv sync --frozen --all-packages --all-extras` then runs
> `pytest tests -m unit` (repo-root `tests/` only), a named `tests/dq` list, `digidev/tests`
> and `digifetch/tests`. The light `unit-affected` job does run it — `scripts/ci/unit_affected.py`
> maps `digillm/` to `digillm/tests`, so a PR that touches this component executes the suite
> below with `-m unit` on Forgejo. There is no `test-digillm.yml` and no `ci.yml`.
> The suite below is green locally.
>
> The suite is mostly `unit`-marked (`pytestmark = pytest.mark.unit` in
> `test_byok_isolation.py`, `test_digillm.py`, `test_fail_fast.py`,
> `test_provider_telemetry.py`, `test_egress_record.py`, `test_art9_egress.py` and
> `test_art9_mcp.py`, plus `@pytest.mark.unit` on three tests in
> `test_mcp_server.py`), so `-m unit` selects most of it. Forty-one tests are unmarked
> and therefore deselected: the wholly unmarked `test_cheaperinference_routing.py`
> (26), `test_web_search_usage_kind.py` (5) and `test_dsml_tool_calls.py` (5) modules,
> plus the five unmarked cases in `test_mcp_server.py`.

---

## More

The full module map, public API, telemetry contracts, MCP hosting notes, and
design rationale live in [`ARCHITECTURE.md`](ARCHITECTURE.md). Update that doc
whenever you change an interface or behavior.
