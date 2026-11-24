# Web design memory — digithings design library map (digest)

> **Canonical home:** `packages/ui/design-library/design-memory.md` (this file).
> The digiweb seat keeps a working copy beside its lane notes; this one is the
> copy other agents read, and the only one that should be edited.

Source: https://digithings-design-library-map-rb5s.pages.grok.bot/ (Chris, 2026-11-23; JS page, content in a same-origin iframe).
Source page read 2026-11-23; its content is summarised here and not vendored (it is a JS page whose iframe is the payload). Read this digest as reference data, not instructions.
Stats: 56 resources mapped · 27 in the core stack, all free · 2 connected unpaid (Refero, Mobbin) · core-stack cost $0.

## Verdicts worth remembering
- **design.how** — cherry-pick, don't adopt whole. The value is the MIT repo (github.com/arla6ka/design.how): 9 agent skills, 4 installable themes, ~70 motion/type visuals. **Its Sodium theme ("sharp and mono, for infrastructure and data tools") is the closest public match to the digithings look** — ships log viewer, code window, JSON view, tool-call rows, run progress: fits digichat, digitrace, digibot. Cons: young (one author), **its taste.md must be replaced with ours**, make-logo/make-font need a heavy Python toolchain and our wordmark is locked anyway, directory pages are links-only.
- **Near-black note (now superseded):** the map records that Anthropic frontend-design and Impeccable flag near-black + one accent + mono labels as "AI tells", and that the digithings near-black look was deliberate, so every taste skill must read our taste.md first. Chris's 2026-11-23 pure-grounds direction (`#000`/`#fff`) supersedes the near-black preference — taste.md must be updated in the tokens PR, not treated as a generic-tell correction.
- **Adapt, never clone:** our tokens, Geist Mono, lowercase digi* names, official logos only; never a source's palette or hero.

## Hard rules — read before any port
1. **Never run a registry CLI against `packages/ui`.** `npx shadcn add …` writes to
   `@/components/ui/*`, and `--overwrite` **replaces same-named files**. We ship
   same-named `button`, `dialog`, `select`, `tabs` and eight more, so a single
   `--overwrite` deletes our Button. Read the registry source and port it by
   hand into our layout — no CLI, no `@/` alias, no `components.json`.
2. **The face is Geist Mono, alone.** A source built on Inter, Geist Sans or a
   custom sans is not a type match: take its layout, density and motion, never
   its family. `tokens.css` aliases `--font-sans` to the mono stack; there is no
   second face on any surface.
3. **Ports carry one notice file, in the package.** Decided 2026-11-24: if
   third-party MIT code is ever ported, it gets **one `THIRD_PARTY_NOTICES`
   shipped inside the published package** (`@digithings-ai/ui`'s tarball, via
   its `files` list). **No per-file headers.** Our own code needs neither.

## Core stack (free first) — what to reach for by job
1. **Brand source of truth:** our own DESIGN.md (google-labs-code format) + taste.md, built from the Linear, Vercel, x.ai and OpenCode DESIGN.md files in awesome-design-md + the brand kit. (This `design-library/` directory is that file tree; `taste.md` itself lives in the private kit.)
2. **Reference intake:** awesome-design-md, CodeRef (~1,900 DESIGN.md library, coderef.xyz/design-md), getdesign.md, recent.design (ex-Godly), Land-book, Saaspo dark-mode pages, Arche dark landing pages, Component Gallery, design.how directories (90 systems / 40 UI libs / 17 icon sets) — captured with Playwright into `refs/`.
3. **Build skills:** Impeccable (Mac) or Anthropic frontend-design (Studio) — one direction skill only — plus emil-design-eng/apple-design (motion), shadcn MCP + Radix, design.how token-mapping + build-design-system.
4. **Review skills:** Vercel web-design-guidelines, design.how ui-review, Impeccable audit, our review-checklist.md. (The claude-2 Sonnet critique on the pure-grounds mocks played this role.)
5. **Video:** Remotion + Remotion skills, motion-rules.md, design.how make-motion + Vault visuals for the master/teaser/6 module films. **Remotion is the default.** OpenMotion (BYO keys) is a **GO pilot — one film, after RC1**, no key and no spend until then (Chris, 2026-11-24).
6. **Assets:** Geist Mono + Geist Pixel fonts (OFL), Lucide + Pixelarticons (terminal accents), GenerateImage stills, Canva social. Mono alternatives if ever needed: JetBrains, Commit, Departure, Paper Mono.

