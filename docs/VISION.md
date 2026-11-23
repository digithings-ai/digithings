# digithings Vision

**Last reviewed:** 2026-06-14
**Status:** living document — source of truth for product direction. Implementation detail belongs in `ARCHITECTURE.md`, component `DIGIxxx.md` files, and ADRs under `docs/adr/`.

> **Per-module vision & roadmap:** see [`docs/vision/`](vision/README.md) for one document per module (positioning, current state, 12-month roadmap, open vs. proprietary split).

## One-liner

digithings is an **open-core modular agentic stack** for conversational agents that research, search, analyze, and act — with a flagship vertical in **quantitative finance**. The same components power client solutions, internal products, and the open ecosystem.

## Why this exists

AI-solutions work today is either:
- **Too shallow** — thin wrappers over a single model, no retrieval, no execution, no audit.
- **Too bespoke** — every engagement rebuilds orchestration, search, auth, and deployment from scratch.

digithings is the middle path: a set of **composable, open-core components** (`digigraph`, `digisearch`, `digiquant`, `digichat`, `digikey`, `digibot`, `digitrace`, `digibase`, `digillm`, `digifetch`, `digidev`) that snap together into a running stack for any given client, product, or research project. Each engagement becomes a thin **configuration layer** over the shared platform — not a rewrite.

## Product surfaces

Two public domains, plus a developer-tooling product line.

### `digithings.ai` — ecosystem home
- **Marketing site** (current `website/`) — landing, components, open-source story, case studies.
- **Embedded digichat** at `digithings.ai/chat` (path-routed per [ADR-0018](adr/0018-digichat-path-routing.md), not a `chat.` subdomain) — user brings their own API key (or uses a metered tier), chats against an index of digithings documentation and high-level component READMEs. Acts as a **"discover the ecosystem"** guide: prospects can ask "I need X, which digithings components solve it?" and get grounded answers.

### `digiquant.io` — financial AI hub
- **digiquant product** — algorithmic strategy generation, backtesting, optimization, broker connections, deployment.
- **dashboard** — the human-facing dashboard (`apps/dashboard`) for digiquant's finance sub-graph trio. research now lives inside `digiquant` as `digiquant.dashboard` (see ADR-0014, ADR-0015); the three sub-graphs are:
  - **research** — high-level fundamental/research engine; runs daily batch research, structured outputs, DB-persisted.
  - **portfolio** — portfolio deliberation (bull/bear theses, risk debate) with a **human approval gate** before any execution.
  - **execution** — chat-based strategy development; a quant researcher's interactive strategy workbench inside digichat.
- Tiering and posture:
  - **Execution layer** — research/portfolio biases feed digiquant strategies (research → live orders is the commercial, human-gated path).
  - **Tiering** — free tier: daily batch research across shared domains; paid tier: user-level preferences, prompts, portfolios, custom domains.
  - **Embedded digichat** — navigation + research Q&A inside the dashboard UI.

### Client and pilot projects
Stored under `projects/` (confidential — never pushed to public remotes). Each is a **digithings Project** (see ADR-0001): a thin config-driven composition of components.

Current and near-term:
- **Client pilot** — POC with external client, digigraph + digisearch over a unified content index (emails, Teams, SharePoint). First pilot; template for future engagements.

### digidev — agentic-coding workflow kit
A drop-in product line that layers a versioned profile interview, a structured task playbook, a dry-run/apply/undo consent flow and a git-backed store onto any codebase so AI coding agents (Claude Code, Copilot, Cursor) work consistently. A 4-dimension scoring gate, PreToolUse guardrails and existing-tool connectors (Jira, Linear, Slack, Supabase, and more) are planned, not shipped. This monorepo dogfoods it: the playbook, store, profile interview and `verify` checks are digidev. Open core, with premium agents and skills as paid add-ons.

## Core concept: the digithings Project Spec

> **A digithings "project" is a declarative manifest (`config.yaml` + per-index YAMLs) plus a thin `docker-compose.yml` that composes published digithings component images.**

This is the generalization of the client pilot pattern. It lets us:
- Spin up a new client engagement in hours, not weeks.
- Keep component code in the monorepo; keep project-specific config out-of-tree or under `projects/`.
- Version components independently from projects.
- Ship the same stack on a laptop, a single VM, or Kubernetes with no code change.

See **ADR-0001: digithings Project Spec** for the formal definition and **ADR-0002: Domain Unification** for how the public surfaces map onto the two domains.

## Composition map

