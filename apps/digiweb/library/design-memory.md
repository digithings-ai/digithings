# Web design memory — digithings design library map (digest)

> **Canonical home:** `apps/digiweb/library/design-memory.md` (this file).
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
3. **Ports carry their notice.** The mechanism is under DECISION (one
   `THIRD_PARTY_NOTICES` in the `@digithings-ai/ui` tarball plus a header on each
   ported file). Do not port third-party source until it is answered; our own
   code needs no per-file header.

## Core stack (free first) — what to reach for by job
1. **Brand source of truth:** our own DESIGN.md (google-labs-code format) + taste.md, built from the Linear, Vercel, x.ai and OpenCode DESIGN.md files in awesome-design-md + the brand kit. (This `library/` directory is that file tree.)
2. **Reference intake:** awesome-design-md, CodeRef (~1,900 DESIGN.md library, coderef.xyz/design-md), getdesign.md, recent.design (ex-Godly), Land-book, Saaspo dark-mode pages, Arche dark landing pages, Component Gallery, design.how directories (90 systems / 40 UI libs / 17 icon sets) — captured with Playwright into `refs/`.
3. **Build skills:** Impeccable (Mac) or Anthropic frontend-design (Studio) — one direction skill only — plus emil-design-eng/apple-design (motion), shadcn MCP + Radix, design.how token-mapping + build-design-system.
4. **Review skills:** Vercel web-design-guidelines, design.how ui-review, Impeccable audit, our review-checklist.md. (The claude-2 Sonnet critique on the pure-grounds mocks played this role.)
5. **Video:** Remotion + Remotion skills, motion-rules.md, design.how make-motion + Vault visuals for the master/teaser/6 module films; OpenMotion (BYO keys) as a possible pilot.
6. **Assets:** Geist Mono + Geist Pixel fonts (OFL), Lucide + Pixelarticons (terminal accents), GenerateImage stills, Canva social. Mono alternatives if ever needed: JetBrains, Commit, Departure, Paper Mono.