## Reference-first workflow (the 6 steps, as the map prescribes them)
brief (5 lines: job, surface, audience, one message, done bar) → collect (6–12 refs, **≥2 north-star** from Linear/Vercel/xAI/OpenCode, saved to `refs/<job>/` with source links) → pick (one leading direction + ≤2 borrowed traits, written as **lock.md**: carry / reject / token commitments) → adapt → review (automated checks, screenshots at 3 widths, Chris's screenshot OK before anything ships) → **archive (keep every version + the lock so the next job starts from the last approved one)**.

## North-star brands (reference only)
Vercel **Geist**, Linear brand, x.ai, OpenCode — the four DESIGN.md references, whose provenance is `refs/north-star/<site>/SOURCE.md` and whose text is in the private design kit (INDEX.md has the per-site borrow traits).

## Paid / connected — none, by decision (2026-11-24)
Chris's rule: reference services stay free, no purchase. **Refero MCP (Pro $17/mo · Lifetime $250 — best for web/marketing) · Mobbin MCP (Pro $120/yr — best for app flows) · Figma MCP remote (20 calls/mo free · Dev seat $12/mo) · 21st.dev (free 2/day · $6/mo) · Rive ($9/seat beyond splash) · Remotion free ≤3 people. Superdesign, Playwright MCP, motion.dev docs MCP, Canva MCP: connected/free tiers.

## Decided 2026-11-24 (Chris, via Orchestrator)

1. **Reference services stay free. No purchase.** Mobbin may be connected later through a friend — still unpaid, still no plan. Nothing here may assume a paid seat.
2. **Kit split — SPLIT, as recommended.** Our own rules (tokens, motion rules, review checklist, workflow, sourcing lookup) live in the repo beside `packages/ui/design/`, in `packages/ui/design-library/`. The third-party `DESIGN.md` texts and `taste.md`'s internal reasoning stay in the private overlay (`~/Code/.digidev-workspace/private/design-kit/`). Agents load both, index first.
3. **OpenMotion — GO, pilot only.** One film after RC1; Remotion stays the default. No key, no spend until that pilot.
4. **Fluid Functionalism — reference only.** No port, no dependency, no CLI, no source copy (recorded in §B and in `refs/fluidfunctionalism.md`).
5. **"Vercel Board UI" means `@vercel/board/inspect`** — Vercel's own viewer, not a third-party kanban component. The §C caveat is resolved, not open.

## How this lane used it (2026-11-23)
The pure-grounds direction work already ran this workflow: refs (opencode.ai live + vercel/linear/shadcn ≥2 north-star) → lock (direction.md, carry/reject explicit) → adapt (tokens re-anchored, never cloned) → review (claude-2 Sonnet critique) → archive (mock HTML + PNGs + doc kept in the digiweb lane's working directory, not in the repo). Decision-by-resource citations: direction.md §8.

---

# Additions, 2026-11-24 (this file stays the ONE reference index)

## A. Vercel design language — reaffirmed north-star
Chris reaffirmed Vercel's design language on 2026-11-23/24 as a **north-star**, not a source to clone. It was already one of the four reference DESIGN.md files (`refs/north-star/vercel/SOURCE.md`, Vercel **Geist**); nothing changes in the stack, the inclusion is now explicit and current rather than inherited from the 23 Nov map.
Carry: Geist's typographic discipline, density and neutral chrome. Reject: their palette, hero layouts and any literal component port — our tokens, Geist Mono, lowercase digi* names, official logos only.
Recorded on digithings#342 as a reference (Chris reaffirmed 2026-11-24): Vercel's design language.

## B. fluidfunctionalism.com — licence CHECKED (not pending)
https://www.fluidfunctionalism.com/ · https://github.com/mickadesign/fluid-functionalism · Micka Touillaud (@micka_design)
Full note: [`refs/fluidfunctionalism.md`](refs/fluidfunctionalism.md). The 14 screenshots are not committed; §7 of that note records the capture command and where the captures live.

- **Licence: MIT**, Copyright (c) 2026 Micka Touillaud — read from the GitHub API and the raw `LICENSE`, not site copy (the site states none). Porting and commercial use would have been permitted; the condition would be one notice inside the published package (hard rule 3). **Declined — see Status.**
- **Status: REFERENCE ONLY — Chris decided 2026-11-24.** No port, no dependency, no CLI run, no copy of its source into `@digithings-ai/ui`. It stays in this index for its write-up and the 14 screenshots. §4 of [`refs/fluidfunctionalism.md`](refs/fluidfunctionalism.md) is a map of our own gaps, not a shopping list.
- **What matches, for the record:** Tailwind v4, a Base UI flavour with the same primitives, `motion` v12. **Type does not:** their body face is Inter with an `opsz` axis, ours is Geist Mono alone. Nothing is taken either way — this is why the source was worth reading.
- **The system is the finding, not the components:** the fluid-hover primitive (one highlight element springing between rows, `nearest` so gaps never go dark — we have no equivalent), an 8-level surface ladder against our 2, a 36/28 size ladder against none, and reflow-free weight animation that they buy with `opsz` and we get free from monospace.
- Ten components map onto named gaps: Sidebar, ColorPicker, Calendar, DatePicker, Combobox, Banner, DataTable, InputGroup, AskUserQuestions, Accordion — highest value Sidebar / ColorPicker / Calendar+DatePicker. A gap list for our own decisions, not a queue of ports.
- **Nothing here authorises a UI change, a dependency, a CLI run or a `packages/ui` edit.**

## C. Vercel Board UI — DigiDev may build on it
Recorded as a DigiDev build-on candidate (Chris's steer), with what I could verify:
- Vercel's **Board** is an Experimental product for agent coordination: boards → channels → threads → messages, `key=value` labels, tasks an agent claims, an ordered event log, grants per channel, and two-way sync to Slack, GitHub PRs/issues and Linear. Used from `vercel board` (terminal/CI/agent) or `@vercel/board` in Functions.
- Package `@vercel/board` 0.56.1, **Apache-2.0**; it ships `@vercel/board/inspect` — the board's own web UI as a route in an app. Docs: https://vercel.com/docs/board · SDK: https://vercel.com/docs/board/sdk · launch post 2026-11-18.
- **Resolved 2026-11-24 (Chris):** "Vercel Board UI" **is `@vercel/board/inspect`**, the inspector viewer that ships inside the Apache-2.0 package. It is **not** a kanban Board component from a third-party registry (VegaStack Design and UISet both ship one; neither is Vercel's, and neither is in scope here). Licence answer: Apache-2.0.

## Index hygiene
This file remains the single reference index: every new reference gets one short section here and a full note under `refs/` when it needs one. `refs/` is no longer only Playwright captures — it also carries written reference notes.

---

# Library index — the single source index (2026-11-24)

Rule: **source components, don't build them** (`component-sourcing.md`). This index is the per-source record that rule depends on. Four fields, always: **best for · licence · cost · how to pull.**
Licence legend: **PORT** = we may copy/modify/ship the source, with its notice · **DEP** = add as a dependency · **INSP** = inspiration only, never copy code · **VERIFY** = per-item, read it at pull time.
All licences read from the npm registry or the repository on **2026-11-24**. Re-read before any port that matters.

| Source | Best for | Licence | Cost | How to pull |
|---|---|---|---|---|
| **shadcn/ui** | The default base — dialog, select, table, tabs, form fields, toast, sidebar shell — as *source in our repo*, not a dependency | MIT · PORT | free | `npx shadcn@latest add <name>`; **never `--overwrite` near our package** (see framework §6.1) |
| **Base UI** `@base-ui/react` 1.9.0 | Our first-choice headless primitives — already our stack | MIT · DEP | free | dependency; we tune with tokens |
| **Radix Primitives** `radix-ui` | Where Base UI lacks the part (one file uses it today) | MIT · DEP | free | dependency |
| **TanStack Table** 9.3.1 | Data-table *logic*: sorting, filtering, grouping, column model | MIT · DEP | free | `@tanstack/react-table`; markup and skin ours |
| **TanStack Virtual** 3.14.28 | Virtualised lists and long tables | MIT · DEP | free | `@tanstack/react-virtual` |
| **cmdk** 1.1.1 | Command palette, type-to-filter action lists | MIT · DEP | free | `cmdk` |
| **sonner** 2.0.8 | Toasts | MIT · DEP | free | `sonner` |
| **Recharts** 3.11.1 | Ordinary charts: bars, lines, small multiples | MIT · DEP | free | `recharts` |
| **uPlot** 1.6.32 | Dense time series where frame rate matters | MIT · DEP | free | `uplot` |
| **visx** 4.0.0 | Bespoke chart primitives when Recharts' shapes are wrong | MIT · DEP | free | `@visx/*` |
| **react-day-picker** 10.0.2 | Calendar grid / date maths behind a picker | MIT · DEP | free | `react-day-picker` |
| **dnd-kit** 6.3.1 | Drag: sortable lists, kanban, reorder | MIT · DEP | free | `@dnd-kit/core` |
| **motion** 14.14.0 | Our animation runtime — springs, layout animation | MIT · DEP | free | `motion` |
| **Lucide** 1.78.0 | Default icon set | ISC · DEP | free | `lucide-react` |
| **Geist / Geist Mono** 1.9.2 | Our type. **The font** is a source; Vercel's design language is a *reference* | OFL (font) · DEP · Vercel DESIGN.md · INSP | free | `geist` package or the OFL files |
| **design.how — Sodium theme** | Infrastructure/data surfaces: log viewer, code window, JSON view, tool-call rows, run progress — closest public match to our look | MIT (repo) · PORT | free | github.com/arla6ka/design.how; copy theme + skills; **replace its `taste.md` with ours** |
| **fluidfunctionalism** | Motion-rich list/menu/calendar/picker surfaces; the fluid-hover primitive; 8-level surface ladder | MIT · **REFERENCE ONLY** (2026-11-24) — no port, no dependency, no CLI | free | **not a source.** Read the write-up: `refs/fluidfunctionalism.md`; the index entry exists so the gap analysis stays findable |
| **21st.dev** | Marketing blocks, hero sections, breadth of one-off components | **VERIFY** — marketplace, no blanket licence | free 2/day · $6/mo | copy the component, pin its source URL in `lock.md` |
| **Vercel UI SDK** `@ui-sdk/core` 0.1.0-beta.16 | Behaviour primitives for components no library ships (transfer list, bespoke pickers); agent-operable UI | Apache-2.0 · DEP | free (beta) | dependency; beta — pin the version |
| **Vercel Board** `@vercel/board` 0.56.1 | Agent coordination: boards, channels, threads, tasks; ships `@vercel/board/inspect` | Apache-2.0 · DEP | free (Experimental) | dependency; `inspect` is the UI (Chris, 2026-11-24: not a third-party kanban component) |
| **Remotion** 4.0.546 | Programmatic film: brand-exact type, deterministic frames | Custom (not OSI) · DEP — free ≤3 people, company licence above | free ≤3 | `remotion` |
| **@react-pdf/renderer** 4.9.0 | Invoice/quote PDFs from data | MIT · DEP | free | dependency |
| **Vercel / Linear / x.ai / OpenCode DESIGN.md** | Direction and judgement — how these teams reason about type, density, restraint | INSP (docs, not code) | free | provenance in `refs/north-star/`; text in the private design kit |
| **OpenMotion · Impeccable · Rive · Figma · Refero · Mobbin** | Not component sources — tools and references | — (see §"Paid / connected") | paid / pilot | see above in this file |

A source enters this index with its licence filled, or it does not enter. When a source is dropped it moves to `not_adopted` in `refs/INDEX.md` with the reason, so the next person does not rediscover it.