```
                          ┌─────────────────────────┐
    digithings.ai ───────▶│  Marketing site         │
                          │  (website/, static)     │
                          └───────────┬─────────────┘
                                      │ link / embed
                          ┌───────────▼─────────────┐
                          │  digichat               │
                          │  (digichat/, Next.js)   │
                          └───────────┬─────────────┘
                                      │ BFF
                          ┌───────────▼─────────────┐
                          │  digigraph              │
                          │  (orchestration)        │
                          └─┬──────────┬────────────┘
                            │          │
              ┌─────────────▼─┐    ┌───▼───────────┐
              │  digisearch    │    │  digiquant    │
              │  (RAG/search) │    │  (Nautilus)   │
              └────────────────┘    └──────┬────────┘
                                           │ dashboard sub-graphs
                                  ┌────────▼────────────┐
                                  │  research / portfolio /   │
                                  │  execution             │
                                  └─────────────────────┘

    digiquant.io ────▶  digiquant product UI
       dashboard    ────▶  research + portfolio + execution dashboard (apps/dashboard)
                          └─▶ digigraph ──▶ digisearch / digiquant (execution, human-gated)

    projects/client-pilot ──▶  digigraph + digisearch (no digiquant)
    projects/<next> ──▶  any subset, via Project Spec

    digidev ──────────▶  drop-in agentic-coding kit (tasks, scoring, guardrails)
```

Cross-cutting:
- **digikey** — auth for every service-to-service and user-to-service call.
- **digitrace** — tracing/observability across all components.
- **digibot** — heartbeat, audit, deployment gateway for 24/7 agent work.
- **digibase** — shared HTTP/audit library; future credential broker for multi-tenant deployments.
- **digillm** — provider-agnostic LLM client/routing library; the single home for LLM code, superseding the in-tree `digigraph.llm` module.
- **digifetch** — shared web-scraping / headless-fetch engine (retry/backoff, rate limiting, browser lifecycle).

## Strategic posture

- **Open core.** Components MIT/Apache; client-specific configuration and deployment stay private under `projects/`.
- **Consultancy + product.** Revenue from (a) client engagements using the stack as the delivery vehicle, and (b) hosted products (digiquant, research) that dogfood the stack.
- **Hedge-fund-in-a-box is the flagship** but not the only shape — RAG, document search, and general agent workflows share the same substrate.
- **Financial tier gets the highest bar.** Security ≥8, Accuracy ≥9, human gates before live trades — these are non-negotiable for digiquant/research and raise the quality floor for everything else.

## What this document is not

- Not an implementation plan — see `ROADMAP.md`.
- Not an architecture reference — see `ARCHITECTURE.md` and each `DIGIxxx.md`.
- Not a backlog — see the GitHub Project and `docs/agent-backlog/`.

## Strategic decisions

**Last updated:** 2026-06-14.

### research tiering — hybrid

- **Free tier:** daily batch research across shared domains, public outputs, no customization.
- **Paid seats:** flat monthly subscription unlocks user-level preferences, custom prompts, custom domains, portfolio tracking, research-embedded digichat.
- **Metered API:** developer/programmatic access priced per research run or per token, for users who want to integrate research output into their own systems.

Seat pricing and metered unit cost are TBD — will be nailed down when Phase 5 planning starts or when the first prospect asks.

### `digithings.ai/chat` launch — BYOK + small metered guest tier

- **Primary path:** bring-your-own-key. User pastes an OpenAI/Anthropic/etc. key, stored client-side only, never server-persisted. Verified by code review.
- **Guest tier:** a small metered pool behind the "Try it now" button on `digithings.ai`. Strict rate limits per IP/session (exact limits TBD). Funded as a marketing expense, not a revenue line.

The BYOK requirement from ADR-0002 stands: zero server-side persistence of user API keys. The metered guest pool uses a separate, digithings-owned key never exposed to the client.

### Open-source vs. managed — core open, some premium closed

- **Open core** (MIT/Apache): `digigraph`, `digisearch`, `digiquant` (backtest/optimize only), `digichat`, `digikey`, `digibot`, `digitrace`, `digibase` (single-tenant library), `digillm`, `digifetch`, `digidev` (kit core; premium agents/skills closed).
- **Closed / commercial:** the finance sub-graph *implementations* — research cycles, portfolio deliberation, execution strategy execution (research → live orders); multi-tenant digibase credential broker; managed hosting of digithings Projects; premium digidev agents/skills; any client-specific IP developed under `projects/`.
- **Consultancy** stays its own revenue line, independent of the open/closed split.

The exact boundary evolves. Guardrail: anything that's a meaningful moat for the commercial product (execution, multi-tenancy, hosting) can be closed; anything a user could reasonably want to self-host for their own agent work stays open.

### Incorporation — after 2–3 paying clients and some MRR

- Hold off on incorporation until there's demonstrated market demand — 2–3 paying clients and visible recurring revenue.
- The client pilot is the first pilot; its conversion to a paid engagement is the clock-start for this decision.
- Jurisdiction (Delaware C-corp vs Canadian Inc. vs other) is deferred until incorporation is the next action. When that time comes, choice will be driven by where the paying customers are and where investors (if any) want to see the entity.

## Open questions

- research seat price point and metered unit cost (defer to Phase 5 planning).
- Guest-tier rate limits on `digithings.ai/chat` (defer to Phase 3b implementation).
- Exact list of "closed" components — only the finance sub-graph implementations + multi-tenant digibase + hosting + premium digidev add-ons are committed today; others may migrate into the closed column as commercial value becomes clear.
- Library extraction is uneven: `digillm` and `digifetch` have shipped as standalone open-core libraries, while `digilink` (connector/protocol layer) and `digistore` (storage abstraction) remain designed-but-unshipped — their functions still live inside individual services for now.
