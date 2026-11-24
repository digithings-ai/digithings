# Model list and mode selection (for agents)

**Part of [digithings](../README.md) (digithings.ai).**  
**Purpose:** Central place for LLM model config used by digigraph and other components. Agents should update the model list when new Ollama Cloud (or other) models appear so model selection stays self-updating.

## Files

| File | Role |
|------|------|
| `config/litellm.yaml` | LiteLLM router: house digiquant OpenRouter slugs, OpenAI, Ollama Cloud, local Ollama. Add new entries here. |
| `config/litellm.omniroute.yaml` | Optional OmniRoute overlay — **not** loaded by default (#3413). |
| `config/model_modes.yaml` | Mode → default model and full lists for test / medium / best. Update when adding models. |
| `config/model-policy.json` | digigraph **policy**, not defaults: the model-id markers that classify a slug as a blocked frontier model, the subset cleared for `balanced`, and `fallback_model` (the mode ladder's last resort). Loaded once at import by `model_config.py` and **fail-loud** — a missing/malformed file, a blank marker, or an empty flagship set raises rather than degrading, because the failure mode is silent: no markers means *nothing* is flagship, so frontier models quietly become eligible on tiers never cleared for them. Add a frontier family's marker here, not in Python. |
| `config/byok-providers.json` | BYOK provider allowlist + each provider's `fallbackModels` (the ids the digigraph refusals quote). Mirrored into digichat; see [docs/MODEL_CATALOG.md](../docs/MODEL_CATALOG.md). |

Cheaper Inference is **not** configured by an overlay in this repo: no
`config/litellm.cheaperinference.yaml` or merge script ships here. When
`CHEAPERINFERENCE_API_KEY` is set, the stack container merges its own CI overlay
and exports the resulting LiteLLM config; see
[docs/providers/cheaperinference.md](../docs/providers/cheaperinference.md).

Per-model metadata (price, context window, modalities, tool-call / structured-output
/ reasoning / vision capability) is **not** hand-listed anywhere — it comes from
[`docs/MODEL_CATALOG.md`](../docs/MODEL_CATALOG.md), a vendored models.dev snapshot
(`config/model-catalog.json`, plus a generated TypeScript module for digichat).
Refresh it with `make model-catalog`; CI runs `make model-catalog-check` as a
drift guard. `tests/config/test_model_catalog.py` validates the ids pinned here
against it — **strictly** for `config/byok-providers.json` `fallbackModels` (they
are user-visible digichat options) and **advisorily** for the `litellm*.yaml`
routes, because models.dev is a curated database rather than a live route
registry and does not carry our `:free` / `:cloud` route spellings. Read the
"what this is **not** authoritative for" section before treating a miss as a bug
or a hit as proof a route exists.

## Module e2e alias

`config/litellm.yaml` defines **`e2e-default`** → `openai/deepseek-v4.1-flash` at
`https://opencode.ai/zen/go/v1` (OpenCode Go, the deepest request allowance on the
house subscription). End-to-end suites point at this alias so the model choice
lives in one place instead of in each suite.

- **Model:** `e2e-default` (alias) — do not name the upstream id in a suite.
- **Base URL:** `http://127.0.0.1:4000/v1` from the host; `http://litellm:4000/v1`
  from inside a container.
- **Auth:** the proxy requires a bearer key — send `LITELLM_PROXY_API_KEY` (the
  same value as `LITELLM_MASTER_KEY` in `.env`). A request without it gets 401.
- **Cap:** LiteLLM has no per-run budget concept. The route carries `rpm: 60` and
  `max_parallel_requests: 2`, and the proxy cache (ttl 3600) bounds repeats.

The credential is the existing OpenCode Go Keychain item, referenced by name —
never copied into a file. Start the stack with it exported:

```bash
export OPENCODE_GO_API_KEY="$(security find-generic-password -s digithings.go-key -a B -w)"
make up
```

The account label (`-a B`) is an example: the Go allowance is per account and per
model, so export the label your go-rotor currently routes to (`A`/`B`/`C`; A is
exhausted monthly as of 23 Nov 2026). The value never enters `.env`, a log, or
this repository. A 429 from `e2e-default` has two causes: the route's own cap
(`rpm: 60`, `max_parallel_requests: 2`) or that account's monthly model
allowance being spent. Pause and retry for the first; if it persists, swap the
export to another account. A 401 means the key is missing or wrong. Every other route is unaffected either way.

## Caching (two layers)

1. **LiteLLM proxy** — `config/litellm.yaml` sets **`litellm_settings.cache`** (default: **local** TTL cache). Optional **`litellm-cache`** Docker profile + **`REDIS_URL`** and **`cache_params.type: redis`** for Redis-backed cache across restarts/replicas. See the repo root `README.md` and `Makefile` for Docker Compose usage. **BYOK requests must not share this cache:** digillm sends `extra_body.cache = {no-cache: true, no-store: true}` on the proxy path (#3605).
2. **digigraph in-process** — Non-tool, non-streaming, non-BYOK `chat_completion` calls may hit **`DIGI_LLM_CACHE_*`** in digillm. This is **additional** to proxy caching, not a substitute. BYOK skips this layer too.

## Router fallbacks

`config/litellm.yaml` is strict routing: no `litellm_settings.fallbacks` and no
`default_fallbacks` — provider errors surface to the caller (house policy #3078:
fail fast, no fallback chains). The opt-in dev config `config/litellm.dev.yaml`
defines local-Ollama fallbacks (`ollama/deepseek-r1:14b`) for Docker Compose use.
Tuning **`num_retries`** / **`request_timeout`** lives in the same settings block.
`ollama/qwen3:8b` is banned house-wide and refused by digillm (`_BANNED_MODELS`); it
must not appear in any routing, fallback, or default.

## Modes (DIGI_LLM_MODE)

Set in `.env`:

- **`test`** (default) – Smallest/fastest models for minimal token usage (Ollama free tier).
- **`medium`** – Balanced quality/speed.
- **`best`** – Largest/best for hard tasks.

digigraph reads `DIGI_LLM_MODE` and picks the default model from `config/model_modes.yaml`. If the file is missing or the mode is unset, mode selection uses `test`, then env `OLLAMA_MODEL`, then a built-in default — that is **mode defaults only**, not a provider fallback chain. Provider errors still surface (see Router fallbacks / digillm ARCHITECTURE fail-fast).

## How agents should update the model list

1. **New model on Ollama Cloud (or another provider)**  
   - Add an entry to `config/litellm.yaml` under `model_list` (use the same pattern as existing `ollama-cloud/...` or `openai/...`).  
   - Add the same `model_name` to the appropriate list in `config/model_modes.yaml` under `test`, `medium`, or `best`.  
   - If it should be the new default for a mode, set it in `defaults` in `model_modes.yaml`.

2. **New local Ollama model**  
   - Add to `litellm.yaml` with `api_base: http://ollama:11434` (or `host.docker.internal:11434` if using host Ollama).  
   - Optionally add to `model_modes.yaml` in the right mode list.

3. **Retire or rename a model**  
   - Remove or update it in both `litellm.yaml` and `model_modes.yaml`.  
   - Ensure at least one model remains in `defaults` for each of `test`, `medium`, `best`.

4. **After editing**  
   - Restart the stack (`docker compose up -d`) so LiteLLM and digigraph reload config.  
   - No code change is required for new models; only config and (if needed) this doc.

## Grounding (tool-only web search)

Grounding is tool-only (#3859): the first-party digisearch `web_search`
tool (searxng sidecar with ddgs fallback, digifetch fetch + extract enrichment)
runs in both the digigraph `web_search` handler and the digiquant research
grounding pre-pass. There are no synthesis-model pins and no fallback: a
requested search must succeed or raise. Monitor tool error rates alongside
per-engine 403/CAPTCHA rates to see the cost win.

## Keeping model names out of code (#5029)

A model name the stack routes on belongs in a file in this directory, not in a
string literal in Python or TypeScript. `scripts/check_model_name_literals.py`
enforces that and runs in CI (`ci-docs.yml`, on every PR — it reads the whole
production tree, so it is deliberately not behind a path filter).

```
python scripts/check_model_name_literals.py
```

It catches a name two ways: by **shape** (`gpt-4o-mini`, `claude-sonnet-4-6`,
`grok-4.3`, … — so a name that has *not* reached config yet still trips it) and
by **configured id** (read from `model-policy.json`, so promoting a name into
config and then hardcoding it fails). Python is matched through `ast`, so only
real string constants count; TypeScript is matched after comments are masked, so
a commented-out example never trips it but a string literal always does.

Where names legitimately still appear in code, and why:

| Place | Why it is allowed |
|-------|-------------------|
| `packages/ui/src/components/chat/skins/**` | `@digithings-ai/ui` is a workspace package consumed as TypeScript source, so it is not *technically* prevented from reaching root `config/` — a relative import would resolve. This is a recorded judgement, not a technical wall: a chat skin *is* a provider binding, existing to present one provider's model, and it ships to consumers who never see this repo's `config/`. |
| `apps/digichat/src/lib/model-catalog.generated.ts` | Generated output — and the file must say so on its first line, so a hand-written file cannot claim the exemption by filename alone. |
| `apps/digichat/reference/**` | Vendored third-party templates (excluded from `tsconfig.json`, provenance in `reference/assistant-ui-templates/SOURCE.md`). |
| `scripts/check_model_name_literals.py` | This file. It holds `MODEL_ID_PATTERN`, which necessarily spells out the families it looks for. |
| Test fixtures | A test that names a model is testing that the name works. |
| `KNOWN_REMAINING` in the script | The phase-2 backlog. Entries are meant to be **deleted**, not added — each records a file and how many literals it holds, and a mismatch in either the count or the number of distinct names is reported as stale. |

That last row is the one to read twice. The allowlist records **counts**, and a
file whose count has changed is reported as stale rather than tidied away — so
the list shrinks as phase 2 lands instead of becoming a permanent exemption
wearing a comment. Adding an entry to silence a failure is how this check would
stop meaning anything; the entries are meant to be deleted.

## Future: router (Claw-style)

Goal: route by task (e.g. simple extraction → test, coding → medium, deep reasoning → best) to reduce token usage. The lists in `model_modes.yaml` under `test` / `medium` / `best` are intended for that router; the current implementation uses only the default model per mode.
