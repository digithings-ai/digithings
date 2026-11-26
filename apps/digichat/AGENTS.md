# Agent Guide: digichat

## Purpose

digichat is the user-facing interface to the digithings ecosystem. It is a Next.js 16 App Router application acting as a **Backend-for-Frontend (BFF)**: the browser never calls digigraph or any Python service directly. All LLM calls, auth token exchanges, and upstream probes run in Next.js Route Handlers on the server.

---

## Read First

In this order, before writing any code:

1. [`ARCHITECTURE.md`](ARCHITECTURE.md) — full capability matrix, module map, API surface (all route handlers), auth flow, DB schema, streaming behavior
2. [`../../docs/architecture/digichat-modular-frontend.md`](../../docs/architecture/digichat-modular-frontend.md) — modular frontend; digigraph digithings path; Foundry client adapter
3. **[`../../docs/digichat/SKIN-GALLERY.md`](../../docs/digichat/SKIN-GALLERY.md) — for any UI work.** The single centralized surface: every skin on one backend, with the skin registry, the selector chrome, the feature/prefs wiring, how to add a skin, and the gotchas that make a skin render wrong. Start here before touching a skin.
4. `node_modules/next/dist/docs/` — **required** before writing any Next.js code; this version has breaking changes from prior releases (path inside installed dependencies, not a committed file)
5. [`../../AGENTS.md`](../../AGENTS.md) — non-negotiable stack-wide rules
6. `../../ROADMAP.md` — OpenClaw integration and RAG ingestion UI are Phase 2; do not build them now (see `docs/VISION.md` for the current plan)
7. `../../docs/agent-backlog/` — current task queue lives on GitHub Project #1; see `docs/agents/AGENT_WORKFLOW.md`

---

## Pre-Flight Checklist

Before making any change to `apps/digichat/`:

- [ ] Read `ARCHITECTURE.md` sections for the area you're touching (auth, chat route, conversations, ecosystem, DB schema)
- [ ] Run `npm run test` from `apps/digichat/` — passes before and after
- [ ] Run `npm run lint` from `apps/digichat/` — zero errors
- [ ] Confirm browser **never** holds a digigraph JWT or `DIGIKEY_BFF_TOKEN` — all upstream auth is server-side only
- [ ] Confirm `isAllowedServiceUrl()` is called on any user-supplied endpoint URL before fetching it (SSRF guard)
- [ ] Confirm `AUTH_SECRET` / `NEXTAUTH_SECRET` never appears in client bundle or API responses
- [ ] Confirm any new API route requires `requireDigiChatAuth()` unless it is explicitly public or self-authenticating (public: `GET /api/health`, `GET /api/deploy/chrome`, `GET /api/embed/tenant-config`, dev-only `POST /api/baseline-chat`; self-authenticating: `POST /api/plan-proof` embed token, `/api/ecosystem/config` session, `GET /api/mcp/oauth/callback` OAuth state, `GET /api/trial/{id}/chat-readiness` trial bearer token forwarded to Apollo)
- [ ] Confirm `DIGICHAT_AUTO_MIGRATE=1` behavior in `src/instrumentation.ts` is not bypassed for production

---

## Non-Negotiable Rules

Beyond root `AGENTS.md`:

- **No PII masking on the storage, prompt or tool path: the invite link is the only access gate (the maintainer, 9 Oct, reaffirmed 16 Oct).** tenantb and Zammad ticket text is stored and shown as written; do not add a masker to a prompt, a stored payload or a tool result. **One exception, added 27 Oct: private mode** (`/private`, `?private=1`). It is a per-tenant, per-session, opt-in instruction that asks the model to use stand-ins *in its replies* so a demo transcript can be shown to the client it is about. It changes no stored text and no tool result. The only prompt change is its own instruction, sent as a separate user message immediately before the typed turn so the tool query stays the typed text. It is **not** a substitute for the invite gate. Anything broader needs the maintainer.

- **BFF pattern is non-negotiable**: No digigraph URL, digikey token, or upstream service credential may ever reach the browser. All upstream calls go through Next.js Route Handlers.
- **Auth on every route except the documented few**: Every `src/app/api/` route handler must call `requireDigiChatAuth()`, except the intentionally public routes (`GET /api/health`, `GET /api/deploy/chrome`, `GET /api/embed/tenant-config`, dev-only `POST /api/baseline-chat`) and the self-authenticating ones (`POST /api/plan-proof` embed token, `/api/ecosystem/config` `auth()` session, `GET /api/mcp/oauth/callback` OAuth state cookie, `GET /api/trial/{id}/chat-readiness` trial bearer token, judged by Apollo).
- **SSRF guard on ecosystem endpoints**: Any user-supplied service URL must pass `isAllowedServiceUrl()` before being fetched. Never construct a fetch URL from raw user input.
- **No raw Next.js version assumptions**: Next.js 16 App Router has breaking changes. Read `node_modules/next/dist/docs/` before writing route handlers, server actions, or middleware.
- **Machine keys are bcrypt-hashed in Postgres**: `digi_live_…` API keys are stored hashed. Never store or log raw machine key material.
- **Session token never in responses**: `AUTH_SECRET` encrypted session cookie must not be re-surfaced in API responses or logged. `X-Digichat-Session` header carries only a stable opaque UUID — not the session token itself.
- **Dev auth gates are `DIGICHAT_DEV_AUTH=1` and `DIGICHAT_LOCAL_AUTH_KEY`, not `DIGICHAT_ALLOW_DEV_GLOBAL`** (no such variable exists). `assertDevAuthDisabledInProduction()` in `src/lib/startup-env-guards.ts` throws when `NODE_ENV=production` and `DIGICHAT_DEV_AUTH=1`. It runs from `register()` in `src/instrumentation.ts` and from `devProvider()` in `src/auth.ts`, so the dev password provider cannot register in production. The local-bootstrap provider is gated on `DIGICHAT_LOCAL_AUTH_KEY` and `NODE_ENV !== "production"` (`src/auth.ts`). Do not weaken either guard.
- **Drizzle migrations are additive**: New columns must be nullable or have a default. Never drop a column from an existing migration file — write a new one.
- **OpenClaw and RAG ingestion UI are Phase 2**: Do not scaffold, stub, or add routing for channel integrations or document upload UI without explicit phase scope.

---

## Test Commands

```bash
# From digichat/ directory
npm run test          # Vitest unit tests
npm run lint          # ESLint
npm run build         # Type-check + production build (catches type errors)

# Database operations (requires DIGICHAT_DATABASE_URL)
npm run db:migrate    # Run pending Drizzle migrations
npm run db:seed       # Seed dev data
npm run db:create-key -- <tenant_slug> <key_name>  # Create machine API key

# Dev server
make digichat-dev     # Start Next.js dev server (from repo root)

# Full unit suite (from repo root)
make test-unit
```

---


---

## More

Extension patterns, anti-patterns, and integration boundaries live in [`ARCHITECTURE.md`](ARCHITECTURE.md). Update that doc when changing interfaces or behavior.

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->
