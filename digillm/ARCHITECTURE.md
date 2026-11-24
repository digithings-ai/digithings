# digillm – Architecture

`digillm` is the **single home for all LLM client / API-wrapper / tooling code**
in the digithings monorepo. It is a standalone, **provider-agnostic** library
extracted from the mature `digigraph.llm` implementation. It speaks to any
OpenAI-compatible endpoint, carries **no vendor preference** (LiteLLM is the
house upstream swap layer via `OPENAI_API_BASE`), and has **no FastAPI /
service coupling** and no hard dependency on `digitrace`.

Consumers: **client_repo** adopts it now; **digigraph** and **digisearch** migrate
to it later (their current in-tree LLM modules are superseded by this package).

## Non-negotiables

- Python 3.12, Pydantic v2, full type hints, ruff line-length 100.
- Hard deps: `openai>=1.0`, `pydantic>=2` only.
- Optional extras: `[modes]` (PyYAML, for path-based mode resolution),
  `[trace]` (digitrace, for LangSmith tracing), `[dev]` (pytest, ruff, pyyaml).
- No `import fastapi`; no `Request` objects anywhere in this package.

## Module map

| Module | Responsibility |
|--------|----------------|
| `digillm/types.py` | Shared TypedDict request, tool-call, tool-definition, and JSON-schema response payload shapes. |
| `digillm/overrides.py` | Per-request proxy-key and BYOK contextvars, reset helpers, and context managers. |
| `digillm/cache.py` | SHA-256 response-cache keying, TTL/eviction, and cache clearing. |
| `digillm/client.py` | Compatibility import surface plus provider registry/routing, retry/backoff, completion, telemetry runtime, and the tool-calling loop. |
| `digillm/mcp_server.py` | Optional MCP server (`complete` tool over house routing; `[mcp]` extra). |
| `digillm/structured.py` | `structured_completion` (json_schema → validated Pydantic model) and `resolve_model` (opt-in test/medium/best resolution). |
| `digillm/telemetry.py` | Strict provider-agnostic records for node runs, logical calls, physical attempts, artifact references, and fail-soft observer delivery. |
| `digillm/egress_record.py` | GDPR egress ledger: one frozen `EgressRecord` per provider attempt (plus one for the `completion()` cache-hit path), carrying a keyed `HMAC-SHA256` digest of the outbound messages and never the payload itself. |
| `digillm/__init__.py` | Public API surface (re-exports). |

## Public API

```python
from digillm import (
  ArtifactRef, CacheStatus, CallPurpose, NodeRunRecord,
  ProviderCallRecord, ProviderAttemptRecord, TelemetryObserver, emit_telemetry,
    completion, run_tools, structured_completion,
    get_client_for_model, get_client, register_provider, resolve_model,
    set_proxy_key, reset_proxy_key, get_proxy_key, proxy_key,   # proxy override
    set_byok, reset_byok, get_byok, byok, clear_byok,           # BYOK override
    set_fan_out_detach_hook,                                    # consumer detach hook
    set_egress_observer, EgressRecord, EgressDecision,          # GDPR egress ledger
    EgressCategoryId,                                           # Art. 9 categories
    clear_caches,
)
```

## Non-goals (generic router)

digillm routes (model string + key + base URL) and runs the tool loop — it
owns **no vendor search tooling**: no `openrouter_web_search` / Exa server-tool
branch, no xAI Live Search (`search_parameters`) or Agent-Tools search, no
Responses-API helpers, no provider `extra_body` preference dials. Grounding
prompts live with consumers (e.g. `digigraph.llm_client`); provider errors
surface (fail-fast, no fallback chain). `python -m digillm.mcp_server`
(`[mcp]` extra) exposes the serializable slice (`complete`); `run_tools` /
`structured_completion` stay library-only (callable / model class).

### MCP hosting (loopback only — no stack slot)

digillm rides inside digigraph via library calls (digigraph imports
`digillm.completion` / `run_tools` in-process) — it is not a separately deployed
service. `python -m digillm.mcp_server` (default `127.0.0.1:8768`, `DIGILLM_MCP_PORT`
override) exists for trusted local clients and stdio (`--stdio` for Claude Desktop);
a wider bind needs gateway auth since callers spend the operator key. There is
intentionally no supervisord program, no stack slot, and no Worker route for digillm.
A future stack program would need its own edge-auth design first — explicitly out
of scope.

### Provider telemetry contracts

`NodeRunRecord`, `ProviderCallRecord`, and `ProviderAttemptRecord` separate graph work, one
logical invocation, and each physical provider request. All are frozen Pydantic v2 models with
`extra="forbid"`, producer-supplied stable UUIDs, closed lifecycle/retry enums, timezone-aware
UTC event times, and deterministic serialization. `ArtifactRef` carries identity and version only;
it never contains an artifact payload.

A logical cache hit has `attempt_count=0`. A successful non-cache call has at least one physical
attempt, and each retry after attempt 1 requires a closed `RetryReason`. Token usage and cost are
nullable: unavailable provider evidence is never represented as zero. Prompts, responses, search
text, API keys, secrets, and raw exceptions are not fields on any contract; only a sanitized
exception type may be recorded.

`TelemetryObserver` is an injectable synchronous sink boundary. `emit_telemetry` catches sink
failures and optionally reports only the record UUID and exception class, so telemetry cannot abort
the caller's portfolio work. The module starts no threads, opens no connections, and writes no
files on import. Task #1951 defines the vocabulary; Task #1955 adds the physical-attempt producer.
Task #1963 adds logical-call lifecycle and parentage. Full run/node/agent/ticker propagation and
the durable digiquant writer remain separate follow-up tasks.

### Logical provider-call instrumentation

**Purpose:** emit one terminal `ProviderCallRecord` for each logical invocation, including cache
hits, tool-loop turns, grounding, and structured repair. **Reason:** physical attempts prove that
transport work occurred but cannot explain why it existed, whether a cache answered it, which
call caused a follow-up, or what consumed the result. **Intent:** connect provider work to generic
research purpose and artifact disposition without importing digigraph, dashboard, ticker, or
portfolio semantics into this leaf library. **System contribution:** consumers can reconcile
logical research operations with physical reliability and cost evidence while preserving the
existing provider behavior.

