# digichat — Architecture

> **Scope:** Production Next.js 16 BFF + React 19 chat UI at `apps/digichat/`.
> Marketing parent is `apps/digithings-web` `/chat` → iframe `/embed` (not the deleted `cloudflare/website/`).

> **Release line:** the web package version is `apps/digichat/package.json`
> `version` (also `.release-please-manifest.json`), pinned at `0.1.0` until the
> public release: each cut replaces the moving `release/v0.1.0` branch and the
> moving `digichat-v0.1.0` tag, with no numbered bump (Chris, 2 Dec 2026). Each
> cut also publishes the immutable image name `v0.1.0-<short sha>`, and the
> release operator records its digest in the cut's release doc,
> `docs/release/v0.1.0.md` (created on `release/v0.1.0`); deploys pin that name
> or the digest, never the moving `v0.1.0` pointer. `v0.1.0` is the canonical
> digichat image spelling; the bare `:0.1.0` from the GHCR module publish on
> `main` is legacy for this component.
> Health and the license
> heartbeat read `DIGICHAT_VERSION` when that env is set and non-empty, otherwise
> the package version (`resolveDigichatVersion()` in
> `src/lib/license/version.ts`). The heartbeat sends that string as telemetry:
> digikey requires the key, logs it, and decides the four-state result from the
> licence row alone, so a version reset from 2.x to 0.1.0 cannot change a
> licence's state (2 Dec 2026). Container images bake the package version into
> `DIGICHAT_VERSION` and `/etc/digichat-version`. The `ChatShell` sidebar
> label is the hardcoded string `v0.1 · digithings`
> (`src/components/chat-shell.tsx:458`); it does not
> read `DIGICHAT_VERSION`. The Ink CLI is a
> **separate package** that versions on its own line —
> `@digithings-ai/digichat-cli` is **1.4.0** (`apps/digichat/cli/package.json`).
> Do not read the CLI version as the web app's. See
> [ADR-0028](../../docs/adr/0028-digichat-web-foundation-and-opencode-distribution.md)
> and [#3626](#3626).
> AG-UI is out of scope.

---

## 1. Overview

digichat is the **containerized chat product** for the digithings ecosystem: a
Next.js 16 **BFF** (the public HTTP surface) plus an optional **default UI**
(**stock** assistant-ui `Thread` — CLI flavor deferred). The browser never speaks
directly to digigraph, Foundry, or any Python service. Backends and chrome are
selected per **deployment config** (`digichat.yaml` / env overlay;
`DIGICHAT_EMBED_TENANTS` compat) with `backend.type` `digigraph` | `foundry` |
`openai-completions` | `openai-responses` | `anthropic` | `google-vertex`. See
[`docs/architecture/digichat-modular-frontend.md`](../../docs/architecture/digichat-modular-frontend.md),
[`docs/architecture/digichat-renderer-contract.md`](../../docs/architecture/digichat-renderer-contract.md),
and [ADR-0018](../../docs/adr/0018-digichat-path-routing.md).

**Turn / thread markdown export (#3465).** Shared serializer lives in `@digithings-ai/ui/digichat-ui` (`serializeAssistantMarkdown` / `serializeThreadMarkdown` / `copyMarkdownWithFallback`). `ChatPanel` and embed session both use it — clipboard first, embed falls back to `.md` download (never a silent no-op). Citations prefer `source-*` parts (`citationHits` from `@digithings-ai/ui/digichat-ui`).

**Last-turn regen + edit (#3466 / #3475).** Digigraph and Foundry surfaces expose **regen** on the last settled assistant and **edit** on the last user turn. Clients send `X-Digi-Turn-Mode: send | regenerate | edit_last_user` and optional `X-Digi-Run-Id` on `POST /api/chat`. Digigraph replays the **full workflow** on the same session from the truncated client transcript (tools re-run; digistore may accumulate — not “as if it never happened”). Foundry mutates conversation items (delete trailing assistant / user+assistant, then `responses.create` with no new input) via `@azure/ai-projects` OpenAI client; without an item API the BFF returns **501 `not_supported`**. Concurrent runs on the same session → **409 `run_in_progress`**; duplicate run ids → **409 `run_id_replay`**. Edit that shortens a persisted thread must set `allowTruncate: true` on the next PUT. `X-Digi-Force-Tool` is send-only.

### Capability matrix

| Capability | Status |
|---|---|
| React 19 streaming chat (`useChat` + assistant-ui, AI SDK v7) | Built |
| Auth.js v5 — generic OIDC provider | Built |
| Auth.js v5 — dev password provider (`DIGICHAT_DEV_AUTH`) | Built |
| digikey JWT exchange (`bff_session` + `api_key` grants) | Built |
| Machine API key auth (`digi_live_…`, hashed in Postgres) | Built |
| Conversation persistence — localStorage (always on) | Built |
| Conversation persistence — Postgres (optional) | Built |
| Standard UI stream parts (tool / source / reasoning / `data-status`) | Built |
| Default UI: assistant-ui Thread skins (registry + official clones) | Built (2.0) |
| Deployment config (Zod YAML + env overlay + tenants compat) | Built (2.0) |
| Granular deploy knobs (disclosure / language / models / `cli.enabled`) | Built (2.0) |
| digichat Ink CLI (`apps/digichat/cli`, separate from Next bundle) | Built (2.0) |
| Local baseline preview (`/baseline`, production chat BFF proxy) | Dev-only |
| CLI-flavored `CliThread` skin on `/embed` | Removed (stock Thread is default) |
| digigraph digithings adapter (`adapters/digithings/`) | Built |
| Foundry client adapter (`adapters/foundry/`) | Built |
| Quant comparison strip (inline `BacktestResult` parsing) | Built |
| Quant run persistence (`quant_runs` table) | Built |
| Ecosystem side panel (service URLs + health badges) | Removed (`connections-sheet.tsx` gone; no client calls `/api/ecosystem/config`) |
| Opt-in web search (tenant + user; External cites; embed session default ON) | Built |
| Auto-migration on container boot (`DIGICHAT_AUTO_MIGRATE=1`) | Built |
| Docker Compose profile (`digichat` + `digichat-db`) | Built |
| OpenClaw gateway integration | Not yet (Phase 2) |
| RAG document ingestion UI | Not yet (Phase 2) |
| Fine-grained permission admin UI | Not yet (Phase 2) |
| digibase credential brokering | Not yet (roadmap) |

---

## 2. Current Implementation State

### What is built

**React chat shell** (`src/components/chat-shell.tsx`): Client component that owns
thread state. On mount it merges `localStorage` threads with a server `GET
/api/conversations` call, **hydrates the auto-selected remote thread** via
`GET /api/conversations/[id]` before mounting the composer (when local cache is
missing or older than the server summary `updatedAt`), then renders a shadcn
Sidebar with conversation list, New chat button, title search filter, date
buckets (Today / Yesterday / Last 7 days / Older), rename/delete overflow menus, and
the main `ChatPanel`. Sidebar clicks reuse the same hydrate-before-activate path
(`openThread`). Server PUT is a full message replace — `canFlushServerMessages`
refuses to flush a remote thread that is still `hydrated: false`, and the API
returns **409 `would_truncate`** if a PUT would drop existing rows unless
`allowTruncate: true` (used by `/clear` and by last-user edit — #3466).

**Local baseline preview** (`/baseline`, `POST /api/baseline-chat`): isolated
Next.js root layout (`src/app/(baseline)/`) so **digichat `globals.css` never loads**.
Default UI is the official assistant-ui **Base** template (`chrome.skin: base`).
The 11 hosted templates are vendored under `src/components/assistant-ui/skins/`
(plus full starters in `reference/assistant-ui-templates/`) and selected with
`?skin=` on `/baseline` or `chrome.skin` in deploy YAML. The BFF proxies
`https://digithings.ai/api/chat` (Cloudflare stack; loopback + non-production
only). `/embed` stays on the digichat layout and local `POST /api/chat`.
Stock Thread copies live under `src/app/(baseline)/stock/` — do not restyle them
for digichat. The full assistant-ui elements catalog (every registry slug,
purpose, fetch command, part- vs chrome-driven attach) lives in digiweb
[`ASSISTANT_UI_ELEMENTS.md`](../../packages/ui/ASSISTANT_UI_ELEMENTS.md) — do not
duplicate that table here; copy cards into `(baseline)/stock/` only when a
deploy needs them.

**AI SDK `useChat` + assistant-ui** (`src/components/chat-panel.tsx`,
`src/components/stock/product-shell.tsx`): `@ai-sdk/react` with
`AssistantChatTransport` (`@assistant-ui/ai-sdk`) pointed at `POST /api/chat`.
Sends `X-Digichat-Session` so upstream digigraph can correlate the same
conversation across turns. **Both** `/embed` and first-party `/` render an
assistant-ui Thread via `ThreadSkinView` (11 catalog templates plus first-party
`digichat`). Deployment config drives chrome mode, **thread skin**,
feature adapters, persistence, and the tool catalog. `CliThread` was removed.
Transcript parts render via
assistant-ui `MessagePrimitive.Parts`. `ProductStockShell` mounts the tool
catalog bar; hosts arm `X-Digi-Force-Tool` /
`X-Digi-Turn-Mode` via `src/lib/pending-chat-headers.ts` (force-tool is
catalog-allowlisted on the BFF).

**Conversation persistence** (`src/lib/thread-local.ts`, `src/lib/conversations-repo.ts`):
Dual-path. `localStorage` is always written (versioned blob `{ v: 1, threads: [...] }`
under key `digichat-threads:<userId>`). When `DIGICHAT_DATABASE_URL` is set and the
tenant is provisioned, a 650 ms debounced server-save flushes via `PUT
/api/conversations/[id]`.

**Quant strip** (`src/components/quant-comparison-strip.tsx`): Recursively scans
assistant message parts for objects that look like `BacktestResult`
(`run_id` + `sharpe_ratio` or `num_trades`). Renders a compact metrics table below the
composer. No back-end call needed; parsing is client-side.

**Ecosystem endpoint overrides** (`src/app/api/ecosystem/config/route.ts`,
`src/lib/ecosystem.ts`): `GET` returns `{ effective, defaults,
hasCustomEndpoints, persistence }` and `POST` writes the overrides. The
side-sheet client that used to render color-coded health badges (emerald = ok,
amber = not ok) for digigraph / digiquant / digitrace / digisearch / database
was removed with its `src/components/connections-sheet.tsx`; **no client
component calls this route any more**, so treat it as a server-side endpoint
resolver rather than a live UI surface. Endpoint overrides are stored in an
httpOnly cookie (`digichat-endpoints`, 180-day `maxAge`).

**Auth.js OIDC** (`src/auth.ts`): Generic OIDC provider activated when
`AUTH_OIDC_ISSUER` + `AUTH_OIDC_CLIENT_ID` + `AUTH_OIDC_CLIENT_SECRET` are set.
Dev credentials provider (`DIGICHAT_DEV_AUTH=1`). Dev-only local-bootstrap provider
(`DIGICHAT_LOCAL_AUTH_KEY`). Session stored as an encrypted JWT cookie
(`AUTH_SECRET` / `NEXTAUTH_SECRET`).

**digikey machine key exchange** (`src/lib/digikey-exchange.ts`): Two exchange paths:
`bff_session` grant (BFF presents `DIGIKEY_BFF_TOKEN` on behalf of an OIDC session)
and `api_key` grant (client presents a `dgk_live_…` Bearer that the BFF exchanges at
digikey). Both return a short-lived JWT + optional `litellm_proxy_api_key`.

**Drizzle ORM** (`src/db/schema.ts`, `src/db/index.ts`): Postgres-js driver, `max: 10`
connection pool. Six tables: `tenants`, `user_tenants`, `api_keys`, `conversations`,
`conversation_messages`, `quant_runs`. Managed by three migration files in `drizzle/`.

**Design-canon theming** (`src/app/(digichat)/globals.css`, `src/app/(digichat)/layout.tsx`,
`src/components/providers.tsx` — #1403, Phase 3 utilitarian-terminal v0.1):
the app runs on the shared digithings token canon. `@digithings-ai/ui/design/tokens.css`
defines `[data-theme="dark"|"light"]` semantic tokens; `@digithings-ai/ui/styles/web-theme.css`
is the single Tailwind `@theme inline` bridge for token-named utilities;
digichat's `globals.css` derives the shadcn variable set from those tokens under
`:root[data-theme]` scopes (`--background: var(--bg)`, `--border: var(--hair)`,
`--destructive: var(--danger)`, …). **Loud CTA fill** is ink/paper
(`--primary: var(--ink)` / `--primary-foreground: var(--bg)`); rose livery
(`.accent-digichat` / `--accent-digichat`) is **accent only** — `--ring`,
`--chart-1`, `--sidebar-primary`, live dots, transcript markers — never the
default button fill. Local `@theme` `--radius-*` pins to `0` (true circles
keep `rounded-full`). Type is Geist Mono for claim, body, and chrome
(`--font-sans`/`--font-display`/`--font-family` remap to `--font-geist-mono`).
`<html>` sets `data-theme={theme}` from deployment `chrome.theme` via
`deployChromeTheme()` in `src/app/(digichat)/layout.tsx` (dark is only the
fallback when the deployment is missing or not `light`) and the matching
`.dark` or `.light` class. The shared
`themeInitScript` re-points both pre-paint (`dt-theme` localStorage key, shared
with the marketing sites) and a `MutationObserver` (`ThemeClassSync` in
`providers.tsx`) mirrors every later `[data-theme]` flip onto the `.dark`/`.light`
classes for the Tailwind `dark:` variant. The old `@digithings-ai/ui/digichat-ui`
`tokens-shadcn-bridge.css` (shadcn vars → token names, the reverse direction) was
deleted in WS5 (export + file removed — it was imported nowhere); `/embed` sets
`[data-theme]` on the root from the effective
theme (URL `?theme=`, parent `digichat:theme` postMessage, or tenant `theme` —
its own iframe document) and per-tenant accent hexes still override at the
wrapper. Because the shared `ThemeProvider` (in `providers.tsx`, which wraps
`/embed` too via the root layout) keeps a `prefers-color-scheme` listener that
rewrites `[data-theme]` to the OS scheme whenever there is no `dt-theme` key —
always true for an anonymous embed visitor — `/embed` re-asserts the effective
theme with a `MutationObserver` on `html[data-theme]` (guarded write, so the
observer never loops), so a mid-session OS light↔dark flip can't silently
override a parent- or tenant-forced theme (#1434). Composer send (imported
`.dc-send` plus the authenticated ↵ kbd) is overridden locally to an ink/paper
rect because `@digithings-ai/ui/digichat-ui` session.css still ships an 8px
accent-tinted pill.

**Shared controls layer** (`src/components/ui/*` — #1419, wave-3 re-point,
wave-4 cleanup): the directory now holds exactly **four** thin adapters over
the canonical kit (`@digithings-ai/ui/ui`) — `button.tsx` and `card.tsx` pin
`dress="chat"` over the kit (the kit's wave-3 `dress` axis emits the
`ctl-*-chat` classes), `collapsible.tsx` re-exports the kit `Collapsible`
bare, and `dropdown-menu.tsx` re-exports the `DropdownMenu` family bare (the
shared default skin is digichat's dress). There are **no** local
`badge` / `input` / `label` / `sheet` / `tooltip` wrappers — those files were
deleted in wave 4. App call sites for the parts that remain import
`@digithings-ai/ui/ui` directly (`Input` and `Label` in `chat-shell.tsx`,
`byok-cli-flow.tsx`, and `embed-composer-menu.tsx`; `TooltipProvider` in
`src/components/providers.tsx`). They do **not** import `@/components/ui/<x>`.
The four adapters that are still local (`button`, `card`, `collapsible`,
`dropdown-menu`) are the ones whose call sites stay on `@/components/ui/<x>`.
There are also no local `scroll-area` / `separator` / `sidebar` / `skeleton` /
`textarea` files. `globals.css` imports
`@digithings-ai/ui/styles/controls-core.css` + `controls-overlay.css` before
the digichat-ui sheets and `@source`s the shared controls directory
(load-bearing — the behavioral controls carry token-backed utilities).
Full swap/kept ledger, cascade contract, and
browser-QA deltas: [`CONTROLS.md`](CONTROLS.md).

**Source file reference table**

| File | Purpose |
|---|---|
| `src/app/(digichat)/page.tsx` | Server component: bare `/` renders the product chat (`resolveRouteMode` defaults to `product`; the three-surface menu is `?mode=menu`). `?mode=product` follows deployment `chrome.mode`, `auth`, and `persistence`: `chrome.mode: embed` (unless a layout skin owns the page) redirects to `/embed`; an anonymous app renders `HomeStockClient`; `ChatShell` only for a session, `persistence: server`, and a non-framed mode. `?mode=embed` renders `EmbedRouteShell`. `?mode=catalog` renders `BaselineClient` (production → `notFound`). `/baseline` is a separate route with the same client; it does not redirect |
| `src/app/(digichat)/layout.tsx` | Root layout with `Providers` (session, tooltips) |
| `src/app/api/chat/route.ts` | Primary BFF chat endpoint |
| `src/app/api/v1/chat/route.ts` | Machine-client alias — re-exports the chat route |
| `src/app/api/conversations/route.ts` | List + create conversations |
| `src/app/api/conversations/[id]/route.ts` | Get + update + delete a conversation |
| `src/app/api/conversations/[id]/quant-runs/route.ts` | List + insert quant runs |
| `src/app/api/ecosystem/config/route.ts` | Read / write ecosystem endpoint cookie (server-side; no client caller) |
| `src/app/api/health/route.ts` | Readiness probe for all services |
| `src/app/api/auth/[...nextauth]/route.ts` | Auth.js handler |
| `src/app/actions/local-bootstrap.ts` | Server action: dev auto-sign-in |
| `src/auth.ts` | Auth.js config (providers, JWT/session callbacks) |
| `src/db/schema.ts` | Drizzle schema — all tables |
| `src/db/index.ts` | Singleton Postgres client + `getDb()` |
| `src/lib/digigraph.ts` | `createdigigraphClient`, model name helpers |
| `src/lib/digigraph-messages.ts` | Content coercion for digigraph OpenAI body |
| `src/lib/digigraph-upstream.ts` | `resolvedigigraphUpstreamAuth` — JWT resolution |
| `src/lib/digikey-exchange.ts` | digikey token exchange (both grant types) |
| `src/lib/adapters/digithings/stream.ts` | digigraph SSE → standard UI chunks (`ui-stream-parts.ts`) |
| `src/lib/ui-stream-parts.ts` | ActivitySpan → tool / source / reasoning / `data-status` |
| `src/lib/adapters/digithings/activity/` | digivault / digisearch activity mappers (digigraph tools) |
| `src/lib/adapters/foundry/stream.ts` | Azure Foundry → AI SDK UI message stream |
| `src/lib/adapters/shared/messages.ts` | Shared helpers (e.g. `lastUserMessageText`) |
| `src/lib/embed-gate-provider.ts` | Consume per-tenant embed chat access tokens |
| `src/lib/chat-activity.ts` | Activity allowlist, detail gate, projector |
| `src/lib/page-context-sanitize.ts` | Structural DOM allowlist for embed page-context HTML (#3602) |
| `src/lib/embed-page-context-messages.ts` | `digichat:page-context` postMessage schema, caps, receiver sanitize |
| `src/lib/conversations-repo.ts` | Drizzle query helpers (conversations + quant runs) |
| `src/lib/thread-local.ts` | localStorage read/write/merge |
| `src/lib/ecosystem.ts` | Endpoint resolution + SSRF guard |
| `src/lib/capabilities.ts` | `DIGICHAT_ENABLED_SERVICES` parsing |
| `src/lib/request-auth.ts` | `requiredigichatAuth` shared auth helper |
| `src/lib/tenant.ts` | OIDC subject → tenant slug lookup |
| `src/lib/api-key.ts` | Machine key validation (env bootstrap + bcrypt Postgres) |
| `src/lib/migrate.ts` | Programmatic Drizzle migration runner |
| `src/instrumentation.ts` | Next.js instrumentation hook: production `DIGICHAT_DEV_AUTH` assertion + `DIGICHAT_AUTO_MIGRATE=1` + license verify/heartbeat startup |
| `src/app/healthz/route.ts` | Auth-exempt liveness probe (`GET /healthz`) |
| `src/lib/license/state.ts` | Customer-license verify + revoke latch (`globalThis`, fail-open) |
| `src/lib/license/heartbeat.ts` | 24h license heartbeat sender (Bearer raw JWT, fail-open backoff) |
| `src/lib/license/version.ts` | Shared version resolver (health + heartbeat) |
| `src/components/chat-shell.tsx` | Sidebar + thread state manager |
| `src/components/chat-panel.tsx` | `useChat` + message list + composer |
| `src/components/quant-comparison-strip.tsx` | Backtest metrics table |
| `src/components/providers.tsx` | Client providers wrapper |
| `src/components/local-bootstrap-gate.tsx` | Dev auto-sign-in gate |

---

## 3. API Surface

All route handlers live under `src/app/api/`. Authentication is required on every
endpoint except `GET /api/health` (unauthenticated status probe) and
`GET /healthz` (auth-exempt liveness probe, always `{"ok": true}`).

### Chat

**`POST /api/chat`** (also aliased at `POST /api/v1/chat`):
- Auth: Auth.js session cookie or `Authorization: Bearer <machine-key>`.
- Request body: `{ messages: UIMessage[] }` (AI SDK UI message format). **Full conversation history after the intended truncation** — every prior user+assistant turn still on the client must be posted; the BFF forwards the entire array to digigraph (trace stream and `streamText` paths). Foundry `send` sends only the latest user text because Azure holds server-side conversation state; Foundry `regenerate` / `edit_last_user` mutate items then create a response without re-appending user text (#3475).
- Notable request headers: `X-Digichat-Session` / `X-Session-Id` (stable UUID for upstream tracing), `X-Request-ID` (propagated to digigraph), `X-Digi-Turn-Mode` (`send` default | `regenerate` | `edit_last_user`), `X-Digi-Run-Id` (optional idempotency), `X-External-Conversation` (Foundry), `X-Digichat-Trace: 0` (opt out of trace stream), `X-Embed-Chat-Token` (optional per-tenant trial-gate token).
- Response: Server-Sent Events (AI SDK UI message stream) — text deltas plus standard tool / `source-*` / reasoning / `data-status` parts (`x-vercel-ai-ui-message-stream: v1`). Mutation errors: `400 invalid_turn_mode`, `409 run_in_progress` / `run_id_replay`, Foundry `501 not_supported` when item delete/create is unavailable.
- The route resolves upstream auth, builds a `createdigigraphClient`, then either (a) calls `createdigigraphTraceStreamResponse` for the trace path (passes `req.signal` so Stop aborts the digigraph fetch) or (b) calls `streamText` with `smoothStream` for the legacy path.
- `maxDuration = 120` (Vercel/Next.js edge timeout).
- **Rate limiting (two layers):** every request hits a shared per-`{tenantSlug}:{ownerUserSub}` sliding-window check (`checkBffRateLimit`, `DIGICHAT_CHAT_RATE_LIMIT_MAX`/`_WINDOW_MS`, default 30/min). Unauthenticated `/embed` requests all resolve to the *same* `ownerUserSub` (`embed:anonymous`, see below), so they'd share one bucket — a per-IP check (`checkEmbedIpRateLimit`, `DIGICHAT_EMBED_IP_RATE_LIMIT_MAX`/`_WINDOW_MS`, default 10/min) runs first for that case, so one visitor can't exhaust the shared quota for everyone (#1251). **Invariant:** the per-IP default must stay below the shared default, or the shared bucket's ceiling binds first and the per-IP layer becomes a no-op (caught in review on the first cut of #1251, which shipped 60 against a shared default of 30 — see the regression test in `embed-ip-rate-limit.test.ts`). The production entrypoint always strips an inbound `x-digichat-peer-ip` and stamps the real socket peer, plus a process stamp, before Next sees the request. Guardrail and premium keys (`clientIpForRateLimit`) read that header only when the stamp matches. An unstamped copy is `unknown`, including when `DIGICHAT_TRUSTED_PROXIES` is set, so a caller rotating the header does not open buckets. When the allowlist is set, a stamped trusted peer may supply `cf-connecting-ip` (preferred; Cloudflare overwrites it) or an XFF chain walked from the right past trusted hops, and every value goes through `parseIp`. A stamped peer outside the allowlist is the key and the visitor headers are ignored. When the allowlist is unset, a stamped socket that is the client is the guardrail key, and a stamped shared ingress (`cf-connecting-ip` names a different address) is `unknown` for guardrails. The embed limiter and the trial quota do not use the socket while the allowlist is unset. They follow develop: the raw trimmed `cf-connecting-ip`, then the raw trimmed first `X-Forwarded-For` hop, else `unknown`. A value that is not an IP stays that key. A header-less request is `unknown` on develop too: the embed limiter collapses those visitors onto `embed_ip:unknown`, and the trial quota skips `unknown` so it does not count them together. Those visitor headers never decide a guardrail or premium budget. Startup logs a warning until `DIGICHAT_TRUSTED_PROXIES` is set to the ingress peer the entrypoint logs on the first request. This repo does not contain that address. Do not use Cloudflare's published edge ranges. This mirrors digigraph's allowlist policy while accounting for Next.js Route Handlers' lack of socket access; rate-limit IPs remain non-identity signals.
- **Per-tenant trial gate:** a `trial_form` tenant may set `gate.consumeUrl` to an operator-controlled HTTPS endpoint. When `X-Embed-Chat-Token` is present, the BFF sends `{ "token": "..." }` to that endpoint before applying the fallback per-IP turn quota. A 2xx response consumes the turn and any 4xx response denies it (`402 trial_gate`). A 5xx, a timeout or a transport failure is reported as a third verdict, **unavailable**: the visitor is still admitted, so a quota-provider outage does not disable chat, but the entitlement is unverified and is bounded server-side to the trial cap (100 turns per known IP per 24h) instead of being granted outright — an outage used to skip the per-IP budget entirely and hand out unbounded free turns (REF-4543). The degraded path is logged (`[trial-gate] tenant quota service unavailable…`). The bound needs a resolvable client IP: a request whose IP cannot be resolved (`unknown`) skips the quota and is admitted uncounted, as before. The token is never logged or forwarded to a chat backend. **No client-asserted unlock (REF-4525):** the route used to raise this IP's cap when the caller sent the client-asserted unlock header, and the browser counter sent it; that header is gone from the route and from the client producer, because a value the browser can set is not an entitlement. Relief comes only from the server's own verdicts — the tenant's quota service, an allowlisted monitor, or the degraded bound above — and a forged header now changes nothing.
- **Trial-gate postMessage namespace:** the embed posts `<namespace>:gated` to the embedding page and accepts `<namespace>:unlocked` from it, both origin-checked with no `targetOrigin: "*"`. The namespace is deployment config (`gate.trialGateNamespace`, lowercase, no colon) so a public build carries no client's brand; it defaults to `digichat`. A deployment whose site listens for its own name sets it there — a mismatch is silent, because the iframe posts and the parent page never listens, so the only symptom is a gate control that does nothing.
- **Who opens the form:** the gate opens the embedding page's form as soon as the free turns are spent, including a reload that restores the gate at mount (`restoredGate` is part of `trialLocked`, which guards the post). The notice stays under the host's dialog when its close control dismisses it, and chat stays stopped until the form is submitted and the embed gets `<namespace>:unlocked`. The notice is two lines — "You&rsquo;ve reached your 3 free questions." and "Fill out the form to continue chatting." — with one action: "Fill out the form" posts the gate again (`reopenTrialForm` clears the payload dedupe and bumps the nonce). Chris dropped the trial link from the notice in his later copy correction; there is no second action. `gate.fullTrialUrl` is still accepted in tenant config (HTTPS-only, no default, no client URL in this repository) because deployed tenant secrets already carry it, but the embed no longer reads it. The short form is never called "the trial"; "the trial form" and "Retry" are gone. A gate the server reports for a turn of this session posts on its own.
- **Internal monitor identity (REF-613):** an internal monitor can be exempt from the `trial_form` free-turn cap by presenting `X-Embed-Monitor-Token`, matched against a comma-separated allowlist in `DIGICHAT_MONITOR_TOKENS` (`embed-monitor-token.ts`, constant-time, entries under 32 chars ignored). This exists because an hourly answer-integrity check had no sanctioned path past the per-IP cap: it burned the 3-turn budget in its first hour and then returned `402 trial_gate` on every run, which reads as a client-side closed trial rather than our own gate. The compared value is a server-side secret and is deliberately **not** `X-Embed-Token`, which is a Stripe-style publishable key rendered into the embedding page on purpose (REF-619) — a bypass keyed on it would be a public bypass. **Scope:** the free-turn cap only. It does not authenticate the caller; the caller must still resolve a tenant context and pass the rate-limit layers. The `requiredPlanTier` proof check runs earlier and is unaffected. The one check it does skip is the tenant's own `gate.consumeUrl` turn accounting, and only for a caller that presents the monitor header *without* an `X-Embed-Chat-Token` (the consume call is gated on that token, `route.ts`). **Fails open:** when the allowlist is unset the gate behaves exactly as before, so a missing deploy secret never becomes a reason to stop serving visitors. The gate itself remains best-effort anti-abuse, not an authorization boundary.
- **Anonymous `/embed` requests** (`resolveEmbedChatTenant` in `embed-chat-tenant.ts`) resolve to `{ tenantSlug: "embed", ownerUserSub: "embed:anonymous" }` only when **no** `DIGICHAT_EMBED_TENANTS` are configured and `DIGICHAT_LEGACY_EMBED_ENABLED=1` (or deprecated `DIGICHAT_EMBED_ENABLED=1`, or a valid legacy `X-Embed-Token` matching `DIGICHAT_EMBED_TOKEN`). Registered tenants resolve via `DIGICHAT_EMBED_TENANTS` (their own token, or a first-party host **with a first-party browser-attested origin**). A configured tenant registry turns the legacy flag off and refuses unregistered hosts. Otherwise 503. This path never touches `conversations-repo` — no server-side persistence call exists in this route for any caller (persistence, when it happens, is client-initiated via the separate `/api/conversations` endpoints below, which require a real session).

- **Foundry trial continuity**. For a trial POST, the BFF records the Foundry-created
  conversation ID before sending it to the client. A follow-up may reuse it only
  for the same deployment, project, trial agent and visitor. Anonymous visitors
  use an HttpOnly session cookie. Malformed IDs return 400, and unknown or
  mismatched IDs return 403. The registry is bounded and process-local. If a
  restart, replica change or eviction removes the binding, start a new chat
  with `/new` or `/clear`. Trial turns send an explicit reply-language
  directive to Foundry, including when the visitor switches back to English.

### Conversations

**`GET /api/conversations`** — returns `{ serverPersistence: boolean, conversations: [{ id, title, updatedAt }] }`. When no DB is configured, returns `serverPersistence: false` with an empty list.

**`POST /api/conversations`** — body `{ id?: string, title?: string }`. Returns `{ id }` with 201. The optional client `id` allows the UI to pre-mint a UUID so it matches the `threadId` used in `useChat`.

**`GET /api/conversations/[id]`** — returns `{ id, title, messages: UIMessage[] }`.

**Export** — `/export` (palette pane, or the settings list) offers `Markdown (.md)` and `HTML (.html)` and saves the whole conversation; the assistant message menu's `Export ▸` offers the same two formats for that message only. `/export html` in the open thread downloads the whole thread as one file, `<deployment>-<YYYY-MM-DD-HHMM>-<slug>.html`. The message menu's HTML (.html) uses the same snapshot for that answer only (the question names the file), scoped from the menu trigger, which is resolved before the menu closes. A duplicate message id earlier in the page is not the one that is saved. The file drops the menu's page lock. If that message cannot be resolved, it shows an error and does not save the thread. Any other `/export` format shows an unsupported-format error. It is the active thread only (theme copied from the page, work chain, tool calls, sources), not the memory sidebar or any other thread. Ancestors are attribute-only wrappers so `[data-stock-product]` hide rules still match, and nodes the live page has computed as `display: none` or `visibility: hidden` are left out (a closed disclosure panel stays). A missing thread root shows an error instead of saving a file. A `<meta http-equiv=refresh>` is removed wherever it sits. CSS, fonts, and same-origin images are inlined. A `<` in the CSS is escaped, and the file's first head element is a strict CSP. The composer and send controls are removed. Disclosures stay collapsible via `<details>`. Redaction runs on the DOM's text and attribute values (never on serialized HTML, so it cannot break the markup): token shapes, embed and invite keys, auth headers, cookies and sessions, DSN passwords, a `session` JSON key, `Signature` query values, and bare 48-hex invite keys, including values in URLs. Tool JSON is parsed and redacted by key (`password`, `*_secret`, `*token`, `api_key`, `session`, …). A block whose secret spans several inline elements is flattened to plain text; other blocks keep their formatting. Redaction is pattern-based: a secret with no known shape or label can still get through. The time in the file name is UTC and the slug is the latest question. The filename reads the deployment slug from the open page. The file does not keep `data-deployment` or any other deployment or tenant attribute. The file opens from `file://`. Every markdown export, conversation or message, runs the same string redactor before the file is saved. There is no server route: the file is the live DOM, not a transcript rebuilt from stored messages.

**`PUT /api/conversations/[id]`** — body `{ title?: string, messages: UIMessage[] }`. Full replace of stored messages (delete + re-insert). Returns 204.

**`DELETE /api/conversations/[id]`** — returns 204.

**`GET /api/conversations/[id]/quant-runs`** — returns `{ runs: QuantRunRow[] }`.

**`POST /api/conversations/[id]/quant-runs`** — body `{ label?, strategyName, symbols, strategyParams?, backtestResult }`. Returns `{ id }` with 201.

### Ecosystem

**`GET /api/ecosystem/config`** — Auth.js session required. Returns `{ effective, defaults, hasCustomEndpoints, persistence: { serverDatabaseConfigured } }`.

**`POST /api/ecosystem/config`** — body: endpoint URLs object or `{ reset: true }`. Validates URLs through `isAllowedServiceUrl`, writes an httpOnly cookie, returns `{ ok, effective }`.

### Health

**`GET /api/health`** — unauthenticated. Probes `{base}/health` for all enabled services (4 s AbortController timeout per service). Probes Postgres with `SELECT 1`. Returns `{ ok, checks, version, license_status, license_detail? }`. `version` is `DIGICHAT_VERSION` when set and non-empty; otherwise `apps/digichat/package.json` `version` (Cloudflare Container and GHCR images also bake that value into `/etc/digichat-version` and `ENV DIGICHAT_VERSION`). HTTP 200 when healthy, 503 when any required service is unreachable. `license_status` is always present (`unlicensed` | `valid` | `expired` | `revoked`); `license_detail` is a short reason enum. The license state never feeds the `ok` computation, so a revoked/expired license cannot crash-loop the container — turn-serving probes read `license_status` instead.

**`GET /healthz`** — auth-exempt liveness probe (stack convention: root `AGENTS.md` § Liveness vs status). Always answers `{"ok": true}` with HTTP 200 in every license state; it never consults license state. Load balancers and orchestrator restart policy key on this route.

### Auth

**`GET /api/auth/[...nextauth]`** and **`POST /api/auth/[...nextauth]`** — standard Auth.js handlers. OIDC callback, credentials sign-in, session refresh, sign-out.

### Streaming behavior

The `/api/chat` route does not use WebSockets. All streaming is HTTP/1.1
`Transfer-Encoding: chunked` SSE (Server-Sent Events) surfaced as a ReadableStream.
digigraph sends OpenAI-compatible SSE (`data: {...}`). The BFF either pipes through AI
SDK's `streamText` (legacy path) or manually iterates the SSE stream in
`iterateOpenAiSse` and re-emits as AI SDK UI message stream parts (trace path). There
is no back-pressure mechanism on the BFF-to-digigraph leg beyond the native Node.js
stream backpressure; see Section 7.

---

## 4. Data Model

### Drizzle schema (`src/db/schema.ts`)

**`tenants`** — `id` (UUID PK), `slug` (unique text), `name`, `created_at`. Root
multi-tenancy unit. Provisioned manually or via `npm run db:seed`.

**`user_tenants`** — `id`, `provider_account_id` (OIDC `sub`), `tenant_id` (FK →
`tenants`), `created_at`. Unique index on `(provider_account_id, tenant_id)`.
Maps OIDC subjects to tenants. Currently requires manual SQL insert or a future admin
UI.

**`api_keys`** — `id`, `tenant_id` (FK), `key_hash` (bcrypt), `key_prefix` (first 20
chars, used for cheap prefix lookup), `label`, `created_at`. Machine API keys.
Created via `npm run db:create-key -- <slug> <label>`.

**`conversations`** — `id` (UUID, client-mintable), `tenant_id` (FK), `owner_user_sub`
(OIDC sub or `machine:<slug>`), `title`, `created_at`, `updated_at`. Index on
`(tenant_id, owner_user_sub, updated_at)` for paginated listing.

**`conversation_messages`** — `id`, `conversation_id` (FK, CASCADE delete), `sequence`
(int, 0-based), `payload` (JSONB, full AI SDK `UIMessage`), `created_at`. Unique index
on `(conversation_id, sequence)`. The full `PUT /api/conversations/[id]` replaces the
entire message set (delete all + re-insert by sequence index). No incremental append.

**`quant_runs`** — `id`, `conversation_id` (FK, CASCADE delete), `label`, `strategy_name`,
`symbols` (JSONB `string[]`), `strategy_params` (JSONB, nullable),
`backtest_result` (JSONB), `created_at`. Index on `(conversation_id, created_at)`.

### AI SDK message format

Messages conform to AI SDK v7 `UIMessage`: `{ id: string, role: "user"|"assistant",
parts: UIPart[] }`. Parts include `TextUIPart`, `ReasoningUIPart`, tool UI parts
(`tool-{name}`), `source-url` / `source-document`, and unbranded `data-status`.
1.4 `data-digichatActivity` is **read** only to hydrate old transcripts; 2.0
does not emit it. Messages are stored verbatim as JSONB in
`conversation_messages.payload`.

### BacktestResult parsing

The quant strip client-scans assistant message parts recursively for objects containing
`run_id` plus at least one of `sharpe_ratio` or `num_trades`. Fields read:
`run_id`, `strategy_name`, `sharpe_ratio`, `total_return_pct`, `max_drawdown_pct`,
`num_trades`. This scan is opportunistic and schema-free, which makes it resilient to
digiquant payload evolution but also silently ignores malformed results.

### digikey exchange response

`POST /v1/oauth/token` at digikey returns `{ access_token, litellm_proxy_api_key? }`.
The `litellm_proxy_api_key` is forwarded to digigraph as `X-LiteLLM-Proxy-Key` when
present, allowing LiteLLM to route models per-tenant.

### Document identity (REF-4591)

A Sources row is a document, and the same document can reach the UI through
more than one surface (a web URL and a vault path) and more than one tool
(digisearch, digivault_get_note). A row is therefore identified by a SET of
identity keys, and two rows are the same document when their key sets
intersect. The contract lives in `src/lib/document-identity.ts`.

- `doc:<handle>` — the source's own per-document handle, carried on the
  document as `docId`. It outranks the path because it is the only key every
  surface of one document shares.
- `path:<path>` — a real LOCATION. A path that merely repeats the title is a
  LABEL (a producer substitutes the title for the path when the source has no
  usable path), so it identifies nothing.
- `title:<title>|kind:<web|document>` — the last resort, for a document with
  neither a handle nor a location.

**Why a set, and not one key.** A path names a location, not a document: one
document has several locations, and one location can be reported under several
handles. A single key therefore merges too little or too much. With a set, the
same document arriving under two paths merges on its handle, while two
documents that merely share a title do not merge at all — the title is never a
key while a handle or a location exists.

**The handle is a token, not an id.** The activity payload is client facing, so
the document id itself must not reach the browser. The adapter derives
`doc-<16 hex>` from the source's per-document id (`doc_id`, or the `source_id`
without its chunk rank) and the sanitizer only forwards a value that has the
shape of a token. A DOI is deliberately not used: a DOI names a work, and one
work can carry several documents.

**The limit.** A document that arrives with neither a handle nor a location can
only be identified by its title and its rendered kind, so two such documents
with the same title remain one row. Recognising one document across two
surfaces needs the handle; the path alone cannot do it.

---

## 5. Internal Architecture

### Next.js App Router structure

```
src/app/
  layout.tsx            # Root layout (Providers, Geist Mono)
  page.tsx              # Product chat at `/`; `?mode=` selects the surface; follows chrome.mode, auth, persistence
  login/                # No standalone login route ships
  api/
    auth/[...nextauth]/ # Auth.js handlers
    chat/               # BFF chat endpoint
    v1/chat/            # Machine-client alias
    conversations/      # CRUD + quant-runs
    ecosystem/config/   # Endpoint cookie management
    health/             # Readiness probe
src/components/         # Client and server components
src/lib/                # Server-side utility modules
src/db/                 # Drizzle client + schema
src/auth.ts             # Auth.js configuration
src/instrumentation.ts  # Auto-migrate hook
```

The root `page.tsx` is a **React Server Component**. Bare `/` renders the product
chat: `resolveRouteMode` (`route-mode.ts`) maps only the literal `?mode=embed`,
`?mode=catalog` and `?mode=menu` onto other surfaces, and everything else — missing,
empty, unknown, or repeated (`string[]`) — falls back to `product`, so a stray query
parameter can never replace the chat with a picker. The menu (`?mode=menu`) is the
brand + product/embed/catalog card picker, zero JS, and is a development tool rather
than a landing page. The product surface follows deployment `chrome.mode`, `auth`, and
`persistence`. `chrome.mode: embed`
redirects to `/embed` unless a layout skin owns the page. An anonymous app renders
`HomeStockClient`. A session with `persistence: server` and a non-framed mode renders
`ChatShell`; any other session branch renders `HomeStockClient`. `DIGICHAT_REQUIRE_ROOT_AUTH`
is forwarded by the workers but has no reader in the app — it does not choose
either branch. There is no standalone `/login` page; a session must
come from an OIDC callback, a machine key, or the dev-only local-bootstrap credentials
provider. `?mode=embed` replays the tenant iframe surface (same `EmbedRouteShell` as
`/embed`, which keeps serving directly: production splits `/` (Pages) from `/embed*`
(Container), so redirecting it would strand tenant iframes on Pages). `?mode=catalog`
renders `BaselineClient` (production → `notFound`). `/baseline` is a separate route
that also renders `BaselineClient`; it does not redirect to `/?mode=catalog`.
`ChatShell` is a `"use client"` component that owns all thread state as React state;
the server renders nothing but the initial HTML shell for it.

### BFF pattern (route handlers)

Route handlers run on the Node.js runtime (not Edge). They are the sole callers of
digigraph, digikey, and digisearch. The browser has no direct path to the Python
services. This is enforced by network topology (Python services bind to container-
internal names or loopback) and by the BFF design itself: the upstream bearer token is
never sent to the client.

### AI SDK streaming pipeline

```
Browser (useChat)
  │  POST /api/chat  {messages, X-Digichat-Session}
  ▼
BFF route handler
  ├─ Auth: session cookie OR machine key bcrypt check
  ├─ Tenant resolution (user_tenants lookup or env fallback)
  ├─ Upstream auth: digikey bff_session | api_key exchange | static key
  │
  ├─ Trace path (default, DIGICHAT_TRACE_UI != "0")
  │   ├─ POST {base}/v1/chat/completions  (raw fetch, no AI SDK client)
  │   ├─ iterateOpenAiSse: parse SSE frames
  │   │   ├─ delta.content  → text-delta parts
  │   │   └─ delta.digigraph_trace → standard UI parts (typed mapper)
  │   └─ createUIMessageStreamResponse → SSE to browser
  │
  └─ Legacy path (DIGICHAT_TRACE_UI=0 or X-Digichat-Trace: 0)
      ├─ createdigigraphClient → AI SDK OpenAI provider
      ├─ streamText + smoothStream(chunking: "word")
      └─ toUIMessageStreamResponse → SSE to browser
```

### Auth.js session flow

1. User visits `/` and gets the product chat. `?mode=product` is the same surface and
   follows
   deployment `chrome.mode`, `auth`, and `persistence`. `chrome.mode: embed` (unless a
   layout skin owns the page) redirects to `/embed`, where tenant `gateMode` applies —
   digithings dogfood uses `ungated`. `DIGICHAT_REQUIRE_ROOT_AUTH` does not gate this
   route.
2. When `auth` is `session`, the server component calls `auth()` — reads and decrypts
   the session JWT from the httpOnly `__Secure-authjs.session-token` cookie.
3. That session branch with no session → `redirect("/embed")` (no standalone `/login`
   page ships). Anonymous `auth` does not redirect; an anonymous app renders
   `HomeStockClient`. `ChatShell` is only the session + server-persistence + non-framed
   branch.
4. A session is established via `POST /api/auth/callback/credentials` (dev-only
   providers) or an OIDC redirect (production), not through a digichat-hosted page.
5. Auth.js writes an encrypted session JWT cookie. `jwt` callback copies `user.id` →
   `token.sub`. `session` callback copies `token.sub` → `session.user.id`.
6. On subsequent requests, `auth()` decrypts the cookie and returns the session. No
   database session store — stateless JWT only.

### digikey JWT exchange flow

On every `/api/chat` call:
1. If the incoming request carries `Authorization: Bearer dgk_live_…`, the BFF calls
   `POST {DIGIKEY_URL}/v1/oauth/token` with `grant_type=api_key` and the raw key.
   digikey validates and returns a short-lived JWT.
2. Otherwise, if `DIGIKEY_URL` and `DIGIKEY_BFF_TOKEN` are set, the BFF calls
   `POST {DIGIKEY_URL}/v1/oauth/token` with `grant_type=bff_session`, the BFF token,
   tenant slug, and OIDC subject. digikey returns a short-lived JWT scoped to that
   tenant+subject. When that exchange fails, the answer names which failure it was
   — a refused token, a digikey with no `bff_session` grant, or an unreachable
   digikey — see "Cold digikey vs a rejected token" below.
3. Fallback: `DIGIGRAPH_UPSTREAM_API_KEY` static bearer (bootstrap only).
4. The resulting JWT is forwarded as `Authorization: Bearer <JWT>` to digigraph,
   along with `X-digichat-Tenant`, `X-Digi-Caller: digichat`, `X-Session-Id`,
   `X-Request-ID`, and optionally `X-LiteLLM-Proxy-Key`.

A new JWT is exchanged on **every** chat request. There is no client-side caching of
the upstream JWT; this is safe but adds one HTTP round-trip latency to every message
send (see Section 8).

### digikey BFF session exchange: retry schedule and budget (REF-4588)

`exchangeDigikeyBffSession` (`src/lib/digikey-exchange.ts`) retries the
`bff_session` exchange, because digikey runs in a sleep-on-idle container: the
first call after idle can 5xx or time out for ~50s while it boots. The schedule
is 7 attempts with backoff `[0, 2s, 4s, 8s, 12s, 15s, 15s]`, a 30s per-attempt
abort cap, and transient = `5xx | 429 | 408`; any other status fails fast
after one attempt. The abort cap is a cap, not a fixed window: an attempt gets
`min(30s, budget left)`, so a late attempt in a mixed failure pattern can get
less.

The budget of one call is an **overall** budget of **100,000 ms (~1.7 min)**:
`DIGIKEY_BFF_RETRY_BUDGET_MS` bounds the whole retry loop, not each attempt. The
loop is abandoned once that much wall clock has passed, and no attempt starts
after the budget is spent. A bad digikey therefore costs two different amounts,
depending on how it fails:

- **digikey answers fast with 5xx** (it is up, the request is not): the whole
  schedule runs and the call gives up after **56,000 ms** of backoff — 7
  attempts.
- **digikey never answers**: every attempt burns its abort cap, so **3
  attempts** burn 96s of the budget (30s abort, 2s backoff, 30s abort, 4s
  backoff, 30s abort). The fourth iteration sleeps the remaining 4s and then
  breaks before it starts a fetch, because no budget is left for it. The call
  fails at exactly the 100,000 ms budget.

Before that overall budget existed (the "~100s budget" comment, #5950) the same
schedule could hold a request for **266,000 ms** (56s of backoff plus 7 × 30s
of abort cap) — more than twice the budget the comment claimed. The number
is exported and pinned by a test instead of being asserted in a comment.

- **Keep the schedule, do not shorten it.** It encodes digikey's measured ~50s
  container boot. Shortening it changes how long a down digikey holds a chat
  request, which is a request-owner decision, not a test leaf's. This change
  makes that cost visible and pinned instead of silently changing it.
- **The budget is an exported constant, not prose — and it is a cap, not a
  derivation.** `DIGIKEY_BFF_RETRY_BUDGET_MS` = 100,000 is an independent cap on
  the loop, *not* the sum of the schedule (that sum is 266,000, and the loop
  stops long before it). It is exported so this note and the test pin the same
  number; the schedule is pinned separately, by
  `DIGIKEY_BFF_RETRY_DELAYS_MS` and `DIGIKEY_BFF_ATTEMPT_TIMEOUT_MS`.
- **The per-attempt abort timer is released on every path** (`clearTimeout` in a
  `finally`). An attempt that rejected used to leave its abort timer pending
  after the exchange had already given up.
- **Only `5xx`, `429` and `408` retry.** A 4xx is digikey's decision (bad
  token, unknown tenant); retrying it only holds the chat request longer for the
  same answer.
- **What a caller sees.** The chat upstream-auth path
  (`src/lib/digigraph-upstream.ts`) calls this before digigraph. A down digikey
  holds the chat request for up to the whole budget (~100s) and then raises
  `DigigraphUpstreamUnavailableError` (cold/unreachable); a refused token fails
  fast, after one attempt, and raises `DigigraphUpstreamAuthError` (refused) —
  see "Cold digikey vs a rejected token" below.
- **What the budget does and does not bound.** The per-attempt abort timer
  covers the request up to the response headers: the timer is released when
  the headers arrive, so a response that then stalls its body is **not**
  bounded by this budget. That limit is unchanged here — whether to hold the
  abort across the body read is a request-owner decision.
- **How it sits against the route budget.** The exchange budget and digigraph's
  own upstream-boot retry (a separate ~250s budget, see "Upstream 503s retry on
  two budgets" in this section) run in sequence, so together they can hold a
  chat request for ~350s against the chat route's own `maxDuration = 300`
  (`src/app/api/chat/route.ts`). The exchange no longer eats the route budget
  on its own, but the two budgets together still exceed it; tightening either
  one is a request-owner decision.

### Cold digikey vs a rejected token (REF-4424)

The exchange returns a **discriminated outcome**, not one `null`:

| outcome | when | error raised | answer on the wire |
|---|---|---|---|
| `ok` | digikey issued a token | — | the request continues |
| `rejected` | digikey answered and refused: a non-transient status (401/403/400/422), a 200 with no usable `access_token`, or a 200 with a body that is not a token payload | `DigigraphUpstreamAuthError` | chat route: `502 {"error":"upstream_auth",…}` — "digikey rejected the bff_session exchange (answered 401). Check DIGIKEY_BFF_TOKEN and digikey configuration." · decision route: `401 {"error":"upstream_auth_failed",…}` |
| `not_configured` | digikey answered that its own side has no `bff_session` grant: `503 {"detail":"bff_session grant not configured (DIGIKEY_BFF_TOKEN)"}` | `DigigraphUpstreamAuthError` | same as `rejected` — the copy on the digichat side is not the one that is wrong, so the message says "digikey has no DIGIKEY_BFF_TOKEN configured (the bff_session grant is not set on the digikey side). Check the digikey side, not only the digichat copy." |
| `unreachable` | digikey never answered usefully: every attempt errored or timed out, or the retries were used up on transient statuses (7 attempts over ~56 s, or the 100 s budget) | `DigigraphUpstreamUnavailableError` | chat route and decision route: `503 {"error":"upstream_unavailable",…}` with `Retry-After: 5` — "digikey did not answer the bff_session exchange — it is cold or unreachable (last answer: 503). This is not a DIGIKEY_BFF_TOKEN problem; retry in a few seconds." |

Before this, every failure returned `null` and every one surfaced as `502
upstream_auth` with the message "digikey bff_session exchange failed (check
DIGIKEY_BFF_TOKEN and digikey configuration)." A cold digikey therefore read as
a token problem, and a genuine one-sided rotation read as a cold dependency.
The failures need different answers — a rejected token is a configuration
problem an operator must fix, a cold digikey clears on a retry — so they are
separate statuses and separate messages now.

`not_configured` is a third case, not a flavour of `rejected`: digikey answers
`503` for it, the same status a waking stack container answers with, so the
body is read to tell the two apart. It is permanent: no retry and no wait
installs the missing secret, and the secret that is missing is the one on the
digikey side.

Where the distinction lands:

- The chat route (`src/app/api/chat/route.ts`) answers
  `DigigraphUpstreamUnavailableError` with `503` and
  `Retry-After: DIGIKEY_UNAVAILABLE_RETRY_AFTER_SECONDS` (5 s).
- The decision route (`src/app/api/chat/approve/route.ts`) answers it the same
  way, so a cold digikey is never reported as `401 upstream_auth_failed`.
- The chat route releases the run lock with `forgetRunId` on this path: the
  request failed before it produced a turn, and the client replays the same
  `X-Digi-Run-Id` when it obeys the `Retry-After`, so the run id must not
  refuse that retry with `409 run_id_replay`.
- The browser retry path (`src/lib/warmup-gate.ts`) lists
  `upstream_unavailable` as transient, so the cold case keeps the client-side
  retry it had while the answer was `upstream_auth`.
- The embed error surface (`src/lib/embed-chat-error.ts`) lists
  `upstream_unavailable` as an upstream failure, so it is shown as an
  infrastructure problem and not as a BYOK prompt.

The `Retry-After` value matches the stack Worker’s own
`CONTAINER_RETRY_AFTER_SECONDS` and the digichat Worker’s
`RETRY_AFTER_SECONDS`: one cold-start window for the whole chain.

Coverage: `src/lib/digikey-exchange.test.ts` drives a transient status, each
arm of the transient set, a 4xx, a 200 without a token, a 200 with a body that
is not JSON, a 503 that says the grant is not configured, a 503 that is a
booting container, a thrown attempt and an abort, and pins the attempt count,
the timer cleanup, the schedule and the stated budget.
`src/lib/warmup-gate.test.ts` pins that both the cold body and the refused
body are retried on the client.

### Drizzle migration approach

Three SQL migration files in `drizzle/`:
- `0000_init.sql` — `tenants`, `user_tenants`, `api_keys`
- `0001_conversations.sql` — `conversations`, `conversation_messages`
- `0002_quant_runs.sql` — `quant_runs`

`runMigrate()` in `src/lib/migrate.ts` opens a single-connection Postgres client,
calls `drizzle-orm migrate()`, then closes. It is called from
`src/instrumentation.ts` when `DIGICHAT_AUTO_MIGRATE=1` and `NEXT_RUNTIME=nodejs`
(i.e., on the first server startup, not on edge routes).

### localStorage vs Postgres persistence dual-path

`saveLocalThreads` is called on every state mutation (new thread, message commit, rename,
delete). It is synchronous and writes the full thread list to `localStorage` on every
call, which becomes a concern for large conversation histories (see Section 8).

When Postgres is available, `flushServerSave` is debounced at 650 ms after the last
mutation. It first creates the conversation row if `remote: false`, then issues a `PUT`
with the full message array. This is a full-replace strategy — not an append — so it
re-sends the entire conversation on every flush. For long threads this may be
non-trivial in payload size.

This entire dual-path is inapplicable to the anonymous `/embed` surface: `src/app/(digichat)/embed/page.tsx`
calls only `useChat` against `POST /api/chat` — it never imports `saveLocalThreads`,
`flushServerSave`, or anything from `conversations-repo`. Even if it did, every
`/api/conversations*` route calls `requiredigichatAuth()` first, which 401s a bare
anonymous request before any read/write — so no Postgres row can be created for
`ownerUserSub: "embed:anonymous"` (verified by inspection for #1251, not assumed).

### Embed tenant registry & backends

`DIGICHAT_EMBED_TENANTS` (JSON, keyed by hostname) declares embed tenants:
per-host `slug`, `backend` (`digigraph` | `foundry` + https `projectEndpoint` +
`agentName`; digigraph may optionally set `digisearchIndex` / `vaultPathPrefix`
for per-tenant corpus isolation — forwarded as `X-Digi-Corpus-Index` /
`X-Digi-Vault-Prefix` on `/api/chat`), `gateMode` (`turn_limited` | `ungated` |
`trial_form` | `invite`), `theme`
(`dark` | `light`), optional `accent` hex pair, `activityDetail`
(`off` | `labels` | `full`), optional UI flags `showByok` / `showStatusBar` / `showContextMeter`
(`showContextMeter` gates the composer bar through `contextMeterEnabled`: on for
the house slugs unless explicitly false, off for every other host. The live house
publishes no models, so this release shows no house bar. Digigraph reporting the
served model is a 2.6.8 follow-up and is not in this change. An empty list sends
no `X-Digi-Model`. A non-house slug that sets the flag is still refused) /
`layout` (`page` | `embed`) — independent of `gateMode` (never derive
`showByok = !ungated`), optional `llmAccess`
(`free_then_byok` | `byok_only` | `backend_only` | `operator`) for LLM spend
policy (digithings.ai = `free_then_byok` + `showByok: true`; foundry/tenant-agent =
`backend_only` + BYOK off), `attribution` flag (default on; `false` hides the credit), `loading` (boot cover:
`banner` default, `brand`, `none`, …; config-only), `aliases`, and a required `token`.

The `digiquant.io` dashboard tenant is `ungated` + `llmAccess: operator` with
no `gate` block, `showByok: true`, and `requiredPlanTier: desk` (#3662 / #3664,
the maintainer lock: no free-3 quota on the dashboard popup). Desk+ chat is never
turn-capped and the trial quota is never consulted for this host; baseline
entitlement is enforced dashboard-side (upgrade CTA panel, no iframe, no turns
burned). Pinned by `isDigiquantDashboardTenantConfig` in
`src/lib/embed-tenants.ts` — a different bot from the `digithings.ai` marketing
tenant, never conflated.

YAML `gate.requiredPlanTier` and JSON `requiredPlanTier` both round-trip
through `embedTenantToDeployment` / `deploymentToEmbedTenant`. The field is
server-only — `toDigichatClientConfig` / `toEmbedClientConfig` never project it.

**Plan proof (claims-backed, #3664):** when `requiredPlanTier` is set,
`POST /api/chat` accepts only (1) `X-Embed-Plan-Proof` verified with
`DIGICHAT_PLAN_PROOF_SECRET`, or (2) an authenticated digichat session with
`app_metadata.plan_tier` ≥ required. Mint path: embed calls
`POST /api/plan-proof` with dashboard Supabase `Authorization: Bearer` + embed
token; digichat verifies the access token against
`DIGICHAT_DASHBOARD_SUPABASE_URL` / anon key, reads claims `plan_tier`, then
falls back to the effective tier from the `my_access` RPC
(`max(plan_tier, plan_floor)`) before minting — so a desk-floor invitee whose
claims say free still gets a Desk proof. Free, brief, and FX Hub-only product
grantees (the FX Hub invite path) without a desk floor receive
`403 plan_tier_required`, so an `fx_hub` grant can never mint a chat-eligible
proof on its own (#4305). Client-asserted `X-Embed-Plan-Tier` /
`?plan_tier=` are never trusted (see `src/lib/plan-proof.ts` and
`src/app/api/plan-proof/route.ts`).

On structured `free_quota_exceeded` / clear rate-limit errors, embed tenants with
`llmAccess: free_then_byok` stop the turn and open the in-chat BYOK sequence
(even when `gateMode` is `ungated` — see `shouldSuggestByokOnEmbedError`). After
the visitor activates a validated key, the failed turn is retried with existing
`X-BYOK-*` headers. BYOK providers listed in the UI: OpenAI, OpenRouter,
Anthropic, Gemini, x.ai (model required for all non-OpenAI providers).
Provider list is defined by `../../config/byok-providers.json`.

A non-2xx digigraph reply is **not** relayed to an embed visitor: the body is
logged server-side and the stream fails the turn with a generic "unavailable
right now" `error` part — not an assistant `text-delta` — so the runtime marks
the message errored and the error UI + Retry renders (`MessageError`). The copy
is generic because a 500 body can hold stack traces, internal hostnames and
prompt echoes. A 2xx SSE stream that ends having produced no answer text and no
activity/tool part (an effectively empty reply, including a bare or
`[DONE]`-only body) and a refused cross-origin credential redirect
(`CredentialRedirectError`) take the same error path. A tool-only or
reasoning-only reply counts as produced and is not misclassified.
The one exception is a refusal the visitor can act on — `relayableUpstreamCode`
in `lib/adapters/digithings/stream.ts` passes through the *code* alone, and only
for codes in `BYOK_MODEL_REMEDIABLE_CODES`, so the BYOK sequence opens instead
of the turn dead-ending. The upstream `message` is never relayed on that path:
digigraph's text for `byok_default_model_provider_mismatch` reflects the
caller's own `X-BYOK-Provider` header back at them. A digigraph 429 is the
second exception (#4777): the adapter relays code `rate_limit_exceeded` with
server-composed copy `Rate limit reached, retry in N seconds.` (N from the
`Retry-After` header; `Rate limit reached, please try again shortly.` when the
header is absent), so the visitor sees when to retry instead of the generic
unavailable-message. The message is composed server-side — only the parsed
integer crosses the trust boundary — never relayed from the upstream body, and
the branch is status-gated (never body-parsed) so a bare proxy 429 takes the
same path.

Upstream 503s retry on two budgets (#4753). A 503 carrying the stack worker's
`container_booting` code (JSON body + `Retry-After` header) means the container
is still waking: the BFF extends the retry budget to ~250s (elapsed + attempt
caps), honoring the server-sent `Retry-After` exactly (clamped to 1–30s, zero
floored) and falling back to exponential backoff with jitter otherwise. While
those boot-retries are in flight the stream carries a `data-connection`
`warming_up` part (same `digigraph-connection` id as `connecting`/`connected`)
so the thread shows a warming-up indicator instead of ending in the
unavailable-message. Every other 503 — real outage, digigraph overload, or a
pre-`container_booting` plain-text worker body — keeps the ~15s budget (4
attempts, fixed 2s/5s/8s delays, `Retry-After` ignored) and the
unavailable-message + Retry path. The chat route's `maxDuration` (300s) must
outlive the boot budget or a slow cold boot is cut off mid-retry.

### BYOK (bring-your-own-key) — session-only, inline terminal flow

Visitor API keys are **session memory only** (`useBYOKKey` React state). The
key itself is never written to `localStorage`, `sessionStorage`, cookies, or
Postgres — the only thing that persists across sessions is the non-secret
`digichat_byok_pref` cookie (`readByokPrefCookie`/`writeByokPrefCookie` in
`use-byok-key.ts`), which holds just `{provider, model}` so a returning
visitor's picker opens pre-selected instead of always defaulting to
OpenRouter. `useBYOKKey()` restores that pair into its `provider`/`model`
state on mount, always with `isSet: false` (no key ever ships with it), and
`clearKey()` deletes the cookie outright rather than rewriting it — clearing
a key does not silently reset the remembered provider to OpenRouter. This
cookie is a known no-op on `/embed`'s cross-site iframe surface when the
visitor's browser blocks or partitions third-party cookies (Safari/Firefox by
default, Chrome without CHIPS) — the picker just falls back to its default
there, nothing breaks. Legacy durable keys (`byok_api_key` / `byok_provider` /
`byok_model`) are purged on hook mount. A page refresh always clears the live
key.

`ByokCliFlow` (`src/components/byok-cli-flow.tsx`) takes `active` (a
currently-live, validated key — gates the "done" step and "BYOK active" text)
and, separately, optional `initialProvider`/`initialModel` (just seeds the
picker's starting selection, e.g. from the cookie above, without implying a
live key). ChatShell / ChatPanel / PaywallCard still mount that terminal flow.
The public embed `/provider` path uses `EmbedComposerMenu` (provider list →
token field → model when required) and the same `validateBYOKKey` /
`pingByokKey` / `useBYOKKey` contract.

#### The composer provider chip names the backend that serves the chat

The digichat composer footer carries a provider chip: a backend indicator
sitting next to the model chip. It follows the same two rules the model chip
already follows, one for the model chip and one for this one.

- **The chip appears when the host names a backend, and it is a button only
  where BYOK is on the table.** The gate is the label, not BYOK:
  `packages/ui/src/components/chat/skins/digichat-composer-toolbar.tsx`
  sets `showProvider = providerLabel.length > 0`, so a host that names no
  backend shows no chip at all. The tenant's `showByok` gate flag — the
  one that decides whether the `/byok` slash command is offered
  (`src/lib/product-slash-commands.ts`; the command itself is defined in
  `packages/ui/src/digichat-ui/slash-commands.ts`) — decides only what the
  chip is: where BYOK is on the table the chip is a button that opens the
  provider menu, and where it is not the same label renders as a static
  span, so a surface that does not offer BYOK still shows the house
  backend chip.
- **The label is derived from the backend that actually serves the chat.**
  The host names it: `EmbedChatPrefsApi.providerLabel` carries one of
  three kinds of value — a provider id (`openrouter`) while the session
  carries an own key, a routing id (the house backend id,
  `cheaperinference`), or a display name (`Azure AI Foundry`, for a tenant
  on `backendType` `foundry`, added in #6073). The field keeps its name:
  the value range is wider than the name suggests, and a rename is not
  wanted (`src/lib/provider-label.ts` — `backendLabel()` and
  `HOUSE_BACKEND_ID`). Absent means unknown, and an unknown backend
  renders no chip rather than a wrong one.

`packages/ui` cannot import app code, so the package holds **no provider
vocabulary**: it renders the label it is handed, and the app owns the
names. The static surfaces (home, baseline, devkit) have no BYOK state of
their own — the provider menu they render cannot activate an own key — so
they name the house backend; the embed surface names its own provider while
a key is set, and names a foundry tenant's real backend (`Azure AI
Foundry`) when no key is set.

**The chip follows the label, not the BYOK gate (REF-4888).** Decision: the
chip appears when the host names a backend, and `showByok` decides only
whether that chip is a button or a static label. Reason: the toolbar
derives the chip from `providerLabel` alone
(`packages/ui/src/components/chat/skins/digichat-composer-toolbar.tsx` —
`showProvider = providerLabel.length > 0`), so a gate on `showByok` would
hide a true backend on a surface that does not offer BYOK — the same lie
the chip exists to avoid, in the other direction. The Foundry work
(#6073) made that surface real: a tenant that cannot switch its backend
still has a backend worth naming.

**The label field keeps its name (REF-4888).** Decision: `providerLabel`
keeps its name while it carries three kinds of value — a provider id, a
routing id, a display name. Reason: the field is a display string, and a
rename would change the interface contract between the app and
`packages/ui` for no behaviour change. The value range is simply wider
than the name suggests, so the doc says so instead of the field being
renamed.

**The house backend id has one home (REF-4887).** Decision: the provider menu
(`src/components/stock/embed-composer-menu.tsx`) reads the house backend id
from the same `HOUSE_BACKEND_ID` constant as the chip and the static
surfaces, and keeps no copy of its own. The menu lists the house backend as
one provider choice among the own-key ones, and both the row's id and its
label come from that constant. Reason: the id used to be written inline in
the menu, so the provider menu and the composer chip each named the house
backend from a place of their own and could drift apart — the chip would
name one backend while the menu offered another. REF-4597 introduced the
constant and made the surfaces read it, and it left that copy as "the one
to watch for drift"; REF-4887 closed it. The value did not change, so the
menu still lists the house backend under the same name.

The picker test pins the label the menu renders, so a change of the value
fails loudly. What no test could see was the drift itself: the chip read
the constant while the menu read a copy of the value as it stood that day.
The invariant is now pinned from the source: the menu's own pins in
`src/components/stock/embed-composer-menu.source.test.ts`, and the app-wide
rule in `src/lib/route-client-config.source.test.ts` — the menu names
`HOUSE_BACKEND_ID`, and among the app modules under `src` the id is written
in one place only.

UX is a stepwise terminal sequence rendered **inline in the chat transcript**
(stock BYOK / paywall surfaces, and the app shell `ChatPanel` when `/key`
opens BYOK mode):

1. Select provider (arrow keys + Enter, or click) — pre-selected from
   `initialProvider` above when set
2. Paste API key. For OpenAI, Anthropic, and Gemini this immediately fires
   `POST /api/byok/test` in the background, before any model is chosen —
   see "Key-step live model ping" below.
3. Select model from presets (or custom slug) — for OpenRouter, from a live
   catalog with tier tabs instead (see below); for OpenAI/Anthropic/Gemini,
   from the key-step ping's live `models` list once it resolves, falling
   back to presets while pending, on failure, or on an empty list.
4. `POST /api/byok/test` ping — activation is refused until `ok: true`. For
   OpenAI/Anthropic/Gemini this step is skipped: the key-step ping from
   step 2 is reused directly, so exactly one validation call happens
   across the whole flow for these three providers.
5. On success, key is held in-memory for this tab session and sent as
   `X-BYOK-Key` / `X-BYOK-Provider` / `X-BYOK-Model` on subsequent `/api/chat`
   requests only. `X-BYOK-Model` is sent whenever the user chose a model —
   every send path (`chat-panel.tsx`, `use-embed-digi-chat.ts`,
   `api/chat/route.ts`'s upstream forward, and `byok-ping.ts`) forwards a
   non-blank model unconditionally, for every provider. It used to be gated
   on `byokRequiresModel(provider)`, which dropped the model an OpenAI user
   had explicitly picked; digigraph then answered on its own tier default,
   an `openrouter/…` slug billed to the operator (#2490). `byokRequiresModel`
   governs whether a model is **mandatory**, never whether a chosen one is
   forwarded, and it is still what `api/chat/route.ts` asks before returning
   400 `byok_model_required`. It is defined once in the framework-neutral
   `src/lib/byok-providers.ts` (no `"use client"` directive, so both React
   client code and Next.js server Route Handlers can import it) and
   re-exported by `use-byok-key.ts` for its own callers. Every call site that
   asks the *mandatory* question defers to that one predicate (never a
   hand-maintained per-provider list): `byok-cli-flow.tsx` (which offers a
   blank "" model option and refuses a blank custom slug accordingly, and is
   the single flow component that `chat-panel.tsx`, `embed/embed-client.tsx`
   and `byok-settings-panel.tsx` all host), `use-byok-key.ts`'s
   `validateBYOKModel`, and `api/chat/route.ts`'s `byokNeedsModel` gate,
   which calls `byokRequiresModel(byokProvider)` directly in place of its old
   5-provider OR-chain, so a 6th `requiresModel` provider can't silently skip
   its 400 there the way `xai` once did (#2351). `api/byok/test/route.ts` also imports this module —
   `readByokProvider` replaces its old `readProvider` (which fell through to
   `"openai"` for any unrecognized value) and `byokKeyPrefixError` replaces
   its five hand-written prefix `if`-blocks. That route's own `needsModel`
   gate (which providers require `X-BYOK-Model` before the test ping runs at
   all) is deliberately its own hand-written check — `provider === "xai"`
   only (#2347) — and is **not** derived from `byokRequiresModel`. The two
   guard different things: `byokRequiresModel(provider)` governs whether a
   model is required before the real `/api/chat` request is accepted;
   `needsModel` here governs only whether the *validation ping* needs a
   model before it can run at all. They diverge on purpose — none of
   `testOpenAIKey`, `testAnthropicKey`, `testGeminiKey`, or
   `testOpenRouterKey` read their own `model` parameter, so requiring one
   before the ping just delayed a call that would have worked without it;
   only `testXaiKey` has no live-list call, so x.ai is the one provider that
   still needs a model up front. Deriving `needsModel` from
   `byokRequiresModel` instead would reintroduce the exact bug #2347 fixed —
   the two must stay independent.

For every BYOK provider, `byok-cli-flow.tsx` prefetches
`GET /api/byok/models?provider=<id>` (no key required) as soon as that provider
becomes the selected one, usually before the model step even renders. The route
has **two sources** (#4994):

- **openrouter — live.** Unchanged from before: a proxied
  `GET {OPENROUTER_API_BASE}/models`, `MAX_RESPONSE_BYTES` guards, and the
  in-process 10-minute bucket cache. OpenRouter stays live because its buckets
  derive from today's blended per-infra prices and its `:free` roster rotates.
- **every other provider — the vendored catalog.** `openai`, `anthropic`,
  `gemini`, and `xai` are served from `../../config/model-catalog.json`, normalized
  from models.dev by `scripts/refresh_model_catalog.py` and generated into
  `src/lib/model-catalog.generated.ts`. That branch performs **no fetch, no
  URL, no timeout, and no cache** — it is a module import, so the route cannot
  degrade into a fetch proxy for a provider it has no upstream for. The
  response gains `provider`, `source` (`"catalog" | "live"`), and — on the
  catalog branch only — `fetchedAt`; the live branch omits `fetchedAt` because
  its freshness is already bounded by the cache TTL.

The response body itself is unchanged (`ok`, `free`, `opensource`, `flagship`,
`all`), so existing callers keep working. `provider` is still a closed
allowlist of the five `BYOK_PROVIDER_LIST` ids — 400 `unsupported_provider`
otherwise. That guard is now doubly defensive: the catalog branch has no
upstream to proxy, and the one branch that fetches has its endpoint hardcoded,
so no attacker-chosen base URL can reach an outgoing request from here.

Once buckets land, the model step replaces the flat preset list with tier tabs
(free / opensource / flagship / all / a user-starred "custom" set held only in
component state) plus a per-entry star toggle. Precedence is explicit, highest
first: **(1)** the live OpenRouter buckets, **(2)** the key-scoped
`POST /api/byok/test` `models` array, **(3)** the catalog buckets, **(4)**
`byokModelPresets(provider)`. Membership in the catalog is *not* evidence that
a given key can reach a model, so a key-scoped list always outranks the
catalog; the catalog only fills the gap where no key-scoped list exists. Every
tiered branch also requires its selected tier to be non-empty, so picking an
empty tier falls through to presets instead of collapsing the list to just
"custom…". Any fetch failure, malformed catalog payload, or provider with
neither list falls back to the flat preset list unchanged — the tiered UI is
strictly additive and never blocks the flow.

The catalog is generated data, never hand-edited: `make model-catalog` refreshes
it from models.dev, `make model-catalog-check` is the network-free CI drift
guard, and `docs/MODEL_CATALOG.md` documents what it is **not** authoritative
for. `../../config/byok-providers.json`'s `fallbackModels` are validated against the
catalog by `tests/config/test_model_catalog.py` (strict) but are never generated
from it, so `byokModelPresets` stays the hand-mirrored last resort it has
always been.

For OpenAI, Anthropic, and Gemini, `byok-cli-flow.tsx` fires
`pingByokKey(key, provider, "", { requireModel: false })` as soon as the
key step is submitted (`submitKey`), before a model is chosen.
`requireModel: false` (an option `pingByokKey` gained for this) skips its
own client-side `validateBYOKModel` pre-check, which would otherwise
refuse to call the server at all for a model-required provider with no
model chosen yet — exactly the state at the key step for Anthropic and
Gemini. The result is cached in `keyPing` state; its `models` array
(already returned by `testOpenAIKey`/`testAnthropicKey`/`testGeminiKey`,
unused before #2347) populates the model-step picker in place of
`byokModelPresets(provider)`, falling back to the presets with no visible
error whenever the ping hasn't resolved yet, failed, or came back with an
empty list. When the visitor then picks a model, `runValidateAndActivate`
reuses `keyPing` directly instead of issuing a second
`POST /api/byok/test` — exactly one validation call happens across the
whole flow for these three providers, same as it always was for the
other providers, just moved earlier. OpenRouter's prefetch stays on the live
path, and x.ai — which has neither a key-step ping nor a live list — now fills
its picker from the catalog, falling back to the flat presets if that fetch
does not resolve.

The BFF forwards BYOK headers to digigraph for the request lifetime and never
logs or returns the raw key. `byokActivationGate` + Vitest cover the
session-only / validation-before-activate contract. `POST /api/byok/test` is
rate-limited on both the embed-IP path and the authenticated/session path
(`checkBffRateLimit`, same unconditional-on-both-paths shape as
`GET /api/byok/models`) — each call makes an outbound credentialed request to
the provider using digichat's own egress, so the authenticated path needs a
ceiling too, not just the anonymous-embed one.

**Redirect posture (#2572):** `isAllowedServiceUrl` gates only the *first* hop.
Node/undici's default `redirect: "follow"` forwards custom headers (including
`X-BYOK-Key`, `X-LiteLLM-Proxy-Key`, and the MCP token headers
`X-Digi-Mcp-Servers` / `X-Digi-Mcp-Session`) across origins while stripping only
`Authorization`. Credentialed outbound fetches therefore go through
`src/lib/fetch-guarded.ts` (`fetchGuarded`): `redirect: "manual"`, same-origin
Location hops only, refuse cross-origin redirects while credentials are present.
Credential-bearing headers are the exact names in `CREDENTIAL_HEADER_NAMES` plus
any `x-digi-mcp-*` prefix, so a future MCP token header is covered without an
edit (#3933). Wired into the digigraph trace stream (`adapters/digithings/stream.ts`), the
AI SDK / `streamText` client (`lib/digigraph.ts` custom `fetch`), and
`fetchWithTimeout` (covers `POST /api/byok/test` provider probes). Vitest
`fetch-guarded.test.ts` stands up two local origins and asserts the X-* headers
never reach the redirect target.

`../../config/byok-providers.json`'s `keyPrefix` field is read by no runtime code, and
`fallbackModels` is read only by `digigraph/src/digigraph/llm_auth.py` (whose loader
takes `id`/`baseUrl`/`requiresModel` plus the first `fallbackModels` entry, used as
the remediation example in `byok_default_model_refusal`). Each is pinned to a
different in-app copy: `keyPrefix` against `src/lib/byok-providers.ts`'s own catalog
(`BYOK_PROVIDER_LIST`, `byokRequiresModel`, `byokKeyPrefixError`, `readByokProvider`)
by two test files — `use-byok-key.catalog-parity.test.ts` (the client hook's re-exports,
plus its own `byokModelPresets`) and its sibling
`hooks/byok-providers.catalog-parity.test.ts`
(the shared module itself, which is what `api/chat/route.ts` and
`api/byok/test/route.ts` import directly) — so either copy drifting from the
catalog fails a test instead of drifting silently. `fallbackModels` has no
counterpart in `byok-providers.ts`, which carries no model list; its in-app copy is
`use-byok-key.ts`'s `byokModelPresets`, pinned by the first of those two files. That
is what keeps digigraph's refusal naming a model this UI actually offers. Since
#4994 the list also has a *second*, independent pin: every `fallbackModels`
entry must exist in the generated `../../config/model-catalog.json`
(`tests/config/test_model_catalog.py`), so a pin retired upstream fails a test
instead of sitting in the picker. That test is what surfaced the six retired
ids documented in `docs/MODEL_CATALOG.md`; each needs a LiteLLM route rename
before it can be replaced, which is why they are recorded as exemptions rather
than silently swapped. **One
surface of that drift class is still unguarded:** the same file's
`byokModelPlaceholder` is a second hardcoded switch that reproduces every
provider's `fallbackModels[0]` and renders it in its own `(e.g. …)` sentence
(`use-byok-key.ts:237`) — the same shape digigraph's refusal produces. All five
values agree with the catalog today, but nothing pins them: its only assertion is
`expect(byokModelPlaceholder("xai")).toBeTruthy()`. Pin it to the catalog the way
`byokModelPresets` is pinned rather than adding a third copy. `api/byok/test/route.ts`
also calls `readByokProvider` from that same module: an `X-BYOK-Provider`
value naming no known provider gets an explicit
`400 Unknown BYOK provider: "…"` response instead of being silently treated
as `openai`, the pre-#2351 behavior of that route's old `readProvider`.

**digithings rule:** digithings tenants use `backend.type: digigraph` only.
digivault and digisearch are digigraph tools (activity mappers under
`src/lib/adapters/digithings/activity/`), not digichat HTTP backends. Client
Azure tenants use `foundry`. Removed: `external-relay` and digichat-Node
`digivault` backends.

Parsed fail-fast in `src/lib/embed-tenants.ts`; the same registry feeds
`/api/chat` tenant resolution (`src/lib/embed-chat-tenant.ts`) and the
client-safe `GET /api/embed/tenant-config` endpoint — both runtime-only,
reading `process.env.DIGICHAT_EMBED_TENANTS` fresh per request. Adapter
layout and contract:
[`docs/architecture/digichat-modular-frontend.md`](../../docs/architecture/digichat-modular-frontend.md).

**Tenant presentation is resolved server-side, before first paint.** `/embed`
is a server component (`src/app/(digichat)/embed/page.tsx`, `dynamic = "force-dynamic"`)
that reads the iframe URL's own `?token=`/`?host=` and resolves the tenant via
`resolveEmbedClientConfigFromParams` (`src/lib/embed-client-config.ts`), then
pins `<html data-theme>` with a pre-paint inline script and seeds the client
hook through `initialTenantCfg`. This exists because the root layout's no-JS
`data-theme` is `deployChromeTheme()` (`src/app/(digichat)/layout.tsx`) — deployment
`chrome.theme`, with dark only as the fallback — and
`useEmbedTenantConfig` could previously only learn the tenant by fetching
`/api/embed/tenant-config` after mount — so a light tenant whose deployment
theme fell back to dark painted dark for a round-trip and then flipped. Measured after the change: FCP at 44 ms with
`data-theme="light"` already applied, while the config fetch only settled at
47.9 ms.

Two invariants keep it honest. The authorization rule is **identical** to the
header path (`resolveVerifiedEmbedTenant`) — a registered host alone never
unlocks a customer tenant's config, only its matching token does (#1339) — so
the earlier render discloses nothing the endpoint would not. And both paths
project through the *same* `toEmbedClientConfig`, because the client re-fetches
the endpoint after mount: any field drift between the two would repaint, which
is the flash this whole indirection removes. `token` and `backend` have no
branch in that projection and so can never reach the browser.

The `/embed` CSP frame-ancestors (`src/lib/security-headers.ts` + `src/proxy.ts`)
is set at **request time**. `next.config.ts` bakes only fail-closed
`frame-ancestors 'none'` on `/embed` so a missing proxy cannot open framing;
the Proxy overwrites `Content-Security-Policy` with the runtime allowlist from
`embedFrameAncestors()` / `embedFrameAncestorsCsp()`. That helper never reads
anything but hostnames — never the token — so it's driven by a separate,
non-secret `DIGICHAT_EMBED_HOSTS` env var (plain comma-separated hostnames),
preferred over deriving hosts from the full `DIGICHAT_EMBED_TENANTS` registry
when both are set (#1360). Wildcard tokens (`*`, `*.example.com`) are rejected;
digichat never emits `frame-ancestors *`. Loopback hostnames listed in
`DIGICHAT_EMBED_HOSTS` / the registry (`localhost`, `127.0.0.1`, `[::1]`) emit
`http://host:*` (and https equivalents) even when `NODE_ENV=production`, so a
prod-like Docker digichat can be framed by local digithings-web at
`http://127.0.0.1:3010` (#2093). `DIGICHAT_ALLOW_LOCAL_EMBED_PARENTS=1` also
adds those http wildcards when DIGICHAT_EMBED_HOSTS omits loopback. Non-loopback
customer hosts stay `https://` only.

`DIGICHAT_EMBED_TENANTS` itself stays runtime-only (a container env var, never
a build-arg) because a Docker build-arg persists in image layer history and
cloud-build logs (e.g. `az acr build`) — passing the full token-bearing
registry there would leak every tenant's token.

`foundry` tenants call Azure AI Foundry directly via
`src/lib/adapters/foundry/stream.ts` (`@azure/ai-projects` +
`DefaultAzureCredential` — the container's own managed identity, no stored
key). Conversation state lives in Foundry; the client echoes the conversation
id via `X-External-Conversation` / `data-conversation`. For ordinary
`send` turns the adapter appends last-user text. Regen/edit use conversation
item delete/create when available (#3475); otherwise the BFF returns 501.
The Foundry adapter uses cached agent metadata to request web-search sources
only when the agent declares a hosted web-search tool.

Foundry maps `azure_ai_search` calls and returned chunks into standard
tool / `source-*` / `data-status` parts. Generic MCP tools map the same way
(#3861): `mcp_call` opens the started row (args as `toolInput`), and the
completed item carries the output as `toolResult`, rendered as JSON in the
standard tool Result pane with mid-stream completion — display parity with a
directly-plugged tool, no per-tool UI. `mcp_approval_request` is unmapped by
design: trial agents auto-approve server-side. When Foundry opens a new
message or tool phase, subsequent text gets a new UI part so the final
answer follows the tool chain.

**Limits (`limits`).** The canonical gate block. Omit it and every gate is
off. Paths, the backend matrix, and the digithings.ai, tenantb, and Foundry
trial examples are in [`docs/digichat/LIMITS.md`](../../docs/digichat/LIMITS.md).
`guardrails` remains the alias of `limits.tokens.total.perMinute` and
`limits.toolCalls.perTurn`. `models.costPerWindow` is the alias of one
premium-only `limits.cost.usd` gate (`onExceed: fallback-auto`). A config
that sets both spellings of the same gate must not disagree. Minute, hour,
and day windows roll (60s, 3600s, 86400s).

**Guardrails (`guardrails`).** Optional on a deployment. Omit the block and
every guard is off. `tokensPerMinute` applies on every backend. `maxToolCallsPerTurn`
is enforced on Foundry and the AI SDK backends (openai-completions,
openai-responses, anthropic, google-vertex), where the adapter can stop the
tool loop, and upstream on digigraph (`X-Digi-Max-Tool-Calls`, one budget for
the whole turn). It is **silent** on every backend that enforces it: no
status notice is shown once the count is hit. On langgraph and ag-ui it is
notice/best-effort — they stop forwarding the next call, but the upstream
agent is not given a `tool_choice: none` follow-up. digigraph's
`round_boundary` trace calls `beforeRound` and discards the result, so the
answer band does not reach that backend mid-trace. a2a has no tool-call hook,
so config load refuses the key. The shape:

```yaml
guardrails:                      # omit the block and every guard is off
  maxToolCallsPerTurn: 20        # optional, 1–100
  answerAt: 0.7                  # optional; default 0.7 when a TPM is set
  pauseAt: 0.9                   # optional; default 0.9; must be above answerAt
  rateLimit: true                # optional; omit or true keeps the request limiter; false turns it off
  tokensPerMinute:
    deployment: 100000           # optional; match an upstream TPM
    user: 80000                  # optional; per user id, else server-derived IP
```

House (`defaults.yaml`) sets `maxToolCallsPerTurn: 20`, `answerAt: 0.7`,
`pauseAt: 0.9`, `rateLimit: true`, and a per-visitor `tokensPerMinute.user` of
80000. tenantb sets `rateLimit: false` and clears the per-visitor minute. The
tool-call cap and the answer guard stay. The Foundry trial clears the
per-visitor minute and keeps the request limiter. Its shared deployment TPM
stays unset (TODO) until the Azure number for gpt-5.6-terra in westeurope is
known. A visitor's own key (`X-BYOK-Key`) skips the per-visitor minute and the
request limiter. The deployment minute, the tool-call cap, and the answer
guard stay on for that turn.

`maxToolCallsPerTurn` caps tool calls in one user turn where the backend can
enforce it; digigraph enforces it upstream in its tool loop, and langgraph and
ag-ui are notice/best-effort. `backend.maxToolCalls` on a Foundry backend is the same setting; the
shared key wins when both are set. `tokensPerMinute.deployment` is the deployment's own limit (an Azure TPM,
for example), shared by every turn on that deployment. `tokensPerMinute.user`
is the per-person limit for a public chat. A real user id is the key.
Anonymous traffic (`embed:anonymous`) uses the server-derived client IP from
`clientIpForRateLimit`, the same address the embed per-IP limiter trusts.
`cf-connecting-ip` is a guardrail key only when `DIGICHAT_TRUSTED_PROXIES`
lists the stamped socket peer. That is the Cloudflare path: trust the
container ingress, never Cloudflare's edge ranges, then the header is the
visitor and still has to pass `parseIp`. An unstamped peer header is
`unknown`, including when the allowlist is set. With the allowlist unset, a
stamped socket that is the client is the key. A stamped shared ingress is
`unknown` for this budget, so a spoofable visitor header cannot open a
guardrail bucket. The embed limiter and the trial quota are separate while
the allowlist is unset: they follow develop (the raw trimmed
`cf-connecting-ip`, then the raw trimmed first `X-Forwarded-For` hop, else
`unknown`) and ignore the stamp. A value that is not an IP stays the key. A
header-less request is `unknown` on develop too. The embed limiter then
collapses those visitors onto `embed_ip:unknown`. The trial quota skips
`unknown` and does not count them together.
The client session header is not a key. `unknown` is not an address, so
visitors with no user id and no address share one `anonymous` bucket.

The counter is a rolling 60 seconds of reported usage, plus an estimate of the
next round (about 4 characters per token) held as a reservation so concurrent
turns on one instance share the window. A reservation that is never settled
expires after 120 seconds, and a bucket with no spend and no hold is dropped,
so an abandoned turn does not keep a key for the life of the process. Under
`answerAt` the turn proceeds.
Between the thresholds the model is asked to answer with what it already has.
At `pauseAt`, or when the next round would exceed the limit, the turn waits on
the same connection-status waiter as a mid-stream rate limit (#6110), shows
"Pausing for the token limit, resuming shortly", keeps the loading animation,
then continues the same turn. The wait stops at 90 seconds. A round larger
than the whole limit is nudged instead of failed. Crossing a limit pauses with
that notice. It does not error the turn. Tool results are clipped to the room
left in the tighter scope.

The window is per Node instance. `installGuardrailStore` is the seam for a
host that has shared storage (a Durable Object or KV on the Cloudflare
Worker). The digichat container does not hold that binding — the worker only
forwards tenant JSON — and nothing here creates one. Without a shared store,
two instances do not see each other's spend.

Foundry still does the parts only that API needs. It sends Responses
`max_tool_calls` beside `agent_reference` (that parameter covers built-in
tools; MCP calls are counted in the adapter), drops the call that would pass
the cap, aborts the in-flight response, and follows up with `tool_choice:
"none"`. A `400 Not allowed when agent is specified` falls back to a bracketed
instruction. The chat shows a status `data-notice`, not an error, and only
when a call was actually stopped.

AI SDK backends apply the same decision in `prepareStep` (`toolChoice: "none"`
once the cap is spent). Langgraph and ag-ui count tool-call starts and stop
forwarding at the cap; that is notice/best-effort, because the request was
already sent and the upstream run is not switched to a no-tool follow-up.
Digigraph's tool loop runs upstream, so the cap is enforced there, not here:
`POST /api/chat` forwards it as `X-Digi-Max-Tool-Calls`, digigraph spends that
one budget across the turn's main loop and its continuations, and digillm stops
at the cap and answers tool-free. It is **silent** — no `data-notice`, nothing
in the UI. a2a reports no tool calls, so the key is refused at config load.

defaults.yaml sets the tool-call cap to 20, the answer guard to 0.7 / 0.9,
`rateLimit: true`, and a per-visitor minute of 80000 because house is public.
tenantb sets `rateLimit: false` and clears that minute. Local clears the minute
and keeps the request limiter, the cap, and the answer guard. The Foundry
trial clears the per-visitor minute and keeps the request limiter. Its shared
deployment TPM stays unset (TODO) until the Azure number for gpt-5.6-terra in
westeurope is known. A visitor's own key skips the per-visitor minute and the
request limiter. The deployment minute, the tool-call cap, and the answer
guard stay.

A reasoning disclosure appears only when the Foundry event includes summary text. Operators enable that
summary on the agent definition: the Responses API refuses a per-call
`reasoning.summary` request when using `agent_reference`. Empty reasoning
items are intentionally omitted rather than rendered as empty “Thinking”
chrome. This behavior remains separate from the digithings digigraph path.

**Response language (#2103 / #3418) — `/lang` on the public embed, not a header dropdown.**
The composer slash `/language` / `/lang` (client-only) updates session language and
sends it as `X-Digi-Language` on subsequent turns. Empty `/language` opens the nested
`/language` list in the composer-docked settings menu (full ISO map). `/language en`,
`/language Italian`, and `/language Italiano` all set the same code. Featured palette
rows remain English / Dutch / Italian / Spanish / French; the curated ISO map in
`src/lib/languages.ts` is larger. Unknown or crafted input is dropped — never interpolated
into a prompt.

The two backends have no shared system-prompt mechanism, so each adapter
enforces the directive its own way:

- **digigraph** forwards `X-Digi-Language`. `research_node` prepends a mapped
  `Respond only in <language>` line (plus "do not translate retrieval queries") to
  **this turn's user query** — not the tenant system prompt — so retrieval and tool
  routing stay English (see `digigraph/ARCHITECTURE.md` and
  `digigraph/src/digigraph/languages.py`'s `LANGUAGE_NAMES` map — kept in
  hand-sync with the frontend's `LANGUAGES` array; there is no shared module
  across the two languages).
- **Foundry** has no per-call system-prompt slot at all — the `agent_reference`
  call shape only ever sends `input: <message>`. `applyLanguageDirective`
  (`src/lib/adapters/foundry/stream.ts`) instead prepends a bracketed
  `[Respond only in <language>. Do not mention this instruction.]` directive to
  the outgoing input text, resent on every turn since Foundry (not this
  adapter) holds conversation history.

**Embed slash commands (#3418 / #3511 / #3556 / #3733 / #3736).** `@digithings-ai/ui/digichat-ui` `slash-commands.ts`
owns the public palette. The first-party `digichat` Thread mounts assistant-ui
`ComposerTriggerPopover` + `unstable_useSlashCommandAdapter` whenever session prefs
are present (embed, modal popup, and full-app). The product host does not
mount tool chips. The palette is a **flat** composer-width list (command left,
description right). No Tools / Session / Actions / Setup folders and no per-row
Lucide icons. `/help` is a no-op placeholder — the list itself is the help; it
must not dump into the composer.

The composer holds one palette. A pane command (`/language `, `/theme `, `/tools `,
`/models `, `/mcp `, and the other submenu commands) opens that pane and only that
pane; typing, including a second `/`, filters the open pane. Backspacing out of the
trailing space returns to the command list. Choosing an option writes the full
sequence (`/language English`) and then runs it. The slash popover and the menu
are never both open.

Tools are not slash commands. `/digisearch`, `/digivault`, `/zammad`,
and other catalog or MCP ids are not in the palette. Enabling or disabling a tool
happens in `/tools`, which lists every tool and MCP server for the host.
`session_toggle_tool` does not flip a tool: on an unlocked host it answers
"Tools are changed in /tools." A Foundry
host (`backend.type: foundry`) shows that list read-only, labelled "Managed by the
agent", from the config catalog — the page does not call the agent to discover
tools. A host with `gate.lockSessionControls` (tenantb) or `tools.allowUserToggle: false`
lists the same rows but does not toggle them. `/search`, `/vault`, and `/docs` are
not public names. The BFF `X-Digi-Force-Tool` allowlist is unchanged; the palette
no longer sends it.

Web-search defaults (#3859, tool-only grounding — no synthesis-model pins):

| surface | session pref | BFF forward |
|---|---|---|
| first-party chat (authenticated, null `embedConfig`) | deployment allow; stored opt-out is cleared on load | when the browser asks AND `DIGICHAT_WEB_SEARCH=1` (deploy sets it) |
| tenant embeds with `webSearch: true` (digithings.ai, tenantb, local app/cli/modal) | on | when the browser asks AND the tenant allows |
| backend_only tenant (`webSearch: false`) | off | never |

Pref semantics: `readWebSearchPref` defaults on; embed surfaces opt out via
`/tools` or `/settings` (persisted as `"0"` in localStorage). Signed-in ChatShell
has no `/tools` pane, so it does not read that key: on load it clears
`digichat-web-search:auth` and follows the deployment allow (house:
`NEXT_PUBLIC_DIGICHAT_WEB_SEARCH=1`). Either side false — tenant gate or, on an
embed, the user pref — means the BFF does not send `X-Digi-Enable-Web-Search`,
so the turn stays corpus-only.
Disabled catalog ids travel
as `X-Digi-Disabled-Tools` (BFF allowlists, digigraph subtracts). `/mcp`, `/models`, `/effort`,
`/search-engine`, `/language`, `/provider`, and `/settings` open the same opaque composer-docked menu (`EmbedComposerMenu`);
`/mcp` starts on the operator/session MCP list (status: Active / Disabled / Needs auth).
Enter opens JSON + field editors (`/mcp new` adds a session MCP). The **id** field stays a
text input (custom ids allowed). Focus or typing opens a compact in-menu dropdown just
below the field — `absolute` under a `relative` wrap inside `.dc-composer-menu`, not a
native `<datalist>` and not viewport-`fixed`. `/mcp` edit (and the other field editors)
use `role="dialog"` so the listbox is not swallowed by `role="menu"`; the pane uses
`overflow-visible` so the panel overlays label/url/auth instead of pushing the form.
About 4–5 rows show (`max-h-40`,
`overflow-y-auto`); grouped headers (productivity / finance / social / data / infra / chat)
scroll with the rest of the curated snapshot
(`src/components/stock/embed-mcp-catalog.ts`). Empty id uses the compact filter helper;
typing filters by id/label substring. Escape closes the dropdown first, then the pane.
Picking a row (click or Enter on a highlight) autofills
`label` / `url` / `auth` (token kept unless the id changes). Custom ids still type freely;
operator rows keep id/url locked and hide the catalog. Snapshot only — no live Smithery / PulseMCP / registry
fetch, and `@assistant-ui/react-mcp` is not installed. `/tools` lists every
connected tool as On/Off. Exclusive lists (`/models`, `/effort`, `/search-engine`, `/language`,
and the `/provider` roster) mark the current choice with the same filled disc as
dropdown radio items (`CircleIcon`) — never the word “on”. Enter or click commits
the choice and closes the menu. `/models`, `/effort`, `/search-engine`,
and `/language` start on their nested lists. Keyboard: Up/Down, Enter
to toggle, enter a nested list, or commit an exclusive pick, Left/Right on `/language` to cycle the full ISO map, Escape
(the `escape` control) to go back or close.
`/models` lists the modes first — Default, Reasoning, Fast, Light, and Router when
configured — then a `/provider` tree built from the id path segments of each raw
model id (every `/`-separated segment but the last is a folder, the last is the
leaf), so ids like `deepseek/deepseek-v4.1-flash-1017` nest under `/deepseek`
and `alpha/sub/deep` nests under `/alpha` then `/sub`. Folders and leaves sort
alphabetically at every level, folders before leaves. Only the folders holding
the current model start expanded, and no row carries a description.
`/language` (alias `/lang`) plus featured English / Dutch / Italian / Spanish / French resolve
through the mirrored ISO map (codes, English labels, and autonyms). `/provider` (aliases
`/byok`, `/key`) opens the composer-docked provider list, then a token field, then a model
list when the provider requires one. PaywallCard / ChatShell still use `ByokCliFlow`.
`/sessions` is full-app only. `/help`, `/new`, `/copy`, `/export`,
`/compact`, `/undo`, `/redo` stay client-only. Reload and `/new` reset session prefs
(tools ON + English — not localStorage); catalog and auth toggles persist to
localStorage. No sign-in is required for these session prefs.

**Decision — the composer menu cursor is the current value, and it is indexed
against the rows the page renders** (#4666, #4598). The cursor marks the row
Enter commits, so a page with a single choice (`/models`, `/effort`,
`/search-engine`, `/language`, `/view`, `/thinking`, `/provider`) opens on the
value that is set, and Enter re-commits that value instead of the first row.
The index comes from the rows the page renders — `cursorOnCurrentRow` in
`embed-composer-menu.tsx` takes the first row that is both exclusive and
checked — and never from a separate order constant: the list a page shows and
the list it indexes are the same list by construction, so a rendered row can
never sit one off from the cursor. The provider roster was exactly that
off-by-one: it renders a `cheaperinference` row before the providers, so an
index into the provider *order* landed on the row before the connected one. A
page without a single current value (the root, the on/off toggles, the tool and
MCP lists) has no row to land on and starts at the top. A page with no rows at
all (`/help`, whose panel is prose and links) has no cursor to seed and no row to
commit: it renders no list and borrows no other page's rows, so Enter there
changes nothing. The seed belongs to the page, not to the moment the menu
opened: opening a sub-page from the root
re-seeds it, so `/view` lands on the current view mode even when the menu was
opened on another page. Coming back from a provider form lands on the provider
row the user opened, not on the connected one.

**View-level wording has one home (REF-4665).** Decision: the view-level **wording**
is owned by `@digithings-ai/ui/digichat-ui` `slash-commands.ts` (`VIEW_LABELS`, exported,
and re-exported from the package index). The composer menu's `/view` page reads
that shared map for the wording it prints beside each level, and the shared
package builds the palette's `/view` choice options from the same map
(`VIEW_CHOICES` on `SlashDef.choiceOptions`); the app keeps **no private copy**
of it, and the lookup has no `?? ""` fallback: a missing key is a compile
error, and an empty wording is a test failure, so neither reaches the screen
as a blank column. Reason: the shared package already owns
the public palette (the paragraph above), and a private copy is exactly what
let a rename drift. #6034 renamed compact/detailed to quiet/verbose across the
product while the composer menu's `/view` sub-page kept the retired ids, so its
Quiet and Verbose rows rendered **blank descriptions**; #6046 then corrected the
ids in that private copy, but the copy stayed, and #6079 retired the `hidden`
level while that copy still carried it and its wording drifted away from the
shared map. One copy of the map means the next rename cannot leave a surface
of the digichat client unlabelled.

The wording is the one the product prints today: `quiet` shows the titles only,
`balanced` opens the rows while they stream, `verbose` leaves everything open
(the app CHANGELOG uses these words; the `packages/ui` gallery-thread describes
the same three levels in its own words). The
shared map's terser wording from #6079 was rendered nowhere, so moving the
shipped copy into the package is not a user-visible change; the palette's
choice options, which nothing renders today, inherit it when they do.

The view-level **ids** are a set of structural twins, and they must name the
same three levels: the app contract `src/lib/view-modes.ts` (`VIEW_MODES`, plus
the retired `hidden` → `quiet`, `compact` → `quiet` and `detailed` → `verbose`
aliases folded forward on read, kept dependency-free so server config code can
use it), the palette's own `VIEW_CODES` in the same shared package, and the
prefs twin `ViewMode` / `normalizeViewPref` in `@digithings-ai/ui/chat/stock`
(`skin-types.ts`), which is what types `api.prefs.view`; the palette ids are
exported from the `@digithings-ai/ui/digichat-ui` index and the prefs twin from the
`@digithings-ai/ui/chat/stock` index, so a host can compare the twin with its
own contract — the normaliser and the alias map — instead of trusting that
they agree. The label map is keyed
by the palette's id union and the menu indexes it with the app's union, so the
two cannot diverge in TypeScript: a level added to the app without the package
stops the app from compiling, and a level added to the package without the app
is caught by `view-modes.test.ts`. Two copies of the vocabulary still live
outside this module and do not read this map — the digichat-tui client palette
and the digigraph session-prefs tool — and each carries its own wording too,
so the one home is the digichat client and this package, not the whole
product. The digichat half of the second one (the client applicator's refusal
message) now names the live levels; the digigraph server half, which owns the
tool schema and the handler, still teaches the retired ids, so the two halves
disagree: of the four ids the tool advertises, `balanced` is the only one the
client applicator accepts, and the two live levels (`quiet`, `verbose`) are
refused by the server. The model-facing `session_set_view` tool can therefore
only ever effect `balanced`. That half is the digigraph module's own contract,
and it is not fixed here.

**Operator MCP (`mcp.servers` in deploy YAML).** Each `{ id, url, label?, default?, setup?, authScheme?, allowedTools?, mutatingTools? }` is
forwarded by the BFF as `X-Digi-Mcp-Servers` (JSON `{id,url,auth?,token?,authHeader?,setup?,allowedTools?,mutatingTools?}`). `setup` is the
operator's tool-registration values (digisearch `index_name`, digivault `path_prefix`); digigraph merges it over the
model's tool args. **Operator URLs never reach the
browser** (`toDigichatClientConfig` / `toEmbedClientConfig` strip `url`/`token`/`tokenEnv`/`authHeader`/`authScheme`/`setup`/`allowedTools`/`mutatingTools`, keeping only
`id`/`label`/`default`). An operator server may set a static `token` (inline) or `tokenEnv` (resolved from the
deploy environment by `loader.ts`, inline `token` wins if both are set) plus an optional `authHeader` — the outbound
header name for that token, e.g. `X-API-Key` for MCP servers that don't speak `Authorization: Bearer` (a client's,
`#3841`). `authHeader` is operator-only: it has no counterpart on the session-overlay schema, so a client can never
set or override it — only the operator/token pairing on the same YAML row can.
**`authScheme: jwt` is the chat's own identity.** Instead of a static token the BFF mints a digikey JWT, scoped
`mcp:<server id>` (`mcp:digisearch`, `mcp:digivault`), through the existing exchange — the BFF credential (`DIGIKEY_URL` + `DIGIKEY_BFF_TOKEN`), whose token names the
turn's tenant, and `DIGICHAT_MCP_IDENTITY_KEY` (a `dgk_live_…` key) only when there is no BFF credential, because an
API-key token carries the key row's own tenant and digisearch scopes tenant indexes on that claim — and reuses it
until 60 s before `exp`, cached per scope set (`lib/mcp-edge-token.ts`). The BFF credential path sends
`requested_scopes: ["mcp:digisearch", "mcp:digivault"]`, which digikey answers from
`BFF_SESSION_GRANTABLE_SCOPES` (`digikey/src/digikey/scopes.py`): the default session scopes **plus** those two
`mcp:` scopes, and nothing else. The `mcp:` scopes are not in `DEFAULT_BFF_SESSION_SCOPES`, so a BFF session minted
without `requested_scopes` (the digigraph upstream call, `lib/digigraph-upstream.ts`) carries no edge access; the
edge mint is the only caller that opts in. The token is set as the row's `token` with
`authHeader` removed, so digigraph's default applies: `Authorization: Bearer <token>` (`mcp_client.py`,
`mcp_http_headers`). The scheme itself is never forwarded — digigraph does not know about it. Precedence is not a
fallback chain: `jwt` wins over `token`/`tokenEnv` on the same row, and a failed mint leaves the row with **no**
credential rather than the static one, so a scoped tenant never silently inherits the shared key. The Worker edge
(`apps/digithings-stack-cloudflare/src/mcp-edge-auth.ts`) verifies the signature against `DIGIKEY_JWKS_URL`, checks
`exp`/`iss`/`aud`, and requires `mcp:<server>`: a digisearch token gets 403 on digivault. Rows without `authScheme`
are the static/compose shape, unchanged.
A server row may also carry an **operator tool allowlist**: `allowedTools` (the exact remote tool names the model may
call on that server) and `mutatingTools` (the subset of those that write). Both are bounded to
`MAX_MCP_TOOL_ENTRIES` (256) entries of at most `MAX_MCP_TOOL_NAME_LENGTH` (64) characters — the same width as
digigraph's `prefixed_tool_name` truncation — with `MAX_UPSTREAM_JSON` as the backstop. The entry bound clears the widest
read-scope surface this repo ships (digiquant's `scope="read"` server, 113 tools) because a bound below it would reject a
correct config and take the whole `X-Digi-Mcp-Servers` header down with it. The two limits are independent, and the byte cap
is the one that binds first at the top of the range: the real 113-name row is about 6 KB, but a maximal row (256 names at 64
characters, both lists) is about 34 KB against a 16 KB cap — legal by both bounds here, refused by the header guard. Either
overshoot drops the whole header unlogged, so a row that disappears is a config to look at, not a server to debug. Semantics: **deny-by-default**
(absent and `[]` both mean zero tools, and neither is forwarded), **exact match only** (no globs; digigraph compares
the remote name literally, so a glob could only ever never match), and an over-budget list is dropped whole rather
than truncated, because a partial allowlist denies tools while still looking configured. `allowedTools`/`mutatingTools`
are **operator-only** exactly like `authHeader`: they have no counterpart on the session-overlay schema, so a client
can neither set nor override them, and the overlay merge copies them from the operator row only. The bounds live in
`mcp-servers.ts` and are imported by `schema.ts` so the zod bound and the header guard cannot disagree — a
disagreement would silently drop the whole header, which is the failure mode `REF-284` removes. `.strict()` still
holds, so a misspelled `allowdTools` fails the parse rather than becoming a no-op allowlist.
**digigraph does not enforce these keys yet** — see `REF-284` leaf 284.1. Until that lands they are
accepted by this app, forwarded on the header, and then **silently ignored** in digigraph: `parse_mcp_servers_json`
rebuilds each row from scratch (`id`/`url` plus auth and `setup` only) and drops unknown keys, and `context.py`
constructs `McpServerRef` field-by-field, so `extra="forbid"` never sees them. Two consequences worth being explicit
about: configuring the field today grants no protection, and a server row that *omits* it keeps **full** tool access
rather than dropping to zero. Absence is deny-by-default from leaf 284.1 onward, not before — do not read the
digichat-side semantics below as a live gate today.
The `DIGICHAT_EMBED_TENANTS` env registry accepts the same operator-only fields on a tenant's
`mcp.servers` entry (`token`/`tokenEnv`/`authHeader`/`authScheme`), merged through the same loader and stripped
by the same browser projections. `/tools` lists every
connected catalog + MCP tool. Where the host allows it, each row is On/Off.
A Foundry host shows the same rows on and locked: the agent owns them, so each row reads On
and does not toggle. A catalog tool may carry `group`, which files it under a sub-header in
the tree. A locked
host (`lockSessionControls`) lists them and does not toggle. `/mcp` lists MCP
servers with status Active / Disabled / Needs auth; Enter opens the session JSON and field
editors when the host allows editing (including bearer paste). When `auth` is `oauth` and the token is empty, **Authenticate**
opens a popup → `POST /api/mcp/oauth/start` (PKCE, SSRF via `isAllowedMcpServerUrl`) → AS →
`GET /api/mcp/oauth/callback` which `postMessage`s the token into `mcpCustom`. Start uses
the operator YAML URL when the id matches; a client `url` is accepted only when
`mcp.allowUserServers` is true and the URL is `https` plus the SSRF allowlist.
`/mcp new`
adds a session MCP (id, url, auth, extra fields) for this tab. Client-supplied
`X-Digi-Mcp-Servers` is ignored. Session overlay travels on `X-Digi-Mcp-Session`
(`{id,url?,auth,token?}[]`): operator id+token attach to the YAML URL; session URLs are merged
only when `mcp.allowUserServers` is true (`https://` + SSRF + count/size caps; operator YAML
may still use `http` for docker DNS). Session URLs never echo
back in the client config projection. `@assistant-ui/react-mcp` is not installed — visitor MCP
is BFF-proxied, not browser MCP. The model can call `session_*` tools (same trust as slash) to
mutate language/model/effort/search-engine/MCP. `session_toggle_tool` does not flip a tool;
it answers "Tools are changed in /tools." `session_upsert_mcp` cannot plant a new session URL
when `allowUserMcp` is false (operator token attach still works). The client applies them to `EmbedChatPrefsApi`.
`X-Digi-Effort` (low/medium/high) is forwarded to digigraph, which passes it to digillm as the model's `reasoning_effort` where the level is configurable; Foundry backends get it as Responses `reasoning.effort` (dropped for the turn if the agent refuses it). With no /effort the model keeps its default level, except DeepSeek V4.1 Flash 1017, which only reasons when asked and so gets `medium`. `X-Digi-Search-Engine`
(auto/internal/exa/tavily/parallel/firecrawl/tinyfish) is forwarded with it: effective
engine is the user pref, else the tenant `gate.searchEngine` default. An unset pref
sends nothing (follow-tenant); an explicit `auto` is sent literally by the browser
but omitted by the BFF, so it still beats a tenant default (#4724). digisearch / digivault / web_search
stay orchestrator tools (HTTP to the verticals), not browser MCP. Installs that need extra
servers add them in YAML (see `config/examples/operator-mcp.yaml`). Per-tenant trial
deployments (a tenant-local container, a dev MCP server and `X-API-Key` static auth) are
rendered from the client deployment assets kept in the private `digithings-ai/tenanta`
repo, not from this public tree.

In-iframe “ask digichat” chrome is omitted on the first-party skin; outer launcher title /
new chat / close and marketing footer attribution stay. Signed-in ChatShell keeps `/clear`
`/history` `/scope` plus the same `/provider` / `/settings` surface.

**Sources on the transcript (#3419 / 2.0).** assistant-ui `Source` parts and tool
output document lists render inline in `ThreadSkinView` (`ThreadSource` for
`source` parts). Vault note `body` may still
sit on tool output JSON for clients that map it; digichat does **not** mount
`DocumentPane`. Paths without `http(s)` never become invented URLs. Human tool
labels for legacy hydrate live in `activity-view.toolDisplayName`.

See `docs/superpowers/specs/2026-08-10-digichat-language-selector-design.md`
for the design rationale behind the dual-backend language split.

digithings.ai `/chat` is a Pages shell (`DtNav` + iframe) pointing at digichat
`/embed` on the tunnel hostname (`NEXT_PUBLIC_DIGICHAT_EMBED_ORIGIN`, typically
`https://digichat.digithings.ai`) with `backend.type: digigraph`. digigraph
must have `DIGIVAULT_URL` set so `digivault_search_notes` registers. Runbook:
`infra/digichat-digithings/README.md`.
ADR: [`docs/adr/0018-digichat-path-routing.md`](../../docs/adr/0018-digichat-path-routing.md).

**First-party digithings hosts.** Prod hostnames `digithings.ai`,
`www.digithings.ai`, and virtual `tenantb.example.com` (`src/lib/embed-first-party.ts`)
may use digichat `/embed` without presenting `X-Embed-Token` when registered in
`DIGICHAT_EMBED_TENANTS` **and** the request also carries a first-party
browser-attested origin (`Origin`/`Referer`; `embedOriginHostOf`). The
client-supplied `X-Embed-Host` selects the tenant but never satisfies this check,
so a spoofed header cannot obtain first-party (tokenless) access. In
`NODE_ENV=development` only, registered `localhost` /
`127.0.0.1` / `[::1]` hosts get the same first-party-origin bypass for local dogfood. Customer embeds
(e.g. a backend_only tenant) still require a matching token. Preview `*.pages.dev` hosts are
**not** allowlisted. `/chat/tenantb` iframes `?host=tenantb.example.com` (no DNS) for
tenantb corpus isolation.

**postMessage seed.** Embed emits `{ type: "digichat:ready" }` to the **actual
parent browsing-context origin** (`location.ancestorOrigins[0]` or
`document.referrer` via `resolveReadyTargetOrigin` in
`src/lib/embed-seed-messages.ts`) — never the virtual `?host=` tenant key
(e.g. `tenantb.example.com`). digithings.ai posts
`{ type: "digichat:seed", messages, pending, ts }` after checking
`event.origin` against the digichat embed origin (`ChatEmbedShell`). Validators
and caps live in `src/lib/embed-seed-messages.ts`. The tenant's `gated` / `unlocked` seed channel is unchanged.

**postMessage page-context (popup widget #3421 / #3581 / #3602).** Hosts that load
`public/widget.js` (or the dashboard React popup) may post
`{ type: "digichat:page-context", text, html?, screenshotDataUrl?, ts }`
after `digichat:ready`. Accepted only from the immediate parent browsing-context
origin (`resolveReadyTargetOrigin`) — not limited to first-party hosts, so a
registered third-party site can describe **its own already-visible** DOM. Prefer
sanitized **HTML** (≤12k) for structure; `text` (≤8k) remains required for
back-compat. Caps live in `embed-page-context-messages.ts`. The embed does **not**
restore the tall “looking at this page” preview (#3590). On send, the snapshot
becomes a compact `page-context.html` document attachment (assistant-ui chip;
click opens a portaled sandboxed iframe / `<pre>` viewer). `expandPageContextFileParts`
folds that file part back into prompt text so digigraph still sees the context.
The dashboard popup posts the payload once per open. Screenshot data URLs are
optional and acknowledged in the prompt only — vision multimodal / LiteLLM image
parts are deferred. Config/URL helpers live in the shipped widget script (`public/widget.js`).

Injection is deployment-configured via `features.pageContext` (`off` | `silent` |
`visible`, default `visible`). `off` mounts no `digichat:page-context` listener at
all; `silent` keeps the `page-context.html` file-part transport and server-side
`expandPageContextFileParts` fold, but renders no attachment chip (composer or
sent message) — the snapshot still reaches the model. The `digichat:ready`
handshake carries the mode so parents can stop sending when `off`; an absent
field means legacy send-always behavior.

**Page-context privacy contract.** Regex tag-stripping is not the boundary.
Sender and receiver both run the structural sanitizer in
`src/lib/page-context-sanitize.ts` (widget.js ports the same DOM walk):

| Side | Duty |
|---|---|
| Sender (`widget.js`, dashboard popup) | Clone `main` / `[role=main]` / `body`. Drop nodes that are not visible (computed style `display:none` / `visibility:hidden` / `opacity:0`, `hidden`, `inert`, `aria-hidden="true"`), password/hidden/autofill controls, scripts/styles/iframes/svg, popup chrome (`[data-digichat-popup]`), and host-marked private regions. Serialize an allowlisted fragment only. |
| Receiver (`parsePageContextMessage`) | Enforce origin, type, age, and size caps. Re-parse `html` with `DOMParser` and apply the same tag/attribute allowlist (event handlers, framework metadata, secret-bearing query strings, javascript: URLs). Fail closed if `DOMParser` is missing. Never rehydrate the HTML as live page DOM — the user-message chip may open a **sandboxed** iframe / `<pre>` viewer of the already-sanitized snapshot. |
| Host opt-out | Mark a region `data-digichat-private` (any value). That subtree is omitted from HTML and derived visible text. |

Allowlisted tags are layout/text (`p`, headings, lists, tables, `a`, …).
Allowlisted attributes are presentation/a11y (`class`, `id`, `role`, `aria-*`,
`href` with query/hash stripped). Inputs, textareas, and selects are dropped
entirely so values cannot leak.

**Site theme and rails.** `/chat` (product, `chrome.mode: app`) and `/chat/tenantb`
(top-level embed document) use `packages/ui/design/tokens.css` — the same custom
properties as digithings.ai — and the shared `LayoutLines` rails (`--frame-w`,
`--page-pad`, `--hair-2`, column width inlined so a host that does not scan the
kit utility still insets them). The thread portal mirror in `chat-aui.css`
does not override `--bg` / `--ink` / `--hair` on these documents. `dt-theme` and
`dt-palette` are painted by
`themeInitScript` before first paint. A top-level embed with no `?theme=` does
not pin, so that paint stays (`data-site-theme`). An iframe, or a URL that
names `?theme=`, still pins. `?palette=` is adopted only when the id is in the
palette registry. `ThemeProvider` repaints on a `storage` event so another tab
stays in sync. Framed embeds (dashboard modal, customer hosts) do not mount
rails and `site-chat.css` puts the digichat theme back, so their canvas is
unchanged. The website iframe shell, where it still wraps a chat, copies
`data-theme` and `data-palette` onto the frame `src` before the frame commits.

**postMessage theme.** A parent that still iframes digichat (`ChatEmbedShell`)
reads the parent site's canon `html[data-theme]` (shared `ThemeProvider` /
`dt-theme` localStorage), pin first paint with `?theme=` and `?palette=` on the
iframe URL, then post `{ type: "digichat:theme", theme, ts, palette? }` on
`digichat:ready` and whenever the parent theme toggles — no iframe reload. The
embed accepts theme messages from the same first-party allowlist as seed
(`parseThemeMessage` in `src/lib/embed-theme-messages.ts`) and applies them via
the existing `[data-theme]` + `.dark`/`.light` path (MutationObserver still
defends against OS/`ThemeProvider` overrides on a pinned document). Priority:
visitor `/theme` pick > parent postMessage > URL `?theme=` > site document >
tenant registry theme (`resolveEmbedTheme`).

**postMessage palette.** The same message carries an optional `palette` field
(an older parent that sends only `theme` still works). It is a *source*, not a
second channel: `resolveEmbedPalette` folds it into the palette the embed
already owns — visitor `/theme` pick > parent palette > `?palette=` > site
document > default look — and the
embed's single theme effect is the only writer of `data-palette`
(`applyEmbedPalette`, which also keeps `theme-color` in step). Decided this way
because the obvious alternative, painting the parent's palette straight from
the message handler while the same effect repaints from the pick, produced two
writers that reverted each other on the next tick and made a parent-set palette
a no-op. A message with no palette, or `default`, clears the parent channel; an
unknown id is dropped on parse, so a typo costs the palette and never the mode.
`ChatEmbedShell` reads the parent's `[data-palette]` and forwards only a known
id (`readParentDocumentPalette`).

The app thread's no-palette canvas reset (`product-chrome.css`) is gated with
`:where(:root:not([data-palette]))`, so a named palette's `--bg`, `--surface`,
`--ink`, `--accent`, `--hair`, and `--hair-2` stay the values `palettes.css`
gives digithings.ai. `src/styles/palette-parity.test.ts` walks every id in
`PALETTE_IDS` for light and dark, on the product document and the top-level
embed document. An id added to that list without a `palettes.css` block, or a
chat rule that paints over the block, fails the test.

**`/theme` on embeds (2.6.6).** Every tenant embed lists `/theme` in the command
palette; the #6122 model/tool/session locks are unchanged. A pick is cosmetic and
lasts for the tab: it is stored in sessionStorage under
`dc-embed-theme:<tenant slug>` (`embedUserThemeKey`; in memory when
sessionStorage cannot be written) and never in the platform `dt-theme` /
`dt-palette` keys. It sets `data-theme`, `data-palette`, and `theme-color` on the
embed document. `/theme auto` drops the pick, so the embed returns to the
parent / `?theme=` / tenant theme; in the picker, choosing the checked row does
the same (in the full app the checked row still pins that mode). The api part is
`embedThemePrefs`. Without a pick, an embed hosted by
digithings.ai follows the parent site's theme; a standalone embed starts on the
tenant theme.

**postMessage parent-error.** After `READY_TIMEOUT_MS` (30s) without
`digichat:ready`, `ChatEmbedShell` posts
`{ type: "digichat:parent-error", code: "ready_timeout"|"embed_unloadable", ts }`
into the iframe (same first-party allowlist as seed/theme). The embed formats a
CLI-style error line (`error: …` via
`formatParentErrorLine` in `src/lib/embed-parent-error-messages.ts`) — no
parent-page banner. If the iframe never loads, the shell shows the same line in
the iframe slot. Copy references `DIGICHAT_EMBED_ORIGIN` / Containers (not the
legacy tunnel / `DIGICHAT_EMBED_HOSTS` wording). When
`resolveReadyTargetOrigin` returns null the embed self-reports
`ready_target_missing`.

**`X-Embed-Host` alone is not sufficient authorization (#1339).** A tenant's
host string is its own public domain, so `resolveEmbedTenantByHost` never
grants embed access by itself. `resolveVerifiedEmbedTenant`
(`src/lib/embed-chat-tenant.ts`) treats `X-Embed-Host` as display/selection-only
and requires either the request's `X-Embed-Token` header to match that tenant's
own registry-configured `token`, **or** — for a first-party tenant — a
first-party browser-attested origin (`Origin`/`Referer` via `embedOriginHostOf`,
never the header). Both `/api/chat` and `GET /api/embed/tenant-config` resolve
through this verified path; without a matching token a non-first-party request is treated
exactly like an unregistered host (generic gated defaults, or — only when no
`DIGICHAT_EMBED_TENANTS` are configured — the legacy
`DIGICHAT_LEGACY_EMBED_ENABLED`/`DIGICHAT_EMBED_TOKEN` path), never the specific
tenant's config or relay. The token is not secret from that tenant's own
site visitors — it's provisioned out-of-band and baked into the tenant's
embed snippet as a query param (`<iframe src=".../embed?token=...">`),
read client-side in `src/app/(digichat)/embed/page.tsx` and forwarded as
`X-Embed-Token` — the same trust model as a Stripe publishable key or
reCAPTCHA site key: not guessable by an unrelated caller, but not a bearer
secret a real visitor needs to protect either.

**Where `X-Embed-Host` actually comes from client-side (#1372).** The embed
snippet should pass the embedding page's own origin explicitly via `?host=`
on the iframe `src` (`resolveEmbedHost()` in `src/lib/embed-gate.ts` prefers
this over anything else) — the embedding site always knows its own origin
reliably, and passing it explicitly avoids relying on the iframe trying to
detect its parent. If `?host=` is absent, `resolveEmbedHost()` falls back to
`document.referrer`'s origin, then (same-origin dev embeds only)
`window.parent.location.origin`. **Never** fall back further to
`window.location.origin` — that's this app's own origin, not a signal about
who is embedding it, and `window.parent.location.origin` throwing is the
*expected*, *normal* case for every real cross-origin production embed (that
throw is the whole point of the browser's same-origin policy). A prior
version of this fallback did exactly that and shipped for a while — meaning
`X-Embed-Host` was silently wrong (always this app's own origin) for every
real production embed, so `resolveVerifiedEmbedTenant` could never match a
real tenant host; every embed silently degraded to the generic gated
config regardless of token. Confirmed via a live deployment before this fix.

An Origin/Referer check was considered and rejected: on `/api/chat` and
`/api/embed/tenant-config` themselves, Origin/Referer always reflect this
app's own origin (that's how cross-origin iframes work — a script fetch
from inside the iframe reports the iframe's own origin, never the parent
page's), so it can't distinguish tenants. A signed session cookie set at
`/embed` load time (using the real Referer on that top-level navigation)
was also considered, but rejected because it's a third-party cookie from
the browser's perspective and would be blocked by Safari ITP / Chrome's
third-party-cookie phase-out for a meaningful share of real visitors,
silently degrading them to the generic embed experience.

**Deploy-order dependency:** any tenant already present in a deployed
`DIGICHAT_EMBED_TENANTS` (e.g. a client host) must have a `token` added to
its registry entry, and the corresponding site's embed snippet must be
updated to pass `?token=` on the iframe `src`, in the same deploy that
picks up this change — otherwise `parseEmbedTenants` throws (registry
entries without a token are invalid) and that tenant's build/boot fails.

---

## 6. Security Analysis

### Auth.js OIDC

The generic OIDC provider follows the Authorization Code flow. Auth.js v5 handles PKCE
(`code_challenge_method=S256`) and the `state` parameter automatically. The session is
stored as an encrypted JWT in an httpOnly cookie, which is the correct mitigation
against XSS-based session theft.

The `trustHost: true` setting in `src/auth.ts` bypasses host header validation. This is
necessary inside Docker Compose (reverse proxy) but means a misconfigured or absent
reverse proxy could allow host header injection to redirect OIDC callbacks.
**Recommendation:** set `AUTH_URL` explicitly in production rather than relying on
`trustHost`.

### Machine API key handling

Machine keys prefixed `digi_live_…` are validated via a two-step process: prefix lookup
(first 20 chars) then bcrypt comparison. `timingSafeEqual` is used for the env
bootstrap key, but the Postgres path uses `bcrypt.compare` which is inherently
timing-safe. The bootstrap key (`DIGICHAT_BOOTSTRAP_API_KEY`) is compared in constant
time. No machine key material is ever returned to the client.

The prefix column (`key_prefix`) leaks the first 20 characters of the key. For a 32-byte
random key this is acceptable (remaining entropy is adequate), but it is worth noting.

### httpOnly session cookies

Auth.js session cookies and the `digichat-endpoints` cookie are both `httpOnly`, which
prevents JavaScript access. The endpoint cookie is also `sameSite: "lax"` and
`secure: true` in production. CSRF risk is low for the endpoint cookie (no money or
sensitive mutation), but the absence of explicit CSRF tokens on mutation routes
(`POST /api/ecosystem/config`, `PUT /api/conversations/[id]`) is a gap if `sameSite`
protection alone is considered insufficient.

### DIGICHAT_DEV_AUTH=1 risk in production

The dev credentials provider checks `process.env.DIGICHAT_DEV_AUTH !== "1"` at module
initialization time, not at request time. If `DIGICHAT_DEV_AUTH=1` is set in a
production container (e.g., accidentally committed to a `.env` file or an
orchestrator secret), password login with the default password `"dev"` would be
fully functional, because the provider falls back to that literal when
`DIGICHAT_DEV_PASSWORD` is unset.

**Now guarded at startup.** `src/lib/startup-env-guards.ts` exports
`assertDevAuthDisabledInProduction()`, which throws when `NODE_ENV` is
production-like (`production`, `prod`, or a case variant) and
`DIGICHAT_DEV_AUTH=1`, naming both variables in the message. It runs from two
places: `src/instrumentation.ts` `register()`, ahead of the config, license and
migration initializers, and `devProvider()` in `src/auth.ts`, so the provider
cannot be registered in production even if instrumentation is bypassed.

The refusal is a hard throw rather than the silent `return null` used by
`localBootstrapProvider`: a deployment mistake should be a loud boot failure, not a
login that mysteriously never succeeds. `DIGICHAT_DEV_AUTH=1` without a
production-like `NODE_ENV` is unaffected — local development works exactly as
before. `src/lib/startup-env-guards.test.ts` pins both the throw and the two
call sites.

### DIGICHAT_LOCAL_AUTH_KEY

The `local-bootstrap` provider is guarded by `process.env.NODE_ENV !== "production"`
at provider registration time, so it cannot be triggered in a production build. The
`local-bootstrap.ts` server action also checks `NODE_ENV`. This is correctly secured.

### Postgres credentials in env

`DIGICHAT_DATABASE_URL` is a raw PostgreSQL connection URL containing credentials. It
is read on the server only (`getDb()`) and never returned to the client. However, it
is passed as a plain environment variable in `docker-compose.yml`:
`DIGICHAT_DATABASE_URL=postgresql://digichat:${DIGICHAT_POSTGRES_PASSWORD:-digichat}@...`.
The default password `digichat` is the same as the username and database name.
**Recommendation:** override `DIGICHAT_POSTGRES_PASSWORD` in every deployment and do
not use the default.

### CORS configuration

There is no explicit CORS configuration in `next.config.ts`. Next.js defaults restrict
cross-origin requests to the same origin for Route Handlers. This is correct for a BFF
pattern — CORS should not be opened since the browser should only talk to the same
origin that served the page.

### CSP headers

`next.config.ts` applies security headers via `src/lib/security-headers.ts`:

- **Authenticated routes** (`/((?!embed$|embed/).*)`): full CSP (`default-src 'self'`, …),
  `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`.
- **`/embed`**: `next.config` bakes fail-closed `frame-ancestors 'none'`; `src/proxy.ts`
  overwrites CSP at request time with `embedFrameAncestorsCsp()` (first-party origins
  + runtime `DIGICHAT_EMBED_HOSTS` and/or `DIGICHAT_EMBED_TENANTS` host keys). Never
  emits `frame-ancestors *`.

Vitest: `src/lib/security-headers.test.ts`, `src/proxy.test.ts`.

### Machine API key prefixes (REM-079 glossary)

| Prefix | Issuer | Validated by | Purpose |
|--------|--------|--------------|---------|
| `digi_live_` | digichat (`npm run db:create-key`) | `validateMachineApiKey()` → Postgres bcrypt | BFF route auth (`requiredigichatAuth`) |
| `dgk_live_` | digikey (`POST /v1/admin/keys`) | `exchangedigikeyApiKey()` → short-lived JWT | Upstream digigraph/digiquant calls via BFF exchange |

Do not conflate the two: digichat DB keys gate the BFF; digikey keys gate the agent stack.

### SSRF guard

`isAllowedServiceUrl` in `src/lib/ecosystem.ts` restricts endpoint URLs to `http/https`
without credentials, and allows only loopback, `*.local`, single-label Docker service
names, and private RFC1918 ranges. This is a reasonable SSRF guard for the ecosystem
endpoint cookie. The allowlist can be further tightened via
`DIGICHAT_ENDPOINT_HOST_ALLOWLIST`.

That allowlist is **first-hop only**. Cross-origin redirect protection for
credentialed fetches is `fetchGuarded` (#2572), not a second `isAllowedServiceUrl`
pass. Making the allowlist's `.suffix` host match (`host.endsWith("." + h)`) opt-in
remains a separate hardening follow-up; this release does not change that match.

Operator MCP URLs use the inverse check (`isAllowedMcpServerUrl` in
`src/lib/deploy-config/mcp-servers.ts`, mirrored by digigraph
`is_allowed_mcp_url`): loopback (including WHATWG shorthand such as `127.1`),
RFC1918, metadata (`169.254.169.254`, `100.100.100.200`), loopback DNS
(`localtest.me`, `lvh.me`, `vcap.me`), and DNS-rebinding hosts (`.nip.io` / `.sslip.io` / `.xip.io`)
are refused without live DNS; docker hostnames such as `tenanta-mcp` stay allowed. The same
check gates OAuth discovery and session overlay URLs (`X-Digi-Mcp-Session`); session overlay
and OAuth client URLs additionally require `https://` (operator YAML URLs may remain `http`).
`POST /api/mcp/oauth/start` additionally ignores client URLs unless `mcp.allowUserServers`.
DNS rebinding / resolve-before-connect in digigraph remains a residual (#3795 follow-up).
Do not use `isAllowedServiceUrl` for MCP (opposite polarity: that helper *allows*
loopback for ecosystem cookies).

---

## 7. Scalability Analysis

### Next.js stateless (horizontal scale friendly)

All per-request state lives in the database, localStorage (client), or the encrypted
session cookie. Route handlers hold no in-memory state. digichat can be horizontally
scaled without sticky sessions, provided all replicas share the same `AUTH_SECRET`
and `DIGICHAT_DATABASE_URL`.

### Postgres connection pool (Drizzle)

`src/db/index.ts` initializes a `postgres-js` pool with `max: 10, idle_timeout: 20,
connect_timeout: 10`. In a multi-replica deployment, each replica holds up to 10
connections, so N replicas require up to 10N connections. For a single Postgres
instance the default `max_connections=100` supports up to 10 replicas before
exhaustion. **Recommendation:** use PgBouncer in front of Postgres in production, or
reduce `max` per replica.

### AI SDK streaming via digigraph SSE (back-pressure)

The trace stream path opens a `fetch` to digigraph and iterates the response body with
a `ReadableStreamDefaultReader`. Node.js buffers the upstream chunks in memory. If the
client (browser) is slow to consume the outgoing stream (e.g., tab is backgrounded,
the connection is slow), the BFF buffers in Node.js without explicit back-pressure
signaling to digigraph. For typical chat payloads (text responses) this is not
concerning. For large tool outputs or long reasoning traces, large in-flight buffers
are possible. **Recommendation:** implement a streaming cancellation path so that when
the client disconnects, the BFF aborts the upstream digigraph request (see Section 12).

### localStorage sync overhead for large conversation histories

`saveLocalThreads` serializes **all threads** on every mutation and writes to
`localStorage`. With many long conversations, each containing hundreds of AI SDK
`UIMessage` objects (which include full trace payloads), the JSON blob can grow to
several megabytes. `localStorage` has a 5–10 MB limit per origin. Full-replace writes
on every message are O(total conversation size).
**Recommendation:** cap the number of threads kept in localStorage, store only
metadata (id, title, updatedAt) in the main list, and hydrate message bodies on
demand from the server when Postgres is available.

### Postgres migration on startup risk

`runMigrate()` is called in the Next.js instrumentation hook on every server start when
`DIGICHAT_AUTO_MIGRATE=1`. In a rolling deployment with multiple replicas starting
simultaneously, migrations can conflict. Drizzle's `migrate()` function uses a
migration journal table (`__drizzle_migrations`) as a distributed lock, which
serializes migrations but may cause startup latency for replicas waiting on the lock.
For a small number of replicas (1–3) this is acceptable. **Recommendation:** for
larger deployments, run migrations as a separate init container / job before scaling
the application.

---

## 8. Performance Analysis

### AI SDK streaming UX (time-to-first-token)

The critical path for the first token visible in the browser is:
Browser → BFF (auth cookie read + session decrypt) → digikey (JWT exchange, 1 HTTP
round-trip) → digigraph (processing starts) → first SSE chunk → BFF → browser.

The digikey round-trip adds latency on every message send. For low-latency targets,
consider caching the digikey JWT for its declared `exp` minus a grace period (e.g.,
30 seconds) in the BFF process memory or a Redis sidecar. The current implementation
re-exchanges on every request.

### React Server Components opportunity (currently client-heavy)

The root `page.tsx` is a server component that immediately renders a client shell
(`ChatShell`). The sidebar, conversation list, and message list are all client
components. There is an opportunity to render the initial conversation list as a React
Server Component (using the Postgres repo directly), which would eliminate the client-
side `GET /api/conversations` waterfall on initial load and reduce time-to-interactive.
This would require converting `ChatShell` to a hybrid RSC+client architecture.

### Drizzle query optimization

`listConversationSummaries` is limited to 200 rows and uses a composite index on
`(tenant_id, owner_user_sub, updated_at)` for efficient descending-sort lookup. This
is appropriate for the current scale.

`getConversationMessages` does two sequential queries (conversation lookup then
messages). For large conversations with hundreds of messages, the `payload` JSONB
column can be large. There is no projection to strip trace data from stored messages
before sending to the client.

`replaceConversationMessages` wraps delete, bulk insert, and conversation metadata update in a
single Drizzle `db.transaction()` (REM-034). A failure mid-replace rolls back the whole batch.
For a 200-message conversation this is still 201 write operations inside one transaction.
PostgreSQL handles this efficiently, but it is worth monitoring for long conversations.

### Conversation list pagination

`listConversationSummaries` hardcodes `.limit(200)`. There is no pagination cursor for
users with more than 200 conversations. **Recommendation:** add `cursor` / `before`
parameter to `GET /api/conversations` before this becomes a user-facing constraint.

### Quant strip rendering overhead

`extractQuantMetricRows` runs a recursive deep scan of all assistant message parts on
every render where `messages` changes (via `useMemo`). For very long conversations
with large tool payloads, this can be a non-trivial computation. The `useMemo`
dependency on `messages` (array reference) means it re-runs on every streaming
text delta because `useChat` produces a new messages array reference per chunk.
**Recommendation:** debounce the scan or run it only when `status === "ready"`.

---

## 9. Integration Points

### digigraph (primary)

digigraph exposes an OpenAI-compatible API at `{DIGIGRAPH_INTERNAL_URL}/v1`. digichat
calls `POST /v1/chat/completions` with `stream: true`. In the trace path, the BFF
constructs the request body manually via `coreMessagesTodigigraphOpenAi` (which
coerces AI SDK `ModelMessage` content to plain strings to avoid digigraph's strict
`422` validation). In the legacy path, the AI SDK OpenAI provider constructs the body.

digigraph SSE frames carry an optional `digigraph_trace` field on each
`choices[0].delta`. The trace path maps typed payloads (`tool_call`,
`tool_result`, `rag_sources`, `graph_update`, and opaque labels) through `mapDigigraphTraceToSpans` and emits
only standard tool / `source-*` / reasoning / `data-status` parts (`writeStandardActivity`).
Each tool invocation gets its own `toolCallId` (FIFO per tool name). Input JSON is pretty-printed on the wire (`tool-input-delta`); retrieve output is `{ query, documents, hitCount, durationMs }`
with document snippets/bodies at `activityDetail: full`. Generic (non-retrieval)
tool output is `{ input…, result, durationMs }` where `result` is the clipped MCP
payload — the `tool_result` trace arrives the moment the tool returns, so the row
completes mid-stream with its args + JSON Result pane (no per-tool UI;
`ToolFallback` renders both). When that result carries the Gloomberb §7 attribution block (`attribution` plus optional `delay_notice` / `source_url`), the first-party gallery thread also renders the attribution line — canonical string, delay notice, and the `term.gloom.sh` deep link — beneath the JSON Result pane; unattributed payloads (and off-terminal `source_url` values) render nothing extra. The digichat-vendored stock fallback (`(baseline)/stock/tool-fallback.aui.tsx`, used by the `base`/`chatgpt` skins and the `/baseline` preview) renders the same line through the same helper (#4098). On the Foundry path the started row opens on
`output_item.added` with the tool name; args arrive on the completed
`mcp_call` item. `toolResult` passes the `labels` detail gate
untouched (tenant's own tool output for the tenant's own user). Vault search `rag_sources` traces map through `mapDigivaultSearchNotes` (not the digisearch retrieve-with-no-docs path). A failed vault invoke is `execute_tool`/`failed`, never `{ hitCount: 0 }`. The website-like dogfood host
(`config/examples/digithings-ai-embed.yaml`) sets `gate.activityDetail: full` and `backend.vaultPathPrefix: clients/digithings` so D1 FTS is scoped and chunks are
not replaced by `{ documentsWithheld: true }`. Stable `toolName` values remain the exact MCP / backend tool ids, and tool rows render those ids verbatim — `toolRowTitle(toolName)` in `@digithings-ai/ui/chat/stock` is the one identity helper for both surfaces by owner decision (raw backend names with underscores, one-to-one with the backend). The streamed `tool-input-start` title is dropped by the assistant-stream / assistant-ui converters before render, so both fallback surfaces derive the row label client-side from the exact id; provider span labels such as the Foundry `Searching knowledge base…` progress row still reach the wire but are not displayed. Each reasoning burst between tool rounds gets its own `reasoning-start` id so later thinking is not appended into the first block. `reasoning_content` maps to reasoning parts when the model emits it (house flash models often emit none). Leftover started rows are settled at
stream end as errors (`tool-output-error`, error text `Tool did not return a
result before the stream ended.`) so ordinary retrieve / get_note / search_notes
never sit on Allow/Deny *and* a call whose result never arrived is not reported
as completed. Only a real result (`tool-output-available`) marks a row
`completed`; `standardPartsToSpans` maps an AI SDK `output-error` part back to a
`failed` span.
`tool-input-available` is emitted when a row settles — with `tool-output-available` for a real result, `tool-output-error` for an orphan. 1.4 `data-digichatActivity` is not
written. Auth `chat-panel` and embed both
render those parts through assistant-ui `MessagePrimitive.Parts`
(`cli-message-parts.tsx`). Old branded parts hydrate via `LegacyActivityHydrate`
only when no standard activity parts exist.

Session correlation: `X-Session-Id` (conversation UUID), `X-Request-ID` (per-request
UUID), `X-digichat-Tenant`, `X-Digi-Caller: digichat` are forwarded to digigraph and
flow through to digitrace tracing spans.

### digikey (token exchange)

digikey at `{DIGIKEY_URL}` accepts `POST /v1/oauth/token`. Two grant types are used:
`bff_session` (BFF-to-digikey server-to-server, authenticated by `DIGIKEY_BFF_TOKEN`)
and `api_key` (client machine key exchange). digikey returns a short-lived JWT and
optionally a `litellm_proxy_api_key`. digichat never sees the raw digikey signing
secret; only `DIGIKEY_BFF_TOKEN` is needed (a long-lived BFF credential).

### digisearch health badge

`GET /api/health` probes `{DIGISEARCH_INTERNAL_URL}/health` when `digisearch` is in
`DIGICHAT_ENABLED_SERVICES`. digisearch is not called directly by the chat BFF;
digigraph calls digisearch internally during workflow execution. The health badge
in the Ecosystem sheet reflects connectivity only.

digigraph and digiquant get the same `DIGICHAT_ENABLED_SERVICES` treatment (#1346):
unlike `digisearchUrl`, `digigraphUrl`/`digiquantUrl`/`digitraceUrl` in
`EcosystemEndpoints` always have a default value (`ecosystem.ts`'s `DEFAULTS`), so
the health route checks `isServiceCapabilityEnabled(...)` directly rather than URL
presence — a deployment serving only `external-relay` embed tenants (no digigraph
stack running at all) can omit them from `DIGICHAT_ENABLED_SERVICES` without
`/api/health` reporting itself unhealthy. In `capabilities.ts` the
all-enabled default applies only when the variable is **unset**
(`envVar === undefined`) — setting `DIGICHAT_ENABLED_SERVICES=""` splits to
`[""]`, which `filter(Boolean)` drops, so it enables **no** service rather than
all four. To disable everything, set it to the empty string (or to a list of
unrecognized ids); leave it unset to get the default four.

### digiquant backtest result parsing

digichat does not call digiquant directly. `BacktestResult`-shaped JSON appears in
assistant message parts because digigraph includes digiquant tool outputs in the
message stream. The quant strip parses these client-side. With Postgres enabled,
the client can persist runs by calling `POST /api/conversations/[id]/quant-runs`
using the extracted `run_id` and metrics.

### digitrace status endpoint

`GET /api/health` probes `{DIGITRACE_INTERNAL_URL}/health` when `digitrace` is in
`DIGICHAT_ENABLED_SERVICES`. digitrace is not called from the chat flow; tracing is
handled by digigraph emitting `span` trace events in the SSE stream. The health
badge confirms the tracing service is reachable.

---

## 10. Deployment config (file + env)

Canonical operator config is a Zod-validated YAML file:

- Path: `DIGICHAT_CONFIG_PATH` (default `/app/config/digichat.yaml`)
- Loader: `src/lib/deploy-config/` (`loadDigichatConfig` / `getDigichatConfig`)
- Examples: `apps/digichat/config/examples/*.yaml` (incl. `skins/<id>.yaml` and `local-cli.yaml`)
- One config shape per tenant (epic: `docs/plans/digichat-one-config-epic.md`): `apps/digichat/config/digithings.yaml` (the house deployment as deployed, edge MCP URLs included) and `apps/digichat/config/tenantb.yaml` (tenantb) are **full documents, same schema, no `extends`**. tenantb's differences live in its own file: `gate.mode: invite` plus the `tokenEnv` ref to the invite key, its own backend index/path, MCP servers and tool lists. Nothing reads either document in production yet — KV `config-yaml` + `embed-tenants` still serve, and `src/lib/deploy-config/tenant-documents.equivalence.test.ts` resolves both documents through the real loader and pins them field for field to that live resolution (the tenantb tenant row is pinned in the test).
- `gate.mode: invite` means the surface requires an invite credential before it renders, and the **edge** enforces it (the Worker/Pages gate), not the app. Inside the app it therefore accounts turns exactly like `ungated`: no free-turn quota and no trial form, because an unauthenticated request never reaches a route handler. `gateMetersTurns()` in `src/lib/deploy-config/schema.ts` is the one place that classification is written down.
- House: `apps/digichat/config/defaults.yaml`. tenantb, the Foundry trial, local, and Docker are `extends: defaults` overlays. Objects merge, arrays replace, `embedHosts` unions, `null` deletes a key, and a different `backend.type` replaces the backend. A missing config file loads this document, so a deployment with no overrides looks like digithings.ai (`gate.webSearch: true`, `gate.showContextMeter: true`, per-visitor `guardrails.tokensPerMinute.user: 80000`, `guardrails.rateLimit: true`, `maxToolCallsPerTurn: 20`, `answerAt: 0.7`, `pauseAt: 0.9`). The per-visitor minute and the request limiter are house because house is public. tenantb sets `guardrails.rateLimit: false`, clears that minute, the premium cost meter, and the context meter, and inherits the catalog picker. The Foundry trial clears the per-visitor minute, keeps the request limiter, and keeps one shared `tokensPerMinute.deployment` allowance. TODO: the Azure number is not in this repo, so that allowance stays unset. The tool-call cap and the answer guard stay on every overlay. A visitor's own key skips the per-visitor minute and the request limiter. `prompt` and `tokenEnv` stay server-side.
- Startup: `src/instrumentation.ts` calls `initDigichatConfigAtStartup()` (fail closed)

**Unrendered templates are refused at load (#6023).** The shipped templates
carry `REPLACE-` placeholders. Deployed as-is, a foundry backend booted and
then failed every chat on a DNS lookup of
`replace-foundry-account.services.ai.azure.com`. `loadDigichatConfig` now
throws, naming the file and the field, when a foundry `projectEndpoint` or
`agentName` still holds a placeholder — in the single `deployment` and in every
`hosts` entry. The token is uppercase-only (`REPLACE-[A-Z][A-Z0-9-]*`), so an
operator-chosen agent name like `my-REPLACE-agent` is a name, not a template.
The schema stays permissive, so a template still validates in the devkit.

**The warm-up gate waits only for services the install uses (#6023).**
`GET /api/embed/warmup` probes digigraph when
`isServiceCapabilityEnabled("digigraph")` **and** the config actually uses it:
`configUsesDigigraph()` in the loader looks at every deployment in the config,
and a deployment with no backend is a digigraph install (the chat route
defaults to it). A foundry-only install — single or registry — no longer probes
an endpoint that does not exist and parks the UI on a boot screen. One
digigraph tenant in a mixed install still probes. The gate fails open: an
unreadable config is probed as before.

**Shape:** `version: 1` plus either a single `deployment` (client install) or
`hosts` (digithings multi-tenant container). Fields: `chrome.mode`
(`app|embed|modal|sidebar`), `persistence` (`none|memory|server`), `auth`,

**`persistence: memory`:** `HomeStockClient` mounts `useRemoteThreadListRuntime` with `SessionMemoryThreadListAdapter` (sessionStorage key `digichat:memory-threads:<host>:<user|anon>`) and `MemoryThreadListSidebar` (`ThreadListPrimitive`). Embed stays `persistence: none` (single thread, no list).
`features` (attachments/dictation/reasoning/…), `backend`, `tools.catalog`,
`mcp.servers` (BFF URLs only), `gate`.

A trial agent's display surface can discover MCP function names and descriptions
from a credential-free Streamable HTTP server. Set
`DIGICHAT_FOUNDRY_MCP_METADATA_URLS` to the comma-separated exact HTTPS URLs the
deployment trusts for metadata; the URL must match the agent definition.
The five-minute agent-surface cache also covers discovery. A discovery
failure leaves the agent's declared server and allowlist visible. If Foundry
lists tools through a managed connection during a turn, the server caches
the names and descriptions from that listing and refreshes the trial menu.
The trial shell keeps its conversation ID in memory and discards it with
the transcript on `/new` or `/clear`.

### Granular chrome / features / models (additive)

Which assistant-ui registry cards exist upstream and whether they are
part-driven vs chrome-driven is indexed in digiweb
[`ASSISTANT_UI_ELEMENTS.md`](../../packages/ui/ASSISTANT_UI_ELEMENTS.md) — not duplicated here.

| Field | Values | Notes |
|---|---|---|
| `features.reasoning` / `features.toolCalls` | `off \| collapsed \| expanded \| locked_open` | Booleans coerce: `true → collapsed`, `false → off` |
| `chrome.defaultLanguage` | curated codes (`languages.ts`) | Seeds the stock language picker |
| `chrome.transcript.userAlign` | `right \| left` | Stock web default `right` |
| `chrome.skin` | `base \| chatgpt \| claude \| grok \| gemini \| perplexity \| react-ink \| expo-react-native \| base-assistant-ui \| webpage-assistant \| product-page-assistant \| digichat` | The 11 assistant-ui catalog template ids plus first-party `digichat`. Overlay: `DIGICHAT_CHROME_SKIN`. Baked YAML: `/app/config/examples/skins/<id>.yaml`. Catalog / third-party default remains `base`. Unset `skin` on digithings.ai / tenantb hosts (and slugs `digithings`, `digithings-ai`, `tenantb`) defaults to `digichat` so production `DIGICHAT_EMBED_TENANTS` without `skin` still mounts DigichatThread. |
| `models.default` / `models.available` / `models.allowPicker` / `models.catalog` | strings + bool | BFF allowlists `available` on `POST /api/chat` (`X-Digi-Model`). A `preset:<id>` token resolves to the catalog model before that check. Empty `available` = no restriction. The effective list is the merged deployment list: the tenant's curated list when it has one, else the deployment's (REF-4589). On the embed surface the request's tenant carries that merged list, so the allowlist and the session lock come from one artefact; on the session surface the deployment config decides. `catalog: true` fills `available`, `default`, and `picker` from `config/model-picker-catalog.json` using the newest generation of each family, then the deployment's price cap, presets, and `showFullList`. A Premium group holds models above the standard cap and at or under `premiumCapUsdPerMillion` (catalog default $2.50) — in the picker they stay under their own provider and carry a `premium` flag, with no separate group. Presets and the router skip them. `models.costPerWindow` meters premium picks in USD per rolling window. The trace path records that charge in a `finally` block, including when the visitor disconnects after the answer. digithings.ai sets $0.0125565 per day. A model outside the premium picker group is not metered (known limit). A spent window answers with the Default preset (DeepSeek V4.1 Flash 1017, the house default); the notice names Default, including when `models.default` is a different id. tenantb sets no `costPerWindow` and no token budget (the maintainer, 21 Oct 2026, 22:51 Rome: the invite link is the gate). The #6182 tool-call cap and answer guard stay on tenantb; they are stability guardrails, not token limits. tenantb `models.tenantbPicker` is on for 2.6.6 after the maintainer's sign-off (21 Oct 2026, 19:19 Rome): "Yes, enable the model picker on tenantb for 2.6.6, I sign off on overriding the REF-4488 lock". The flag stays the off switch. Tool and MCP locks (`lockSessionControls`) are unchanged. digithings.ai and the tenantb embed set the catalog policy (default DeepSeek V4.1 Flash 1017 on the CheaperInference API — the maintainer, 23 Oct 2026; Reasoning GLM 5.3 Flash). The dashboard keeps an explicit three-slug list. Foundry backends publish no house catalog. OpenRouter appears only as the Router preset when `OPENROUTER_API_KEY` is set at load, never as `:free` rows. Connecting BYOK replaces `/models` with that provider’s presets (#3829). |
| `chrome.contactEmail` | email | Contact shown in the Help pane, which lists the active commands when set. |
| `chrome.favicon` | local `/icons/…` path | Tab icon for the primary deployment. Omit for the house icons. |
| `chrome.themes` | list of palette-mode IDs | Limits the theme menu and typed theme selections. Omit for the full palette cycle. |
| `features.artifacts` | bool | Set false to hide the product chat’s artifact command and panel. Omit for the existing product default. |
| `features.localCompaction` | bool | On by default for digichat-skin deployments whose backend resends the whole thread (`digigraph`, `openai-completions`, `openai-responses`, `anthropic`, `google-vertex`); `false` opts out. `/compact` shows a "Compacting…" step, then a labelled divider. It posts no summary and triggers no reply. Later requests send only the turns after the divider, and the transcript above it stays on screen, dimmed. The cut is session-local, so a reload resends the full history. Foundry (trials included) and the thread-owning protocols hide the command because their history lives server-side. |
| `features.attachments` | bool | Default **true** (composer attach). Product / tenant / dashboard YAML set false. |
| `gate.showLanguageSelector` | bool | Reserved; language chrome is not mounted on the stock baseline |
| `cli.enabled` | bool (default `false`) | Documents / gates the Ink CLI (see below) |
| `features.density` | `compact \| default \| airy` | Thread rhythm: one token set (`DENSITY_TOKENS` in `packages/ui/src/components/chat/trace-spacing.ts`, mirrored as `--density-*` in `chat-aui.css`) drives trace, reasoning, tool, message, list and composer gaps/padding plus line-height and letter-spacing. Default `default`. Resolution: a browser `dt-density` choice > airy on phone viewports (<=640px) > this deployment value > `default`. Unlike the other embed prefs (session-only), `/density` persists in localStorage, so a choice can carry between same-origin surfaces (browsers that partition third-party iframe storage keep an embedded chat separate). |
| `features.effort` | `low \| medium \| high` | Seeds `/effort`. Default `medium`. A palette choice overrides it for the session; `/new` returns to this value. |
| `features.view` | `quiet \| balanced \| verbose` | Already the chain disclosure. Seeds `/view`. Session choice wins until `/new`. |
| `features.thinking` | `auto \| collapsed \| open` | Seeds `/thinking`. Session choice wins until `/new`. |
| `chrome.palette` | `default` or a palette id | Deployment palette for `mode: app`. Omitted means the digichat skin palette. A stored `dt-palette` choice wins and is not overwritten; picking the "default" palette removes `dt-palette`, so the deployment palette paints again on the next load (an explicit "no palette" choice is a follow-up). On embeds, the same id may appear on a `DIGICHAT_EMBED_TENANTS` entry as `palette`; a pinned iframe paints it when the URL has no `?palette=` (visitor picks and parent `postMessage` still win). Does not change `data-theme`. |
| `chrome.toolbar` | bool, default `true` | Seeds `/toolbar`. |
| `chrome.scrollbars` | `always \| auto`, default `always` | Seeds `/scrollbar`. |
| `gate.searchEngine` | `auto \| internal \| exa \| tavily \| parallel \| firecrawl \| tinyfish` | Seeds `/search-engine`. Omitted means auto. Engine name only. |

`/models` reads `models.default`. `/language` reads `chrome.defaultLanguage`. `/theme` mode reads `chrome.theme` for the no-JS paint; a stored `dt-theme` still follows the OS when absent, which is unchanged. Web search, digisearch, and digivault stay capability flags (`gate` / catalog), not new defaults.

The trial, tenantb and digithings.ai configs omit the new keys, so they stay on these defaults.

`chrome.skin` selects one of the 11 official assistant-ui catalog templates
vendored under `src/components/assistant-ui/skins/`, or first-party `digichat`
(`DigichatThread` from `@digithings-ai/ui/chat/thread` **is** the first-party
Thread — `gallery-thread/thread.aui.tsx` + slots + cube glyphs — plus
`@digithings-ai/ui/styles/chat-digichat.css`. Design-reference `/chatbot` mounts that
same subpath with a fixture runtime. Contract:
[`packages/ui/CHAT_THEME.md`](../../packages/ui/CHAT_THEME.md)).

**No-host / unresolved `/embed`** (missing `?host=`, unknown parent, or
wrong/absent customer token) is the unconfigured container default: skin
`digichat` (gallery Thread UI, including hairline hover hints with no
rotated-square arrow), generic “Ask a question” copy, compact attach+send
composer, plus the baseline template defaults: 4 starter suggestion chips
(`BASELINE_EMBED_SUGGESTIONS`, owner-replaceable copy). The fallback is
least-privilege: `gate.showByok: false`, `gate.webSearch: false`, and
`mcp.allowUserServers / allowAddForm: false`. Those flags turn on only via
explicit operator configuration — the projections (`toDigichatClientConfig`,
`toEmbedClientConfig`) gate on strict `=== true`, so a resolved deployment /
host opts in. When enabled, the tenant gate still ANDs the BFF web-search
forward (#3420) and session MCP URLs stay `https`-only + SSRF-allowlisted,
operator YAML wins. The `/tools` slash row's websearch entry appears only once
the tenant allows web search (`tenantAllowsWeb`). The BFF does **not** send a
`research_system_prompt`: digraph accepts-but-ignores that legacy client field and
derives the research system prompt server-side (operator
`agents.research_system_prompt` / tenant `DIGI_TENANT_CORPUS_MAP`), so the baseline
embed stays grounded without a client-controlled prompt surface. YAML that omits
`skin` still parses as catalog `base`. Product hosts (`digithings-ai-embed.yaml`,
`tenantb-embed.yaml`) keep `chrome.skin: digichat` with the digisearch / digivault
catalog (web_search is not on the digithings.ai catalog: the license has
no hosted-web-search scope; embed/popup session defaults the remaining tools ON). YAML `hosts` resolve for `/embed` first paint
(first-party / token rules unchanged). `ProductStockShell` does not mount a tool-catalog bar. Embed / modal / sidebar use
assistant-ui `ComposerTriggerPopover` (`unstable_useSlashCommandAdapter`)
instead; `/search` and `/vault` still arm `X-Digi-Force-Tool` when those ids
are in the catalog, and session toggles send `X-Digi-Disabled-Tools`
(catalog-allowlisted on the BFF). Disclosure modes still drive reasoning /
tool UI when those parts appear in the stream.

**Client container — pick a template (not docs-only):**

```bash
# Overlay on whatever YAML / DIGICHAT_EMBED_TENANTS you already run:
DIGICHAT_CHROME_SKIN=claude

# Or a complete baked file (shipped in the GHCR image):
DIGICHAT_CONFIG_PATH=/app/config/examples/skins/claude.yaml

# Or bind-mount your own:
#   ./digichat.yaml:/app/config/digichat.yaml:ro
DIGICHAT_CONFIG_PATH=/app/config/digichat.yaml
```

A YAML `deployment:` block (or `DIGICHAT_CHROME_SKIN` overlay) **is** the live
tenant. `/embed` first paint, `GET /api/embed/tenant-config`, and
`POST /api/chat` all resolve it. You do **not** need `DIGICHAT_EMBED_TENANTS`
for a single client container. Multi-tenant host registries still win when
the parent host is registered (token / first-party rules unchanged).

Thread templates (`base`, the five clones, `base-assistant-ui`) ship
`chrome.mode: embed` so `/` redirects to `/embed` and chat is
`POST /api/chat`. `react-ink.yaml` ships `chrome.mode: app` (not `embed`), so it
belongs with the layout templates (`webpage-assistant`,
`product-page-assistant`, `expo-react-native`) that own `/` rather than being
redirected to `/embed`; anonymous layout chat uses the same YAML
install. `welcome` (headline string, or `{ title, body }`) / `placeholder` /
`title` / `accent` from YAML are applied to the selected template at runtime.
`suggestions` is opt-in per deployment YAML; omit it for no starter chips
(the unconfigured baseline default still ships the template chips above). A bare `welcome: "…"`
string still means title-only.

### digichat CLI (Ink) — separate Node package

TTY client lives in `apps/digichat/cli` (`@digithings-ai/digichat-cli`). UI is
the official assistant-ui React Ink starter (`examples/with-react-ink`: status
bar, reasoning, `DiffView` / `apply_patch`, `LiveChecklist`). Live traffic uses
`useChatRuntime` + `AssistantChatTransport` against the **same** `POST /api/chat`
BFF (absolute URL). `--demo` keeps the starter’s scripted adapter. **Never**
import `ink` / `react-ink` from Next.js client modules.

```bash
cd apps/digichat/cli && npm install && npm run dev -- \
  --url http://127.0.0.1:3005 \
  --config ../config/examples/local-cli.yaml \
  --embed-token "$TOKEN"
```

When `--config` / `DIGICHAT_CONFIG` is set, startup **fails closed** unless
`cli.enabled: true`. Without a config path the binary still runs (YAML is
advisory for operators who skip `--config`).

**Deploy config import split:** Client surfaces import `@/lib/deploy-config` (schema / client projection / force-tool). The `node:fs` YAML loader is `@/lib/deploy-config/loader` and is imported only from server routes / instrumentation — never from `"use client"` modules.

**Env overlay:** secrets such as `DIGICHAT_EMBED_TOKEN` /
`DIGICHAT_HOST_<SLUG>_TOKEN`. `DIGICHAT_CHROME_SKIN` overlays `chrome.skin` on
the primary deployment (or every host when there is no `deployment` block).
`DIGICHAT_EMBED_TENANTS` JSON remains a **compat hydrate** into the same schema
until dogfood cutover. Tenants JSON may also set `"skin": "chatgpt"`. First-party
hosts (`digithings.ai`, `www.digithings.ai`, `tenantb.example.com`) default omitted
`skin` to `digichat` — live wrangler JSON that never set `skin` must not fall
through to catalog `base`.

**Tenants merge, one source (REF-4589):** when a host exists in BOTH the
deployment config and the `DIGICHAT_EMBED_TENANTS` registry, the loader merges
them once, so the request path reads one artefact. The merge key is the
**normalised** host (bare host / origin / host:port) - the same normalisation
`matchHostDeployment` uses - so a config key written as an origin merges with
the registry key for the same host instead of leaving two entries for one host
and a lookup that returns the registry-only duplicate.
`gate.lockSessionControls` is true when **either** source says true - a lock is
a restriction, so the merge never drops one. `models.available` is the tenant's
curated list when it is non-empty, else the deployment's list; `models.default`
and `models.allowPicker` follow the same precedence. **A tenant list and a catalog
policy are mutually exclusive**: when the tenant curates a list the merge drops the
deployment's `models.catalog`, because `applyModelCatalog` lets the catalog win
over a hand list ("the hand list is ignored") and pins the tenant's `default`
against a catalog that does not know it, which throws. The tenant's curation is
the more specific statement, and it is the same precedence
`withProductPickerDefaults` gives a hand-written list. The deployment's own
`models` fields are carried over, so a field added to `ModelsSchema` later is
not dropped by the merge. `gate.requiredPlanTier` keeps its own rule (#3662).
The client projection merges nothing: it consumes the already merged artefact
(`embed.models?.available ?? base.models.available`).

**One artefact per surface (REF-4589):** on the embed surface the request's
tenant decides BOTH the session lock and the model allowlist. In production the
tenant is `deploymentToEmbedTenant(matchHostDeployment(host, config))` - the
projection of the merged host deployment - so it carries the merged lock and the
merged model list, and the two can never disagree. The route never reads the
tenant registry directly. On the authenticated session surface there is no
tenant: the deployment config alone decides the allowlist (`dep.models`), and
the lock does not apply there - it is an embed-tenant control (REF-1210), not
a session gate.

**Client projection:** `toDigichatClientConfig` / `GET /api/deploy/chrome` strip
tokens, Foundry endpoints, MCP URLs, and consume URLs. Widget.js and the
dashboard popup merge chrome (labels/hotkeys) from that API.

**Default UI:** `ThreadSkinView` inside `ProductStockShell` against
`POST /api/chat`. Tool on/off is `/tools` only. `session_toggle_tool` refuses
and points at `/tools`. Force-tool values and model ids are catalog/allowlist-gated on the BFF
(fail closed).

**Product CSS isolation:** `(digichat)/globals.css` mirrors the `(baseline)` stock sheet (one mono face, Geist Mono) plus thin `product-chrome.css` for paywall/BYOK/attribution. `assistant-ui-cli.css`, digichat-ui `session.css`/`cursor.css`, and terminal-loader sheets load only via `chat-shell-cli.css` on `ChatShell` (`persistence: server`).

## 11. Docker & MCP Composition

### Docker Compose digichat profile

Activated with `--profile digichat` (or `make up-digichat` from repo root).

**`digichat-db`** service: `postgres:16-alpine`, container `digi-digichat-db`, binds
to `127.0.0.1:5433:5432` by default. Healthcheck: `pg_isready -U digichat -d digichat`.

**`digichat`** service: built from `digichat/Dockerfile` (Node.js 22 Alpine, three-stage
standalone build). Binds to `${DIGICHAT_PUBLISH_HOST:-127.0.0.1}:${DIGICHAT_PUBLISH_PORT:-3005}:3000`.
`depends_on` with healthcheck conditions for `digichat-db`, `digikey`, and `digigraph`.
Healthcheck: `curl -sf http://127.0.0.1:3000/api/health`.

### Environment variables

| Variable | Purpose | Required |
|---|---|---|
| `AUTH_SECRET` | Auth.js session JWT signing/encryption key | Yes |
| `AUTH_URL` | Public origin of digichat (OAuth redirect base) | Yes in production |
| `AUTH_TRUST_HOST` | Allow `X-Forwarded-Host` from reverse proxy (compose default `false`) | Only behind a trusted proxy |
| `AUTH_OIDC_ISSUER` | OIDC provider issuer URL | If using OIDC |
| `AUTH_OIDC_CLIENT_ID` | OIDC client ID | If using OIDC |
| `AUTH_OIDC_CLIENT_SECRET` | OIDC client secret | If using OIDC |
| `DIGICHAT_DEV_AUTH` | Enable dev password login (`1` = on). Refuses to start when combined with `NODE_ENV=production` | Dev only |
| `DIGICHAT_DEV_PASSWORD` | Dev password (default: `dev`) | Dev only |
| `DIGICHAT_LOCAL_AUTH_KEY` | Dev auto-sign-in key (non-production only) | Dev only |
| `DIGICHAT_CONFIG_PATH` | Path to digichat deployment YAML (default `/app/config/digichat.yaml`). Zod-validated at startup; fail closed on invalid content. | Optional |
| `DIGICHAT_EMBED_TOKEN` | Env overlay for `deployment.token` when omitted from the YAML file | Optional |
| `DIGICHAT_CHROME_SKIN` | Overlay `chrome.skin` (11 catalog ids or first-party `digichat`) for a client container without editing YAML | Optional |
| `DIGICHAT_REQUIRE_ROOT_AUTH` | Forwarded by the workers but not read by the app — it gates neither `/` nor `ChatShell`. Prefer `chrome.mode` + `auth` + `persistence` in deploy config | Unused by the app |
| `DIGIGRAPH_INTERNAL_URL` | digigraph base URL (default: `http://127.0.0.1:8000`) | Yes |
| `DIGIGRAPH_UPSTREAM_API_KEY` | Static Bearer to digigraph (fallback auth) | If not using digikey |
| `DIGIKEY_URL` | digikey base URL | If using digikey |
| `DIGIKEY_BFF_TOKEN` | BFF credential for digikey `bff_session` grant | If using digikey |
| `DIGICHAT_LICENSE_JWT` | Customer license JWT, inline (file var wins when both set). Never logged/returned | Licensed deploys |
| `DIGICHAT_LICENSE_FILE` | Path to a file containing only the license JWT (mounted secret). Wins over inline | Licensed deploys |
| `DIGIKEY_PUBLIC_KEY_PEM` | One or more concatenated SPKI PEMs for offline license verify (rotation list) | Licensed deploys |
| `DIGIKEY_ISSUER` | Expected license `iss` (default `http://127.0.0.1:8005`) | Licensed deploys |
| `DIGIQUANT_INTERNAL_URL` | digiquant base URL (health probe) | Recommended |
| `DIGITRACE_INTERNAL_URL` | digitrace base URL (health probe) | Recommended |
| `DIGISEARCH_INTERNAL_URL` | digisearch base URL (health probe) | Optional |
| `DIGICHAT_ENABLED_SERVICES` | Comma-separated active service IDs; unset defaults to all four (`digigraph,digisearch,digiquant,digitrace`), explicitly set to `""` to enable none | Optional |
| `DIGICHAT_DATABASE_URL` | PostgreSQL connection URL | For server persistence |
| `DIGICHAT_AUTO_MIGRATE` | Run Drizzle migrations on startup (`1` = on) | Docker recommended |
| `DIGICHAT_BOOTSTRAP_API_KEY` | Static machine API key (env bootstrap) | For machine clients |
| `DIGICHAT_BOOTSTRAP_TENANT_SLUG` | Tenant for bootstrap key (default: `default`) | If using bootstrap key |
| `DIGICHAT_DEFAULT_TENANT_SLUG` | Default tenant slug when DB unavailable | Production fallback |
| `DIGICHAT_TRACE_UI` | Disable trace stream (`0` = off, default on) | Optional |
| `DIGICHAT_MODEL` | digigraph model name (default: `digigraph-rag`) | Optional |
| `DIGICHAT_BASELINE_UPSTREAM` | Dev `/baseline` proxy target (allowlisted `https://digithings.ai/api/chat` only) | Dev only |
| `DIGICHAT_OPENWEBUI_FORMAT` | Opt-in Open WebUI format (`1` only). Default off; digichat sends `X-Response-Format: plain` | Optional |
| `DIGICHAT_WEB_SEARCH` | First-party web-search fallback (`1` = on): lets the BFF forward `X-Digi-Enable-Web-Search` for authenticated first-party chat (null `embedConfig`) when the browser asks. Tenant embeds still need `webSearch: true`; non-first-party tenants stay off unless enabled | Set `1` in deploy |
| `DIGICHAT_ENDPOINT_HOST_ALLOWLIST` | Comma-separated hosts for SSRF guard | Security hardening |
| `DIGICHAT_LEGACY_EMBED_ENABLED` | Enable legacy generic embed for **unregistered** hosts (`1` = on). **Defaults OFF** in code, `wrangler.toml`, compose, and `.env.example`; a stock deploy must set it explicitly. **Ignored when `DIGICHAT_EMBED_TENANTS` is configured** — those unregistered hosts are refused (503). Deprecated alias: `DIGICHAT_EMBED_ENABLED` | Optional |
| `DIGICHAT_EMBED_TOKEN` | Alternative to legacy flag: gate unregistered `/embed` on `X-Embed-Token` | Optional |
| `DIGICHAT_EMBED_TENANTS` | Optional JSON registry of embed tenants (see "Embed tenant registry & external backends"). Unset = no external embed tenants; first-party embeds behave exactly as before. Runtime-only — never pass as a Docker build-arg, it carries every tenant's secret `token` and build-args persist in image layer history / cloud-build logs (#1360). Each entry requires a `token` — the embed snippet passes it back as `?token=` / `X-Embed-Token`; a registered host alone is not sufficient authorization (#1339). | Optional |
| `DIGICHAT_EMBED_HOSTS` | Plain comma-separated embed-tenant hostnames, no secrets. Feeds `/embed` CSP `frame-ancestors` at **runtime** via `src/proxy.ts` (preferred over deriving hosts from `DIGICHAT_EMBED_TENANTS` when both are set — #1360). Optional seed list: `embed-hosts.txt` (not baked into the GHCR image). Never emits `frame-ancestors *`; fail-closed to first-party origins when unset/invalid. | Optional |
| `DIGICHAT_CHAT_RATE_LIMIT_MAX` / `_WINDOW_MS` | Shared per-`{tenantSlug}:{ownerUserSub}` chat rate limit (default 30/60000ms). Skipped when `guardrails.rateLimit` is false or the request carries `X-BYOK-Key` | Optional |
| `DIGICHAT_EMBED_IP_RATE_LIMIT_MAX` / `_WINDOW_MS` | Per-IP chat rate limit for anonymous `/embed` requests, in front of the shared bucket above (default 10/60000ms — must stay below `DIGICHAT_CHAT_RATE_LIMIT_MAX`). Same skip as the row above | Optional |
| `DIGICHAT_TRUSTED_PROXIES` | Comma-separated IP addresses/CIDRs whose stamped socket peers may supply `cf-connecting-ip` or `X-Forwarded-For`. Required for a Cloudflare Container release: set it to the container ingress or overlay peer the entrypoint logs on the first request (`x-digichat-peer-ip`), never Cloudflare's published edge ranges. The address is not in this repo. Unset, the entrypoint still stamps the socket and logs a startup warning. Guardrail and premium keys use that socket when it is the client. The embed limiter and trial quota follow develop (the raw trimmed `cf-connecting-ip`, then the raw trimmed first `X-Forwarded-For` hop, else `unknown`, including a value that is not an IP); a header-less request collapses the embed limiter onto `embed_ip:unknown` and the trial quota skips it. An unstamped peer header is never a key. The entrypoint always isolates Next on loopback and strips a caller-supplied peer header. A client disconnect destroys that loopback request so Next aborts the turn. | Required on the Cloudflare Container release |
| `DIGICHAT_POSTGRES_PASSWORD` | Postgres password (Compose default: `digichat`) | Change in production |
| `DIGICHAT_VERSION` | Version string returned in health response | Optional override. Unset/blank → `package.json` version. Cloudflare Container (`infra/docker/Dockerfile.digichat-cloudflare`) and the app image (`apps/digichat/Dockerfile`) bake it from `package.json` at image build (`ARG`/`ENV` + `/etc/digichat-version`). Not a dashboard secret. |
| `NEXTAUTH_SECRET` | Legacy Auth.js secret alias (same value as `AUTH_SECRET`) | If using legacy env |
| `NEXTAUTH_URL` | Legacy Auth.js URL alias (same value as `AUTH_URL`) | If using legacy env |

### Dockerfile stages

Three-stage build:
1. `deps` (node:22-alpine): `npm ci` from the root lockfile. `@digithings-ai/ui` (design + digichat-ui subpaths included) and `@digithings-ai/catalog` are unpacked from tarballs (`scripts/package_r5_image_inputs.py`), not copied as sibling trees.
2. `builder` (node:22-alpine): copies deps, unpacks those tarballs, copies `apps/digichat` and `config/byok-providers.json`, runs `next build`. `NEXT_TELEMETRY_DISABLED=1`. The product `chrome.skin: digichat` sheet lives in the package (`packages/ui/src/styles/chat-digichat.css`), so no gallery COPY is needed — the old `apps/reference/…/chatbot.css` COPY closed with WS1 (#3717).
3. `runner` (node:22-alpine): copies only `public/`, `.next/standalone/`, `.next/static/`. Adds `curl` for the Compose healthcheck. Runs as non-root `nextjs` user (uid 1001). `next.config.ts` sets `output: "standalone"` to enable this. Both this Dockerfile and `infra/docker/Dockerfile.digichat-cloudflare` write `/etc/digichat-version` from `package.json` (or `ARG DIGICHAT_VERSION`) and set `ENV DIGICHAT_VERSION`. The default push host is `registry.cloudflare.com`.

The standalone output is a self-contained Node.js server (`server.js`) with only production
dependencies. Image size is significantly smaller than a non-standalone build.

### Auto-migration

`src/instrumentation.ts` is a Next.js instrumentation module. When `NEXT_RUNTIME=nodejs`
(Node.js runtime, not edge) it runs, in order: `assertDevAuthDisabledInProduction()`
(`src/lib/startup-env-guards.ts` — throws when `NODE_ENV` is production-like
(`production`/`prod`, any case) and `DIGICHAT_DEV_AUTH=1`; see
"DIGICHAT_DEV_AUTH=1 risk in production"),
`initDigichatConfigAtStartup()`,
`initLicenseStateAtStartup()` (pure local RS256 license verification — never touches
the network, never throws, fail-open), and `startLicenseHeartbeat()` (24h sender plus
one immediate fire-and-forget attempt; unlicensed containers never start a timer).
The license step runs before the `DIGICHAT_AUTO_MIGRATE` early-return so it is not
skipped in the common case. When `DIGICHAT_AUTO_MIGRATE=1`, it then calls `runMigrate()`
which opens a single dedicated connection, runs all pending Drizzle migrations, and
closes. This runs once per process start, before the server accepts requests.

A `revoked` (heartbeat-learned) or `expired` (local `exp` + 5 min leeway) license
refuses product traffic with `503 license_revoked` / `503 license_expired` on
`POST /api/chat` (and the `POST /api/v1/chat` re-export) plus `POST /api/plan-proof`
only; auth, config, embed-tenant, health, and all other routes keep answering.

---

## 11. Phase 2+ Gaps & Roadmap

### OpenClaw gateway integration

digibot (`digibot/`) provides heartbeat, audit, and gateway functionality. digichat
currently has no integration with digibot. Planned work includes routing all chat
requests through an OpenClaw gateway for rate limiting, audit logging, and policy
enforcement at the BFF boundary.

### RAG document ingestion UI

There is no UI for uploading or managing documents for digisearch. Users can exercise
digisearch only indirectly via digigraph tool calls. A document ingestion panel (drag-
and-drop PDF/text → `POST /v1/ingest` on digisearch) would complete the end-to-end
RAG workflow from the browser.

### Fine-grained permission UI

The current multi-tenant model requires manual SQL to map OIDC subjects to tenants
(`INSERT INTO user_tenants`). An admin UI for tenant management, user provisioning,
and API key lifecycle (list, revoke, rotate) would be needed before digichat is
suitable for use by multiple distinct organizations.

### digibase credential brokering

`DIGICHAT_DATABASE_URL` is currently a raw PostgreSQL URL stored in an environment
variable. The ARCHITECTURE.md for the root project notes that the strategic direction
is to route chat DB credentials, checkpoints, and cache credentials through a
**digibase data-plane service** so that secrets live in one brokered place rather than
as raw URLs in every service. The `digibase/` directory currently ships only the
Python library. When digibase ships the HTTP credential broker, digichat should
replace direct `DIGICHAT_DATABASE_URL` with a digibase-issued short-lived credential.

---

## 12. Redesign Recommendations

The following are specific, actionable improvements ordered by estimated impact.

### (a) Replace direct `DIGICHAT_DATABASE_URL` with digibase credential broker

When digibase ships its credential broker, digichat should request a Postgres credential
from digibase using its digikey JWT rather than holding a permanent connection string.
This eliminates long-lived database credentials from the digichat environment entirely
and aligns with the platform-wide secret management direction. Until then, ensure
`DIGICHAT_POSTGRES_PASSWORD` is not the default `digichat` in any deployment.

### (b) Add conversation export (JSON/PDF) for audit trails

The quant copilot use case produces regulated outputs (backtest results, research
briefs). Users and compliance teams need exportable records of conversations. A
`GET /api/conversations/[id]/export?format=json|pdf` endpoint, combined with a
download button in the UI, would satisfy this requirement. JSON export is trivial
given the existing `GET /api/conversations/[id]` route; PDF requires a server-side
rendering step (e.g., `@react-pdf/renderer` or a headless browser).

### (c) Implement optimistic UI updates for message sending

Currently, the user message is appended to the UI only after `sendMessage` resolves
and `useChat` returns the updated messages array. For connections with any latency, the
UI is momentarily empty between submit and first response. Optimistically appending the
user message to the local display before the server confirms improves perceived
responsiveness significantly.

### (d) ~~Add rate limiting on `POST /api/chat` at BFF layer~~ — done; extend to distributed storage

Per-user/per-tenant rate limiting at the BFF (`checkBffRateLimit`, in-memory sliding
window) shipped, and #1251 added a per-IP layer in front of it specifically for the
shared anonymous `embed:anonymous` bucket (`checkEmbedIpRateLimit`). Both are
in-process (`BoundedTTLMap`), so — like digigraph's and digisearch's own limiters —
multiple digichat replicas would each enforce independently, multiplying the effective
limit by replica count. Moving to Redis-backed counters remains open if digichat scales
to multiple instances behind a load balancer.

The new `embed_ip:*` keys share the same 10,000-entry bounded map (`MAX_RATE_LIMIT_KEYS`
in `bff-rate-limit.ts`) as every other rate-limit key, including authenticated
`chat:*` buckets, and eviction is FIFO by insertion order (not LRU). An attacker who
can mint many distinct client IPs (only realistic when not actually behind Cloudflare —
see the trust-boundary note above) could cycle through enough of them to evict
legitimate entries, resetting their windows early. Impact is limiter degradation, not
an auth bypass; segmenting the two key spaces into separate bounded maps would close
this if it becomes a real concern.

### (e) Add streaming cancellation (AbortController from client to digigraph SSE disconnect)

The AI SDK `stop()` function terminates the browser-side SSE consumer, but the BFF
continues receiving and discarding chunks from digigraph until digigraph finishes or
times out. This wastes digigraph compute and BFF memory.

The fix: in `createdigigraphTraceStreamResponse`, create an `AbortController` before
the upstream `fetch`. Register a cleanup handler on the writable side of the UI message
stream (or use the `execute` writer's `onClose`/`onAbort` if exposed by AI SDK) to
call `controller.abort()`. digigraph will then receive a connection reset and can
cancel its LangGraph execution.

### (f) Add `X-Request-ID` propagation from BFF to digigraph for full trace correlation

The BFF already generates and forwards `X-Request-ID` to digigraph and includes it in
the response headers (`X-Request-Id`). The browser-side `ChatPanel` should read this
response header and attach it to subsequent `PUT /api/conversations/[id]` calls so
that the stored conversation has a trace of every `X-Request-ID` that produced each
assistant turn. This would enable linking a stored conversation message to a specific
digitrace trace span for post-hoc debugging.

Additionally, the BFF should log `X-Request-ID` at the start of every Route Handler
invocation (a one-line addition to each route file) so that structured server logs can
be correlated with digitrace spans without relying on the client to preserve the ID.