## Reference-first workflow (the 6 steps, as the map prescribes them)
brief (5 lines: job, surface, audience, one message, done bar) → collect (6–12 refs, **≥2 north-star** from Linear/Vercel/xAI/OpenCode, saved to `refs/<job>/` with source links) → pick (one leading direction + ≤2 borrowed traits, written as **lock.md**: carry / reject / token commitments) → adapt → review (automated checks, screenshots at 3 widths, Chris's screenshot OK before anything ships) → **archive (keep every version + the lock so the next job starts from the last approved one)**.

## North-star brands (reference only)
Vercel **Geist**, Linear brand, x.ai, OpenCode — the four DESIGN.md files already mirrored in `refs/north-star/` (INDEX.md has the per-site borrow traits).

## Paid / connected, no plan
Refero MCP (Pro $17/mo · Lifetime $250 — best for web/marketing) · Mobbin MCP (Pro $120/yr — best for app flows) · Figma MCP remote (20 calls/mo free · Dev seat $12/mo) · 21st.dev (free 2/day · $6/mo) · Rive ($9/seat beyond splash) · Remotion free ≤3 people. Superdesign, Playwright MCP, motion.dev docs MCP, Canva MCP: connected/free tiers.

## Map's open decisions for Chris (not this lane's to decide; recorded only)
1. Pay for one reference service or stay free (Refero Lifetime vs Mobbin Pro).
2. Where the Mac copy of the kit lives: digithings repo or digidev template.
3. Whether to pilot OpenMotion for the next module-film pass.

> All three moved into the morning batch as **DECISIONs with recommendations** on 2026-11-24 (digiweb → Orchestrator). Recorded here only; this lane does not decide them.

## How this lane used it (2026-11-23)
The pure-grounds direction work already ran this workflow: refs (opencode.ai live + vercel/linear/shadcn ≥2 north-star) → lock (direction.md, carry/reject explicit) → adapt (tokens re-anchored, never cloned) → review (claude-2 Sonnet critique) → archive (mock HTML + PNGs + doc kept in the digiweb lane's working directory, not in the repo). Decision-by-resource citations: direction.md §8.

---

# Additions, 2026-11-24 (this file stays the ONE reference index)

## A. Vercel design language — reaffirmed north-star
Chris reaffirmed Vercel's design language on 2026-11-23/24 as a **north-star**, not a source to clone. It was already one of the four mirrored DESIGN.md references (`refs/north-star/`, Vercel **Geist**); nothing changes in the stack, the inclusion is now explicit and current rather than inherited from the 23 Nov map.
Carry: Geist's typographic discipline, density and neutral chrome. Reject: their palette, hero layouts and any literal component port — our tokens, Geist Mono, lowercase digi* names, official logos only.
Recorded on digithings#342 as a reference (Chris reaffirmed 2026-11-24): Vercel's design language.

## B. fluidfunctionalism.com — licence CHECKED (not pending)
https://www.fluidfunctionalism.com/ · https://github.com/mickadesign/fluid-functionalism · Micka Touillaud (@micka_design)
Full note: [`refs/fluidfunctionalism.md`](refs/fluidfunctionalism.md). The 14 screenshots are not committed; §7 of that note records the capture command and where the captures live.

- **Licence: MIT**, Copyright (c) 2026 Micka Touillaud — read from the GitHub API and the raw `LICENSE`, not site copy (the site states none). **Direct porting and commercial use are permitted.** The condition: the copyright + permission notice must ship in copies and substantial portions, i.e. a `NOTICE`/third-party file **inside the published `@digithings-ai/ui` tarball** plus a header on ported files. Our "root LICENSE is enough, no per-file headers" rule covers our own Apache-2.0 code and does not cover third-party MIT source — decided before anyone ports, not after.
- **Fit:** Tailwind v4 (same), Base UI flavour (ours is Base UI first — take the `base/` flavour), `motion` v12 (same library, springs vs our durations). **Type is not a fit:** their body face is Inter with an `opsz` axis; ours is Geist Mono alone (`--font-sans` aliases the mono stack). Take their layout and motion, not their family — and note that on a monospaced face a weight change cannot reflow, so the `opsz` trick they need is unnecessary here.
- **Do not install it with the shadcn CLI.** `--overwrite` replaces same-named files and our `button`, `dialog`, `select`, `tabs` + 8 more are same-named. Port by reading source. (Hard rule 1 above; the checklist enforces it.)
- **Worth more than the ten components is the system:** the fluid-hover primitive (one highlight element springing between rows, `nearest` so gaps never go dark — we have no equivalent), an 8-level surface ladder against our 2, a 36/28 size ladder against none, and reflow-free weight animation that needs only `opsz`.
- Ten components mapped to named gaps: Sidebar, ColorPicker, Calendar, DatePicker, Combobox, Banner, DataTable, InputGroup, AskUserQuestions, Accordion — highest value Sidebar / ColorPicker / Calendar+DatePicker.
- **Reference only. No UI change, no dependency, no CLI run, nothing touched in `packages/ui`** without a DECISION.

## C. Vercel Board UI — DigiDev may build on it
Recorded as a DigiDev build-on candidate (Chris's steer), with what I could verify:
- Vercel's **Board** is an Experimental product for agent coordination: boards → channels → threads → messages, `key=value` labels, tasks an agent claims, an ordered event log, grants per channel, and two-way sync to Slack, GitHub PRs/issues and Linear. Used from `vercel board` (terminal/CI/agent) or `@vercel/board` in Functions.
- Package `@vercel/board` 0.56.1, **Apache-2.0**; it ships `@vercel/board/inspect` — the board's own web UI as a route in an app. Docs: https://vercel.com/docs/board · SDK: https://vercel.com/docs/board/sdk · launch post 2026-11-18.
- **Caveat, unresolved:** "Vercel Board UI" could mean that product's inspector UI, or a kanban-style Board *component* from a third-party registry (VegaStack Design and UISet both ship one; neither is Vercel's). Which one DigiDev builds on changes the licence answer — Apache-2.0 for `@vercel/board`, third-party terms for the kanban components. Asked, not assumed.

## Index hygiene
This file remains the single reference index: every new reference gets one short section here and a full note under `refs/` when it needs one. `refs/` is no longer only Playwright captures — it also carries written reference notes.

---

# Library index — the single source index (2026-11-24)

Rule: **source components, don't build them** (`need-to-source.md`). This index is the per-source record that rule depends on. Four fields, always: **best for · licence · cost · how to pull.**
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
| **fluidfunctionalism** | Motion-rich list/menu/calendar/picker surfaces; the fluid-hover primitive; 8-level surface ladder | MIT · PORT — **notice must ship inside our tarball** | free | registry `/r/<name>.json`, `/r/base/<name>.json` for Base UI. Note: `refs/fluidfunctionalism.md` |
| **21st.dev** | Marketing blocks, hero sections, breadth of one-off components | **VERIFY** — marketplace, no blanket licence | free 2/day · $6/mo | copy the component, pin its source URL in `lock.md` |
| **Vercel UI SDK** `@ui-sdk/core` 0.1.0-beta.16 | Behaviour primitives for components no library ships (transfer list, bespoke pickers); agent-operable UI | Apache-2.0 · DEP | free (beta) | dependency; beta — pin the version |
| **Vercel Board** `@vercel/board` 0.56.1 | Agent coordination: boards, channels, threads, tasks; ships `@vercel/board/inspect` | Apache-2.0 · DEP | free (Experimental) | dependency; see §C above for the "which Board" caveat |
| **Remotion** 4.0.546 | Programmatic film: brand-exact type, deterministic frames | Custom (not OSI) · DEP — free ≤3 people, company licence above | free ≤3 | `remotion` |
| **@react-pdf/renderer** 4.9.0 | Invoice/quote PDFs from data | MIT · DEP | free | dependency |
| **Vercel / Linear / x.ai / OpenCode DESIGN.md** | Direction and judgement — how these teams reason about type, density, restraint | INSP (docs, not code) | free | already mirrored in `refs/north-star/` |
| **OpenMotion · Impeccable · Rive · Figma · Refero · Mobbin** | Not component sources — tools and references | — (see §"Paid / connected") | paid / pilot | see above in this file |

A source enters this index with its licence filled, or it does not enter. When a source is dropped it moves to `not_adopted` in `refs/INDEX.md` with the reason, so the next person does not rediscover it.