`provider_call_context(...)` supplies a real `node_run_id`, closed `CallPurpose`, optional parent,
and exactly one successful disposition: immutable `ArtifactRef` values or a typed
`NoArtifactReason`. The context is optional. Calls without it retain incumbent aggregate and
physical-attempt behavior but do not fabricate a required node identity. Mutable call IDs, attempt
counters, retry reasons, and tool-follow-up lineage remain context-local; the registered observer
is process-wide so worker-thread attempts remain visible.

The outermost public invocation owns finalization. Nested wrappers, including OpenRouter search
through `completion()`, contribute to that one logical call rather than double-counting it. Each
tool-loop turn receives a fresh call ID and attempt counter; a follow-up references the preceding
selection call. Cache hits are successful zero-attempt calls with `CacheStatus.HIT`; direct search,
tool, live-search, and BYOK paths are explicitly bypassed. Failures and cancellations override any
prospective artifact disposition with `CALL_FAILED` or `CALL_CANCELLED`, and failures retain only
the sanitized exception class.

Consumers that validate a successful response after the provider wrapper returns may request
deferred finalization. The context handle buffers only successful logical records, permits the
latest success to receive its final no-artifact reason, and then delivers each record exactly once.
Failed and cancelled calls are already authoritative at the provider boundary and emit immediately.
This lets structured consumers append rejected output as `VALIDATION_REJECTED` instead of first
recording it as consumed and attempting a later correction.

Logical telemetry is observational and fail-soft. Record construction, optional provider evidence,
and observer delivery cannot alter cache ordering, retries/backoff, routing, tool execution,
return values, or raised exceptions. Unknown purpose or disposition must use the closed `UNKNOWN`
value rather than being silently omitted. Rollback is to stop injecting `provider_call_context`;
physical attempts and strict contracts remain intact. Task 1.5 owns durable buffering, flush, and
reconciliation.

