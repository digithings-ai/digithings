# npm package consolidation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Before the end-of-year public publish, collapse digithings UI/design/brand packages into one `@digithings-ai/ui` release (subpaths), keep `@digithings-ai/catalog`, publish digiquant SSOT as `@digiquant-io/contract`, and stop shipping thin/orphan npm names. No external consumers yet — **no backwards compatibility**.

**Architecture:** Source of truth is Forgejo `digithings-ai/digithings` (`local` remote). Iterate with Forgejo PRs + local-ci; do not open GitHub PRs for this epic (see local-source-control). Physical fold into `packages/ui` (npm cannot publish sibling dirs). Live KPI / `perf-math` ownership is **out of scope** here — owned by the separate Nautilus/nav_risk thread (Forgejo digithings#9).

**Tech stack:** npm workspaces, TypeScript packages under `packages/*`, consumers in `apps/*` and `clients/*`.

**Decisions locked (Chris 2026-11-12):**
- Scope digithings: `@digithings-ai/*` everywhere
- Scope digiquant: `@digiquant-io/*` (e.g. `@digiquant-io/contract`), public
- One UI package with subpaths (design, brand, logo, banner, wordmarks, kit, digichat styles)
- No BC; EOY publish goal
- Prefer external/Nautilus for live performance math (separate review)

**Related open cutover PRs (do not block; rebase consumers later if needed):** digithings-web#2, digiquant-web#7, digithings-stack#24, digiquant-strategies#5.

---

## Target public set

| Package | Role |
|---------|------|
| `@digithings-ai/ui` | Single UI release — kit + design tokens/CSS + brand/hero + former digichat-ui |
| `@digithings-ai/catalog` | BYOK / OpenAPI / page-context (not UI) |
| `@digiquant-io/contract` | digiquant SSOT types; **no React / no `@digithings-ai/ui` dependency** |

**Not public:** `tui-frame`, `surface-config`, `durable-object-reconnect`, digiweb, apps, clients. Unpublish orphan registry names after fold (`perf-math`, standalone `digichat-ui`, `tui-frame`, old `@digithings-ai/contract` / `@digithings-ai/design` / `@digithings-ai/hero-banner`) — Chris runs `npm unpublish` when ready; agents prepare docs + stop republishing.

---

## File / package map

| Path | After consolidation |
|------|---------------------|
| `packages/ui/` | Sole digithings UI package; `name: @digithings-ai/ui`; exports for `.`, `./design/*`, `./hero-banner`, `./digichat-ui`, styles |
| `packages/ui/design/` (folded) | Removed after content moved under `packages/ui` (or thin private re-export stub deleted in same PR wave) |
| `packages/hero-banner/` | Folded into `packages/ui` |
| `packages/digichat-ui/` | Folded into `packages/ui` |
| `packages/catalog/` | `name: @digithings-ai/catalog` |
| `packages/contract/` | `name: @digiquant-io/contract`; drop `@digithings/ui` dep |
| `packages/tui-frame/` | Remain private workspace-only; never republish |
| `packages/brand/` | Stay assets (no package.json); consumed via ui/brand subpaths or digiweb |

---

### Task 1: Wave A — rename scopes + contract hygiene (no physical fold yet)

**Deliverable:** All workspace `package.json` names and in-repo imports use `@digithings-ai/*` / `@digiquant-io/contract`. Contract no longer depends on UI for types that belong in contract.

- [ ] Branch from `local/develop`: `chore/npm-scope-align`
- [ ] Rename `packages/{ui,design,hero-banner,digichat-ui,catalog,tui-frame,surface-config,durable-object-reconnect}/package.json` `name` → `@digithings-ai/<same>`
- [ ] Rename `packages/contract` → `@digiquant-io/contract`
- [ ] Update every workspace dependency and source import (`@digithings/…`, `@digiquant/contract`)
- [ ] Ensure `contract` does not import React or `@digithings-ai/ui` (move or inline any leftover KPI import; if blocked by perf-math thread, leave a TODO and keep build green without ui dep — prefer deleting the edge)
- [ ] `npm install` at root; run targeted package tests / app typecheck as available
- [ ] Commit, push `local`, open Forgejo PR → `develop`
- [ ] Report PR URL + head SHA

### Task 2: Wave B — fold `digichat-ui` into `ui` (smallest)

**Deliverable:** No `packages/digichat-ui`; exports live under `@digithings-ai/ui/digichat-ui` (and style subpaths).

- [ ] Branch `chore/npm-fold-digichat-ui` from updated develop
- [ ] Move source into `packages/ui` (e.g. `src/digichat-ui/` + styles)
- [ ] Add package exports mirroring old digichat-ui entrypoints
- [ ] Rewrite consumers; delete `packages/digichat-ui`
- [ ] Tests green; Forgejo PR

### Task 3: Wave C — fold `hero-banner` into `ui`

**Deliverable:** `@digithings-ai/ui/hero-banner` (+ `./definitions`, `./web`); delete `packages/hero-banner`.

- [ ] Same pattern as Wave B
- [ ] Preserve TUI + web definition entrypoints
- [ ] Forgejo PR

### Task 4: Wave D — fold `design` into `ui`

**Deliverable:** Design tokens/CSS under `@digithings-ai/ui/design/*` (and/or existing `./styles/*`); delete `packages/ui/design`.

- [ ] Move `packages/ui/design` tree into `packages/ui` without breaking CSS path consumers
- [ ] Update `ui` internal deps (remove workspace dep on design)
- [ ] Rewrite `globals.css` / `@import` paths across apps
- [ ] Forgejo PR

### Task 5: Wave E — publish config + unpublish checklist

**Deliverable:** Docs + scripts state what is public; checklist for Chris to unpublish orphans; no accidental publish of private packages.

- [ ] `publishConfig` / `private: false` only on `ui`, `catalog`, `contract`
- [ ] Doc in `packages/ui/README.md` (subpath map) + short note in `docs/repo-split` or ARCHITECTURE
- [ ] Unpublish checklist: `@digithings-ai/{design,hero-banner,digichat-ui,tui-frame,perf-math,contract}` after GitHub/Forge mirrors catch up
- [ ] Forgejo PR (can combine with Wave D if small)

### Task 6: Consumer follow-ups (split repos)

**Deliverable:** R3/R4 (and any GitHub private clones) import the umbrella names/subpaths.

- [ ] After Waves A–D merge on forge and promote if needed, bump digithings-web / digiquant-web deps and fix imports on their `develop` (separate Forgejo or GitHub PRs per repo routing)
- [ ] Do **not** merge the four existing cutover PRs from this epic unless Chris asks

---

## Out of scope

- Implementing Nautilus replacement for live KPI math (separate thread / digithings#9)
- Creating the `@digiquant-io` npm org (Chris)
- Running `npm unpublish` (Chris)
- Human-gated live trading / digikey paths

## Verification (each wave)

```bash
git fetch local develop
# from clean worktree on the wave branch
npm install
# package-level / app checks as exist:
npm run test --workspace @digithings-ai/ui   # or former name until Wave A lands
# plus affected app builds when CSS entrypoints move
```

## Rollback

Each wave is one Forgejo PR; revert that PR. No force-push to `develop`.