`NodeRunRecord.fanout_key` (#1978) is an optional, bounded (1–200) label naming which fan-out item
one node execution was for. It is **opaque to digillm**: the producer supplies the string and this
package never interprets it. It is deliberately not called `ticker` — digigraph owns that
vocabulary, and `extra="forbid"` plus a test pin that boundary. A node with no fan-out cursor has no
key: absent, never `""` and never fabricated.

### Physical provider-attempt instrumentation

**Purpose:** emit one typed `ProviderAttemptRecord` for every provider request visible at
`digillm`'s transport boundary. **Reason:** aggregate usage counters collapse retries, failures,
latency, served-model identity, and missing evidence, so provider reliability and cost cannot be
reconciled. **Intent:** observe the incumbent provider behavior without changing retry counts,
backoff, routing, cache order, provider selection, response parsing, or exceptions. **System
contribution:** later dashboard persistence and reconciliation can distinguish provider-attempt
effects from logical-call, node, and portfolio effects.

`set_telemetry_observer(observer)` registers one process-wide sink, matching the existing startup
registration used by usage telemetry and ensuring provider calls made in worker threads remain
visible. The mutable logical-call UUID, attempt number, and next retry reason are held in a
`ContextVar`, so concurrent invocations cannot share counters. Passing `None` disables emission.
Observer failure, optional SDK metadata access, record construction, and delivery are all fail-soft;
none can alter the provider result or raised exception. Prompt/response/search payloads, secrets,
and exception messages never enter the record.

The attempt producer covers:

- each repository-visible `client.chat.completions.create(...)` invocation, including transient
  retries and empty-response retries under one generated call UUID;
- `client.responses.create(...)` in xAI web and X search; OpenRouter search delegates to
  `completion()` and is therefore counted once;
- streaming from request initiation through iterator exhaustion, recording success and final usage
  only after exhaustion, failure on iteration errors, and cancellation on generator or asyncio
  cancellation;
- served model, token usage, and cost only when the SDK/provider supplies valid evidence; missing or
  malformed optional evidence remains `None`, never zero.

The OpenAI SDK's default `max_retries=2` remains enabled. Those internal HTTP retries occur below
the repository-visible `create(...)` boundary and are opaque to this instrumentation. Therefore an
attempt record means one observable SDK invocation, not proof of exactly one HTTP exchange. A
canary test locks the SDK setting in place; changing or disabling it requires a separate measured
decision. Cache hits produce no physical attempt record.

digiquant migration `067_olympus_provider_telemetry.sql` owns the private normalized storage. Event
times remain producer facts; the database adds `recorded_at` as its write clock. That schema is not
part of `digillm` and does not create a persistence dependency for other consumers.

### `completion`

```python
completion(
    model: str,
    messages: list[ChatCompletionMessage],
    *,
    temperature: float = 0.2,
    tools: list[ToolDefinition] | None = None,
    tool_choice: str | ToolArguments = "auto",
    response_format: JsonSchemaResponseFormat | None = None,
    max_tokens: int | None = None,
    usage_kind: str = "chat",
) -> ChatCompletion
```

- Always returns the OpenAI `ChatCompletion` object — read
  `resp.choices[0].message.content` and `.tool_calls`. A cache hit rehydrates the
  serialized response, so the return type does not vary with caching.
- `tools=None` → the response is cached unless BYOK is active or `model` is an
  OpenRouter auto-router id (`_openrouter_auto_routed`; `client.py:2156-2168` —
  routing picks the real model per call, so caching the answer would key it to
  the alias rather than the model that answered).
- `tools` set → the object carries `choices[0].message.tool_calls` for a tool loop
  (never cached).
- `usage_kind` labels the call for provider telemetry (`"chat"` by default).
- `response_format` → OpenAI json_schema structured output (mutually exclusive
  with `tools`).
- **The `model` argument is used as given** — a registered `provider/model_id`
  prefix routes to that provider and the bare `model_id` is sent on the wire;
  any other string is passed through unchanged. There is **no hidden env/YAML
  model substitution** (that was a digigraph deployment behavior; here mode
  selection is the explicit, opt-in `resolve_model`).
- **Self-prefixed model ids** (`_SELF_PREFIXED_MODELS` → `_wire_model`). Stripping
  one prefix assumes a provider's model id never repeats the provider's own name.
  OpenRouter's auto-router breaks that: its id *is* `openrouter/auto`, so its
  litellm form carries the prefix twice (`openrouter/openrouter/auto` — the form
  operators write in the README and in the research provider diagnostics under
  `digiquant/scripts/research/`; no tier config lists it) and stripping one still has
  to leave one behind. Ids listed in the table are restored after the
  split, so **both spellings reach the wire as `openrouter/auto`**.

  This matters for BYOK, which can only produce the single-prefix form:
  `digigraph.llm_auth.byok_routable_model` strips the provider's own prefix to a
  *fixpoint* and re-applies exactly one, and that fixpoint is load-bearing — it is
  what stops the middleware and the resolver disagreeing about a hostile header. So
  the seam was fixed here rather than in the normalizer, leaving the credential-path
  invariant untouched. Before this, a BYOK auto-router request reached the wire as a
  bare `auto`, which OpenRouter rejects, and the `endswith("/auto")` test that gates
  the #802 curated candidate pool silently never fired for it either.
- **Empty-response self-heal.** A 200-OK with no usable output (empty `choices` /
  blank content and no `tool_calls`) is treated as a transient provider hiccup and
  retried with a short backoff (`DIGILLM_EMPTY_RETRY_MAX` / `DIGILLM_EMPTY_RETRY_BACKOFF`).
   Provider errors surface to the caller — there is no fallback chain. Empty
   retries re-ask the same model. A persistent blank is returned unchanged
   (callers stay graceful).
- **Banned models (#3078).** `completion` and `run_tools` reject banned ids
  (`ollama/qwen3:8b`) with `ValueError` before any provider call — digillm is
  the central source of truth, so a routing layer above it can never silently
  run a forbidden model.
- **Same-tool error breaker (#3078).** `run_tools` raises `RuntimeError` after
  `DIGILLM_SAME_TOOL_ERROR_LIMIT` (default 2) *consecutive* same-tool+same-error
  failures instead of feeding another identical error back to the model. Any
  successful tool call resets the streak.

### `run_tools`

```python
run_tools(
    model, messages, tools,
    execute_tool: Callable[[str, dict], str | dict],
    *,
    temperature=0.2, max_tool_rounds=5,
    max_tool_calls: int | None = None,
    on_tool_step: Callable[[str, Any], None] | None = None,
    parallel_safe_tools: set[str] | None = None,
    stream_deltas: bool = False,
    final_response_format=None,
    reasoning_effort: str | None = None,
) -> str
```

**Hard tool-call cap.** `max_tool_calls` bounds *executed calls*, not rounds: every
dispatched call counts, so several parallel calls in one round consume several units
of the budget. When a round would cross the cap, only the remaining allowance runs,
the rest of that round is discarded unexecuted (never dispatched, never appended as a
tool result) and the loop goes straight to the existing forced tool-free wrap-up, so
the final answer is synthesised from the results already gathered. Callers see
`("tool_call_limit_reached", {max_tool_calls})` once, immediately before that wrap-up
(instead of `("round_limit_exhausted", …)`). `None` keeps the round budget alone.
Consumers forward the deployment's cap as `X-Digi-Max-Tool-Calls` (digigraph →
`research_node`/`run_research_agent` → `run_tools`).

**Chat reasoning level.** `reasoning_effort` is the chat's /effort
(low/medium/high). On streamed turns, `chat_reasoning_effort(model, requested)`
decides what goes on the wire. Which models have configurable levels
(`reasoning_effort_configurable`) is a `ReasoningEffortPolicy` the application
registers with `set_reasoning_effort_policy`; the ids live in
`config/model-policy.json` (`reasoning_effort`: today DeepSeek V4.1 Flash 1017,
gpt-5/6, gpt-oss, Gemini 3), and digigraph registers them at import because
digillm reads no files. Without a registered policy no model gets the field.
Models with configurable levels get the requested level. With none requested they keep their default,
which means the field is omitted, except 1017, which only reasons when asked and
gets `medium`. The house slug `deepseek/deepseek-v4.1-flash` and
`openrouter/deepseek/deepseek-v4.1-flash` use that same policy key, so an unset
/effort sends `medium` and an explicit low/medium/high is sent as given. Their
Cheaper Inference catalog id stays `deepseek-v4.1-flash`, and that bare catalog
id still omits the field. Other models never get the field. A 400 that names
`reasoning_effort` or `stream_options` drops that field once and retries, so the
turn falls back to the model's default reasoning instead of failing.
Non-streaming calls never send it. The CI LiteLLM overlay sets
`allowed_openai_params: [reasoning_effort]` on those routes because
`drop_params` strips it from `openai/` models.

Non-streaming loop. `parallel_safe_tools` replaces digigraph's import of
`digigraph.orchestration.registry.list_tool_names("parallel_safe")`: when *all*
tool calls in a round are in this set (and there is more than one), they run
concurrently; otherwise calls run sequentially.

Each concurrent call is submitted as `copy_context().run(_execute_tool_in_fan_out, ...)`.
A pool worker starts with an *empty* context, so an override bound by `set_byok` /
`set_proxy_key` reads as `None` inside a bare submit — and a parallel-safe tool that
calls an LLM itself would then bill the wrong key. The copy is taken **per submit**:
a single `Context` cannot be entered by two threads and raises `RuntimeError: cannot
enter context ... is already entered` in the second.

What the copy must *not* carry is the logical-call telemetry handle. A copy propagates
references, not values, so a bare submit would hand all N workers the one mutable
`ProviderCallContextHandle` the caller holds: each writes its `last_call_id` (leaving a
later follow-up call parented on whichever sibling finished last) and each appends to
the single deferred-record list that `finalize()` tuples and clears. So the wrapper
clears it first — **propagate credentials, not the mutable telemetry handle** — which is
what a worker inheriting an empty context saw for this module's var, and what keeps the
"context-local" half of the telemetry contract above true. Nesting fan-out calls under
their parent's logical call is a separate feature needing a per-worker handle and a
join-time merge.

That means clearing **two** vars per worker, not one. `detach_provider_call_context()`
reaches only this module's `_provider_call_metadata`, and a consumer may layer its own
logical-call var *holding the very same handle* — digigraph's
`usage._LOGICAL_CALL_CONTEXT` does. digillm is a leaf library and cannot import into a
consumer to clear it, exactly as it cannot write into a consumer's usage accumulator, so
the consumer registers a callback on the same terms: `set_fan_out_detach_hook(fn)`,
process-wide, no-op until registered, and a raising hook is logged rather than allowed to
fail the tool call. Leave it unregistered and the second var stays shared — the defect
moves one layer up rather than being fixed. The **serial** branch of a tool round runs in
the caller's own context, not a copy of it, so it deliberately clears neither: unbinding
the caller's live handle there would lose its deferred records.

### `structured_completion`

```python
structured_completion(
    model, messages, output_type: type[BaseModel],
    *, temperature=0.2, max_tokens=None, strict=True,
) -> BaseModel  # validated instance of output_type
```

Builds a json_schema `response_format` from `output_type`, calls
`completion`, strips markdown fences, narrows to the outermost `{...}`,
and `model_validate`s. (digigraph's structured path returned a `str`; this
wrapper provides the validated-model contract client_repo expects.)

When `strict=True` (the default), the schema is normalized via the OpenAI
SDK's own `openai.lib._pydantic.to_strict_json_schema` — plain
`output_type.model_json_schema()` sets `additionalProperties: false` only when
the model has `extra="forbid"`, and never force-lists every property in
`required` (fields with defaults are simply omitted), which OpenAI-family
strict-schema providers reject outright. Falls back to plain
`model_json_schema()` with a warning if that (private, unexported) SDK helper
is ever unavailable.

### `resolve_model`

```python
resolve_model(mode, modes: dict | None = None, *, path=None, default=None) -> str
```

Opt-in test/medium/best resolution. **Deployment-agnostic**: takes an explicit
`{mode: model}` mapping or a caller-supplied YAML `path` (flat mapping or a
`defaults:` sub-mapping, matching digithings' `model_modes.yaml`). It hardcodes
**no** config-directory location. Callers may also just pass a concrete model
string to `completion` and skip this entirely.

## Provider routing

`get_client_for_model(model)` is the single client entry point:

- **House and BYOK path (LiteLLM):** when `OPENAI_API_BASE` is an **explicitly
  declared** LiteLLM proxy (the documented `:4000` listen URLs, or a
  comma-separated `DIGILLM_TRUSTED_LITELLM_BASES` allowlist), **every** call
  uses `get_client()`. Registered prefixes stay on the wire as LiteLLM
  `model_name` keys (digiquant pins are unprefixed OpenRouter slugs). There is
  no prefix-skip: BYOK does not open a direct vendor HTTP client. A non-empty
  `OPENAI_API_BASE` that is merely "not OpenRouter" (direct OpenAI, Ollama
  `:11434`, an arbitrary HTTPS origin) is **not** a proxy — that negative test
  was the #3605 secret-exposure bug.
- **BYOK through LiteLLM:** `set_byok(api_key, base_url)` still binds the
  user's token. With a declared LiteLLM proxy, that token is passed as LiteLLM
  clientside credentials (`extra_body.api_key` / `extra_body.api_base`) so
  LiteLLM authenticates to the **catalog** provider host while the HTTP client
  stays on `OPENAI_API_BASE` with the house proxy key. `api_base` outside the
  five `config/byok-providers.json` hosts is refused in digillm before the
  request is sent; LiteLLM's `configurable_clientside_auth_params` regex on
  each model group is the second gate. Custom OpenAI-compat endpoints are not
  a BYOK path. Response cache is skipped in-process **and** at the proxy:
  BYOK `extra_body` always includes `cache: {no-cache: true, no-store: true}`
  so LiteLLM's shared cache cannot reuse one principal's completion for
  another. `_with_byok_litellm_pass_through` is a no-op when the base is not a
  declared proxy (leftover OpenRouter rewrite, direct vendor, Ollama).
- **Default base vs LiteLLM:** a declared LiteLLM proxy routes every prefix
  through `get_client()`. The leftover OpenRouter CLI rewrite
  (`apply_digiquant_house_env()` in `digigraph/src/digigraph/model_config.py`)
  is a default base, not that proxy: house `anthropic/` / leftover
  `openrouter/` stay on that default client so they do not hit
  api.anthropic.com; prefixed BYOK uses the user Bearer against the vendor
  URL; leftover `gemini/` / `xai/` stay vendor clients (`GEMINI_API_KEY` /
  `XAI_API_KEY`). Any other non-proxy `OPENAI_API_BASE` does not inherit that
  leftover-rewrite special case.
- **Diagnostics without a proxy:** a `provider/model_id` prefix matching the
  registry routes to a dedicated vendor client (BYOK: uncached user key;
  otherwise cached operator key). Every other model string uses `get_client()`
  (`OPENAI_API_BASE` / `OPENAI_API_KEY`). No per-provider `extra_body` dials —
  requests go out as built (plus BYOK pass-through on the proxy path).

Built-in registry (`xai`, `gemini`, `openrouter`, `anthropic`): prefix parsing
and no-LiteLLM diagnostics — not a skip around LiteLLM. Extend at
runtime via `register_provider(prefix, base_url, api_key_env)`.

A missing required provider key raises `RuntimeError` (no silent fallback), so
misconfiguration surfaces immediately rather than masquerading as a default-model
call.

Every client — cached, provider, and both uncached BYOK paths — is constructed with
an **explicit** `timeout=` (#1734). The value is `httpx.Timeout(600, connect=5.0)`,
byte-identical to the OpenAI SDK default it replaces, so this states the existing
bound rather than changing it: previously the bound lived only in the SDK's
constants module, invisible from this repo and free to move on a dependency bump.
Override with `DIGILLM_REQUEST_TIMEOUT_SECONDS` / `DIGILLM_CONNECT_TIMEOUT_SECONDS`.

Both are read **once at import**, not per call, because `_client_cache` is keyed on
`(api_key, base_url)` only — a call-time env read would hand a cached client its
stale timeout and falsify the cache's "recreated when env changes" contract.

The silence budget for one `completion` is the product of three layers, not this
value alone: the SDK's own `max_retries=2` (3 HTTP attempts) x `_create_with_retry`'s
`DIGILLM_PROVIDER_MAX_ATTEMPTS` attempts (default 12; the daily pipeline sets 2 —
one retry only, #3078), each attempt bounded by the read timeout. Lowering
`DIGILLM_REQUEST_TIMEOUT_SECONDS` is the only single-knob way to shrink that product.
Orthogonal to the budget, `DIGILLM_MAX_CONCURRENT_CALLS` (default 8) caps how many
logical calls may be in flight at once — burst smoothing for fan-out stages, not
a time bound (#3738).

**The fail-fast budgets are workflow-owned, not library defaults.** The daily
digiquant pipeline pins `DIGILLM_PROVIDER_MAX_ATTEMPTS=2`,
`DIGILLM_EMPTY_RETRY_MAX=1`, and `DIGILLM_MAX_CONCURRENT_CALLS=8`
(`.github/workflows/pipeline-digiquant.yml`). The library defaults (12 / 4 / 8)
preserve the historical non-pipeline behaviour, so a local
`python -m digiquant.portfolio.chain` run without that env gets much longer retry
budgets than the #3078/#3737 fail-fast intent. For local parity, export the pins:

```bash
export DIGILLM_PROVIDER_MAX_ATTEMPTS=2
export DIGILLM_EMPTY_RETRY_MAX=1
export DIGILLM_MAX_CONCURRENT_CALLS=8
```

`apply_digiquant_house_env()` (`digigraph/src/digigraph/model_config.py`) sets the
house model-routing base, not these budgets — it does not cover this gap.

### Usage observer contract

`set_usage_observer(callback)` installs one process-level, best-effort observer used by
`digigraph.usage`. A terminal model operation emits exactly one callback with fixed
metadata: kind, model, success, duration, application-level retry count, usage totals, cost,
and source count. `_create_with_retry` invokes an internal attempt callback immediately before
each SDK call, so `retry_count` is the actual helper-attempt count minus one; empty-response
retries contribute to the same count.

The observer receives no messages, prompts, response bodies, tool arguments/results,
credentials, or reasoning. It is optional and observer exceptions are swallowed so telemetry
cannot change the public completion/search return contract or fail a provider call.

## Egress record (GDPR: "what left the process")

`digillm/egress_record.py` answers the question telemetry cannot: for any single outbound
call, *what data left this process, to where, under whose decision*. It emits one
`EgressRecord` per provider attempt at the `_create_with_retry` chokepoint, plus one for
the `completion()` cache-hit path where nothing left.

Each record is `frozen=True` with `extra="forbid"`, and carries destination, provider,
model, purpose, `decision`, `category_ids`, `cache_status` and `outcome`. It carries **no
payload**. A copy of the outbound messages in a log file is not an audit trail — it is a
second copy of the data with weaker access control than the database it came from.

What it carries instead is `HMAC-SHA256` over the canonical outbound messages under the
pepper in `DIGILLM_EGRESS_DIGEST_KEY`. That keeps two properties that both matter:
a reader can still answer "were these the same outbound messages?" (joinable across runs
and providers), while a reader holding a candidate list cannot rank or confirm it.
The digest covers the `messages` array only, never the whole request kwargs — which carry
the user's BYOK key in `extra_body` (`client.py:1371` for the choice, `client.py:696-703`
for the key). So two calls that differ only in `tools`, `model` or `temperature` share a
digest; the digest answers "same messages", not "same request".

**The digest is off by default, and that is visible on purpose.** With no pepper (or one
under `MIN_DIGEST_KEY_LENGTH`), records still emit, with `digest_algorithm: "absent"` and
`payload_digest: null`. There is no unkeyed fallback: `sha256` of a low-entropy payload is
the payload, found by table lookup, and a silent fallback would hide that. That length
gate is not an entropy gate: 32 characters of `aaaa…` passes it, so a hand-invented
pepper degrades the digest back into a lookup table — generate with a CSPRNG per
environment (`.env.example` carries the command), never by hand. Measured on
`task/1139-digillm-egress-record` at `1c3346585`, `pytest digillm/tests/test_digillm.py`
produced 83 records and the full `pytest digillm/tests` produced 156, every one of them
`absent`. So read the ledger's `digest_algorithm` distribution before relying on it: a
ledger of `absent` records proves egress *happened* and *where it went*, not what was sent.

`decision` is `unscreened` on every call that reaches the wire. This leaf screens nothing
— the filter is L3 (REF-1085, REF-959). `unscreened` is the honest value and the baseline
the filter will later be judged against. `EgressDecision` also defines `pass` / `masked` /
`refused` so L3 has somewhere to write its verdict without changing the record's shape,
and `EgressCategoryId` closes the Art. 9 category set to the eight GDPR special-category
ids. Those ids are **defined locally, with no canonical copy to drift from**: digillm
depends on no other in-repo package (`digibase` has no GDPR module), and the set is closed
by design because a record that could hold free text could hold a matched value.

Delivery is fail-soft, like `set_usage_observer`: neither a registered observer nor a
failing disk may break an LLM call. The JSONL sink writes whether or not an observer is
registered, because a callback nobody registers is not evidence.

### Reading limits

Eight, so no reader over-reads the ledger:

- **Granularity is one digillm provider attempt, not one HTTP packet.** The OpenAI SDK
  retries a single `create()` internally, so one record can stand for more than one
  request on the wire.
- **A streaming attempt records `outcome: "started"`**, not `succeeded`. The record is
  written when the request is accepted, before the stream is read, because the payload has
  already left by then and the record is frozen. The terminal result is in the telemetry
  record, joinable on `call_id`.
- **A failed attempt is recorded even when it failed before the wire** (DNS, local
  serialization). That over-counts on purpose: a ledger that misses calls it could not
  prove went is worse than one that lists the ones it could not prove did not go.
- **A local default sink is test-polluted.** `digillm/tests/test_digillm.py` has no
  autouse fixture redirecting `DIGILLM_EGRESS_LOG_PATH`, so running the suite appends
  unit-test records to the real default ledger — with `destination` values like
  `<MagicMock …>` and `purpose: "unknown"`. Filter them out (`jq -r 'select(.destination
  | startswith("http")) | .digest_algorithm'`) before drawing any conclusion from a
  checkout-local ledger.
- **The digest answers "same messages", not "same request".** `model`, `tools`,
  `temperature` and `response_format` are outside the digest (see above). Do not use a
  matching digest as evidence that two requests were configured identically.
- **Digests reproduce across runs only for JSON-native payloads.**
  `canonical_payload_bytes` serializes with `default=str`, which coerces an exotic
  value via `str()` and can embed a memory address — so such digests may not match
  across processes. Outbound messages are dicts of strings, so this is latent, not
  live. The `default=str` stays on purpose: without it `json.dumps` raises,
  `record_egress` drops the record, and a missing record is worse than a
  non-reproducible digest.
- **The `call_id` join needs persisted telemetry.** The ledger is durable by design
  (JSONL sink, written whether or not an observer registers), but telemetry delivery
  is observer-only — `telemetry.py` has no sink, so the `call_id` →
  `ProviderCallRecord.node_run_id` hop (`telemetry.py:143-144`) resolves only where
  the deployment persists telemetry. A ledger alone proves egress happened, where it
  went, and (with a pepper) what messages went; attributing that to a node run
  needs the other half of the join stored somewhere. Making telemetry durable is
  out of scope for this ticket.

On the API surface: `record_egress` takes no pre-computed digest — the record computes its
own from the payload it is given, so a caller cannot hand in a digest that disagrees with
the payload. `compute_payload_digest(payload, *, key=None)` is public and accepts a
caller-supplied key, which is a **test seam, not a caller feature**: passing a key there
bypasses `DIGILLM_EGRESS_DIGEST_KEY` entirely, so production code must not use it.

### Deployment: the pepper must not live next to the ledger

The digest is only a privacy mechanism if the key is **not** co-located with the records
it protects. Today both default into the same checkout — the key in `.env`, the records in
`digiquant/results/egress/records.jsonl`, both reachable by the same process under the same
operator. That is acceptable for local development and wrong for any deployment a second
person can read.

**One precondition decides whether any of this is possible: the digillm process must not
be able to read the ledger.** As of this writing it can. No service in `docker-compose.yml`
declares a `user:`, and none of the Dockerfiles behind the five digillm-importing
compose services (`digibot`, `digigraph`, `digiquant`, `digisearch`, `digitrace`)
has a `USER` directive, so those services run as uid 0 — and root ignores file mode bits. Chmod-ing the ledger to `0222`, or
root-owning it on a volume, separates the ledger from *other operators*, not from *this
process*, which also holds the pepper in its environment. That is the exact co-location
the rule exists to prevent, and it looks like compliance while providing none. Set
`DIGILLM_EGRESS_LOG_PATH` and the separation question is not yet answered; answer it, or
use a sink where the answer is already yes.

Required separation in staging and production:

- **Put the ledger somewhere the digillm process genuinely cannot read back.**
  `DIGILLM_EGRESS_LOG_PATH` only reaches a regular file: the sink opens the path
  for append (`path.open("a")`) and the module has no syslog/OTLP branch, so a
  FIFO would block the request path and a socket cannot be written at all.
  Genuine separation is unavailable in this stack until `egress_record` grows a
  collector transport — or the deployment consumes records through the in-process
  observer with `DIGILLM_EGRESS_LOG_PATH=off`. **Then run this necessary (not
  sufficient) check**, because the recipe is silently satisfiable by a mount
  that grants nothing — `NO-SINK` and `LEAK` are both failures:

  ```bash
  # MUST print "ok". It shows the process cannot read that file, not that
  # records are actually being written.
  docker compose exec <service> sh -c '[ -e "$DIGILLM_EGRESS_LOG_PATH" ] || { echo NO-SINK; exit 1; }; [ -r "$DIGILLM_EGRESS_LOG_PATH" ] && echo LEAK || echo ok'
  ```
- Set `DIGILLM_EGRESS_LOG_PATH` **explicitly in every service that imports digillm** —
  `digibot`, `digigraph`, `digiquant`, `digisearch`, `digiskills` and `digitrace` all
  declare the dependency (`digiskills` ships no compose service of its own, so its
  vars ride with whichever service hosts it). Unset, it does not resolve to a host path: no image copies
  `digiquant/` or `.git`, so the checkout walk falls through to `$CWD` and the ledger lands
  under `$CWD/digiquant/results/egress/records.jsonl` (`/app/...` for `digibot`,
  `digigraph` and `digiquant`; `/app/digisearch/...` and `/app/digitrace/...` for those
  two, whose runtime `WORKDIR`s differ) **inside the container's writable
  layer**, where it is destroyed on the next recreate while every health check stays green.
  (For the observer route, set it to `off` instead.)
- Inject `DIGILLM_EGRESS_DIGEST_KEY` into each of those services' environments, from
  whatever secret store the deployment uses — `env_file` for the whole stack, or a
  per-service `environment:` entry (which is per-service, so one service's pepper does not
  reach the others). (A GitHub org secret is workflow-scoped and does **not** reach
  compose; Bitwarden Secrets Manager is still an open migration in this repo, REF-95, so do
  not plan around `bws`.) Never a committed `.env`, never a value in `.env.example`.
- One key per environment, never shared. A reused pepper makes every deployment's digests
  comparable, so a copy of one ledger becomes a dictionary for all of them.
- Do not bind the key and the ledger onto the same mount, and do not let one backup cover
  both — a backup containing the pepper and its own ledger recovers candidate ranking
  wholesale, which defeats the mechanism.
- Rotate the pepper on the same schedule as the other per-environment secrets in
  `docs/ops/SECRETS_ROTATION.md`, and whenever the ledger store changes custody — there is
  no cadence row for this key yet, so add one when that table is next revised. Rotation
  changes every future digest, so records written under the old key become unverifiable
  against new records; keep the old ledger and the old key in separately-guarded custody
  if counsel needs to verify historical entries.

Reading `digest_algorithm: "absent"` across a ledger's **non-cache-hit** records is a
**finding**, not a curiosity: it means that environment never had a pepper, so its digests
cannot be recomputed and the ledger cannot evidence what was sent. Filter `cache_hit`
records out first — they carry no payload and are `absent` with or without a pepper, so a
lone `absent` line proves nothing either way. A ledger that is *part* `absent`, part
`hmac-sha256` is not a total failure: it means the pepper was installed partway through the
ledger's life, and only the records before that point are unverifiable. Wire the secret
before relying on the ledger for a compliance question, and check every service, not one.

## Per-request override contract (contextvars)

This is the contract **digigraph** will use after migration (follow-up #12). The
header parsing stays in digigraph's FastAPI middleware; digillm exposes only
plain contextvar setters and reads them when building clients.

| Setter | Reads in | Effect |
|--------|----------|--------|
| `set_proxy_key(token)` / `reset_proxy_key(tok)` (or `with proxy_key(token):`) | `get_client()` default path | Per-request LiteLLM proxy / bearer key. Priority: proxy override → `LITELLM_PROXY_API_KEY` → `OPENAI_API_KEY` → dev sentinel (declared trusted LiteLLM base only; see env table). |
| `set_byok(api_key, base_url=...)` / `reset_byok(tok)` (or `with byok(api_key, base_url):`) | `get_client()` / `_create_with_retry` | Bring-your-own-key. With a **declared** LiteLLM proxy (`OPENAI_API_BASE` on the trusted-proxy allowlist), the LiteLLM client is reused and the user's key/base go in `extra_body` (clientside credentials) together with `cache: {no-cache, no-store}`. Without a declared proxy, returns an **uncached** client at the user's endpoint (prefixed BYOK against the vendor URL). Always **bypasses the in-process response cache**. |
| `clear_byok()` | same var, no token | Drops the override token-free — for a thread running inside a `copy_context()` snapshot, which inherits the binding but not the reset token. Use `reset_byok` in the frame that bound it; clearing there would strand that frame's token. |
| `detach_provider_call_context()` | `_provider_call_metadata`, no token | Drops the inherited logical-call metadata — for a fan-out worker running inside a `copy_context()` snapshot, which would otherwise share the caller's *mutable* `ProviderCallContextHandle` with every sibling. Restores what a worker with an empty context saw **for this var only**. |
| `set_fan_out_detach_hook(fn)` | run at the top of every *parallel* tool worker | Lets a consumer clear a logical-call var it layers on top of digillm's — necessarily holding the same mutable handle, so the copy would share it. Process-global, `None` disables, a raising hook is logged and the tool call proceeds. The hook runs inside the worker's copied context, so it must clear token-free and must not touch credentials — carrying those across is the point of the copy. |

digigraph's middleware will translate (today's code shown for reference):

```python
# digigraph FastAPI middleware (NOT in digillm):
tok = set_proxy_key(request.headers.get("x-litellm-proxy-key"))
try:
    ...  # handle request
finally:
    reset_proxy_key(tok)
```

### Precedence notes (decisions)

- **No BYOK skip of LiteLLM.** When `OPENAI_API_BASE` is a **declared** LiteLLM
  proxy, house and BYOK share one HTTP client (the proxy). Prefix matching
  does not open a vendor client. The user's key is LiteLLM
  `extra_body.api_key` / `api_base`, and only catalog provider hosts are
  accepted. The leftover OpenRouter CLI rewrite is a default base, not that
  proxy. Direct OpenAI / Ollama bases are also not that proxy — BYOK must not
  put a foreign provider secret in `extra_body` destined for them. House
  `anthropic/` stays on a leftover OpenRouter default base (not
  api.anthropic.com); leftover `gemini/` / `xai/` stay vendor clients.
- **BYOK is `(api_key, base_url)` — provider-agnostic.** digigraph carried
  `(key, provider)` with an unfinished Anthropic-passthrough special-case. That
  provider coupling is intentionally **dropped**: a BYOK caller supplies the
  endpoint directly. On the proxy path the endpoint must still be a catalog
  host (`config/byok-providers.json`).
- **Response-cache + BYOK.** The SHA-256 in-process response-cache key
  intentionally omits the API key. To prevent a per-user BYOK response from
  being read from or written to the shared in-process cache, `completion`
  **skips that cache entirely while a BYOK override is active**. LiteLLM's
  proxy cache also omits `api_key` / `api_base` from its key, so BYOK requests
  additionally send `extra_body.cache = {no-cache: true, no-store: true}` —
  otherwise identical prompts from BYOK user A, BYOK user B, and a house
  caller would share one upstream response.

## Intentionally NOT carried over from `digigraph.llm`

- `from digigraph.orchestration.registry import list_tool_names` → replaced by
  the `parallel_safe_tools` parameter.
- `from digigraph.project_config import DigiProjectConfig` + `DIGI_CONFIG_PATH`
  defaulting to `"config"` → removed; mode resolution is caller-driven.
- Streaming (`_stream_completion_one_turn` and the streaming tool branches) —
  out of scope for the extracted core; the non-streaming loop is retained.
- Deployment quirks: `OLLAMA_MODEL` / `resolve_effective_model` env substitution,
  direct-Ollama `:11434` detection, and the `ollama-cloud/` prefix stripping. The
  model arg is honored as given; deployments wire model selection via
  `resolve_model` or a concrete model string.
- FastAPI `Request`-parsing override functions (`push_lite_llm_proxy_header`,
  `push_byok_header`, …) → replaced by plain contextvar setters; header parsing
  stays in the consuming service.

## Tracing

`@traceable("completion")` is imported from `digitrace.trace` inside a
`try/except ImportError` that falls back to a no-op decorator. digillm therefore
has **no hard dependency** on digitrace; install `digillm[trace]` (or have
digitrace on the path) plus `LANGSMITH_API_KEY` to enable spans.

## Environment variables

| Var | Used by | Purpose |
|-----|---------|---------|
| `OPENAI_API_KEY` / `OPENAI_API_BASE` | default client | Endpoint + key for non-prefixed models (LiteLLM / Ollama / OpenRouter / OpenAI). LiteLLM pass-through only when the base is a declared trusted proxy. |
| `DIGILLM_TRUSTED_LITELLM_BASES` | default client | Comma-separated `OPENAI_API_BASE` allowlist that **replaces** the documented `:4000` defaults (`127.0.0.1`, `localhost`, `[::1]`, `litellm`, `host.docker.internal`). Unset → those defaults. |
| `LITELLM_PROXY_API_KEY` | default client | Proxy bearer key (below per-request override, above `OPENAI_API_KEY`). When neither this nor `OPENAI_API_KEY` is set, a **declared trusted LiteLLM base** (`OPENAI_API_BASE` on the allowlist) gets the dev sentinel `sk-no-key-required` so the documented no-key loopback stack works; a direct/vendor base still raises `RuntimeError` (#3788 / #3939). |
| `XAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY` | provider clients | Keys for the corresponding `provider/` prefixes. |
| `DIGILLM_REQUEST_TIMEOUT_SECONDS` | all clients | Read/write/pool timeout per HTTP attempt (default 600, = the OpenAI SDK default). Read once at import. |
| `DIGILLM_CONNECT_TIMEOUT_SECONDS` | all clients | Connect timeout (default 5, = the OpenAI SDK default). Separate from the above so a wider read timeout cannot silently widen connect. |
| `DIGI_LLM_CACHE_TTL_SECONDS` | response cache | Response-cache TTL (default 3600). |
| `DIGI_TOOL_MESSAGE_MAX_CHARS` | tool loop | Cap on tool-result text injected into the next turn (default 12000). |
| `DIGILLM_EMPTY_RETRY_MAX` / `DIGILLM_EMPTY_RETRY_BACKOFF` | `completion` | Empty-response self-heal: retry count (default 4, raised in #814) + backoff seconds (default 5.0). `DIGILLM_EMPTY_RETRY_DELAY` is a back-compat alias for `..._BACKOFF`. |
| `DIGILLM_EGRESS_DIGEST_KEY` | `egress_record` | HMAC pepper over the canonical outbound **messages**, minimum `MIN_DIGEST_KEY_LENGTH` (32) characters. Unset or shorter → `digest_algorithm: "absent"`, `payload_digest: null`. **No unkeyed fallback.** Secret, per environment, must not be co-located with the ledger — see [Egress record](#egress-record-gdpr-what-left-the-process). |
| `DIGILLM_EGRESS_LOG_PATH` | `egress_record` | JSONL sink path. Unset, empty or whitespace → the checkout's `digiquant/results/egress/records.jsonl`, falling back to `$CWD/digiquant/results/egress/` when the install has no `digiquant/` or `.git` ancestor — which is the case inside the container images, where the default is lost on recreate. `off` / `none` (case-insensitive) disables the file sink; a registered observer still receives records. |

## Tests and CI

```bash
pytest digillm/tests -q          # 180 tests, offline — every provider call is monkeypatched
ruff check digillm/src digillm/tests && ruff format --check digillm/src digillm/tests
```

CI gate: `.github/workflows/test-digillm.yml`,
wired into `ci.yml` behind the `digillm` path filter in `scripts/ci_paths.yaml`.
Added in #1788 — before that this suite ran in **no** lane, and a combined
`pytest` from the repo root could not even collect it: `digillm/tests/__init__.py`
claimed the top-level `tests` package name that the repo-root `tests/` directory
already owns, so collection died with `No module named 'tests.test_digillm'` and
took `make test-unit` down with it. Do not reintroduce that file.

The suite is marked `unit` module-wide (`pytestmark = pytest.mark.unit`, the shape
`digifetch/tests` uses), so it contributes to `make test-unit`. Until #1788 it
carried no marker at all and `pytest digillm/tests -m unit` selected **zero** of
its tests. Mark new tests by leaving that module-level assignment alone rather
than decorating individually.

Two config details that are easy to get wrong here:

- The `unit` marker is registered in **`digillm/pyproject.toml`**, not only in the
  repo-root `pytest.ini`. Because this package's `pyproject.toml` carries a
  `[tool.pytest.ini_options]` section, `pytest digillm/tests` resolves rootdir to
  `digillm/` and reads *that* file as its configfile — the root `pytest.ini`'s
  `markers` never applies, and without the local registration every run prints
  `PytestUnknownMarkWarning`. (`digifetch` needs no equivalent: it has no
  `[tool.pytest.ini_options]`, so it falls through to the root config.)
- The CI lane still runs unfiltered (`pytest digillm/tests`, no `-m unit`), so a
  future test that somehow escapes the marker is still executed rather than
  silently skipped by a green lane.

## Monorepo integration (follow-ups for the integrator)

These are **outside this package** and intentionally **not** done here:

1. **Remove the `digibase` `[llm]` extra** from `digibase/pyproject.toml` — LLM
   code leaves `digibase`. (`digibase/src/digibase/llm.py` is deleted by this
   change.)
2. **Register `digillm` in the monorepo dev-install list** in the root
   `ARCHITECTURE.md` (around line 413), e.g.:

   ```bash
   pip install -e ./digibase -e ./digillm -e "./digitrace[langsmith]" \
               -e ./digikey -e "./digigraph[dev]" -e "./digiquant[dev]" \
               -e "./digisearch[dev]"
   ```
3. **Repoint client_repo** `nodes/llm.py` from `digibase.llm` to
   `digillm.structured_completion` (separate repo).
4. **digigraph migration (#12):** repoint `digigraph/llm.py` to `digillm` and
   move the `X-LiteLLM-Proxy-Key` / `X-BYOK-*` header parsing into digigraph
   middleware that calls `set_proxy_key` / `set_byok`. Not done here;
   `digigraph/llm.py` is untouched by this change.
```
