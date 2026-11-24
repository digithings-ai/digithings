# Fluid Functionalism as a digiweb design reference

**Filed:** 2026-11-24 (~02:20Z) by the digiweb lane, from Chris's design-reference note (01:50Z).
**Status:** reference only. **No UI change may come out of this without a DECISION.**
**Site:** https://www.fluidfunctionalism.com/ · **Source:** https://github.com/mickadesign/fluid-functionalism · **Author:** Micka Touillaud (@micka_design)
**Screenshots:** not committed here; §7 records the capture command and where the 14 PNGs live.

Sits alongside the existing references: Vercel's design language (Chris reaffirmed 2026-11-23/24, noted on digithings#342), and the opencode.ai / devault.design notes that feed digithings#342 (design-language exploration, post-RC1, no research or mocks until Chris starts it).

---

## 1. Licence — the answer to question (1): we can port, with one condition

| Fact | Value |
|---|---|
| Repository licence | **MIT**, Copyright (c) 2026 Micka Touillaud |
| Verified from | `api.github.com/repos/mickadesign/fluid-functionalism/license` + the raw `LICENSE` body, read 2026-11-24 |
| Repo | public, `main`, 1,163 stars, last push 2026-11-23T17:56Z |
| Distribution | shadcn registry (`/r/<name>.json`), installed by `npx shadcn add`, plus a `skills` prompt |

**Verdict: direct porting is permitted** — MIT allows use, modification, merger, publication, sublicensing and **commercial** distribution. Taking inspiration would need no licence at all; porting is also allowed. **Chris declined the port on 2026-11-24: reference only (§6).**

**The one condition, and it would have bitten us.** MIT requires "the above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software." Ported component source is a substantial portion, so the notice has to travel **inside the published package**, not only in the repo — `@digithings-ai/ui` is on npm, so a notice file in the repo alone would not satisfy it.

**Decided 2026-11-24:** if MIT code is ever ported from any source, it gets **one `THIRD_PARTY_NOTICES` shipped in the package and no per-file headers**. Moot for this library, which is reference only (§6).

Not verified: the separate skills prompt (`npx skills add mickadesign/fluid-functionalism`) may live in another repo with its own terms. I read the component repo only. Treat the skill as unverified until someone opens it.

---

## 2. Stack fit — better than expected, but not installable as-is

| | Fluid Functionalism | `@digithings-ai/ui` 0.3.0 | Fit |
|---|---|---|---|
| Tailwind | v4 | v4 (`@import "tailwindcss"`, `@theme`) | **same** |
| Primitives | Radix **or Base UI** flavours | Base UI first (`@base-ui/react`), Radix in one file | **aligned** — take the `base/` flavour |
| Styling | cva + Tailwind tokens | cva + clsx + tailwind-merge | same |
| Motion | `motion/react` v12, springs | `motion` v12 via `src/motion/primitives.tsx` | **same library, different rules** |
| Type | Inter variable **with the `opsz` axis** | Geist Mono alone — `--font-sans` is aliased to `--font-stack-mono` | **different face** — ours is mono, so their `opsz` trick has no job here |
| Distribution | shadcn CLI, `@/` alias, `--overwrite` | own package layout, `src/styles/*.css` | **incompatible install path** |

Two consequences:

1. **Do not run the shadcn CLI against our package.** It writes to `@/components/ui/*` and `--overwrite` *replaces same-named files* — `button.tsx`, `dialog.tsx`, `select.tsx`, `tabs.tsx` and eight more of ours are same-named. A single `npx shadcn add @fluid/button --overwrite` would delete our Button. Port by reading the registry source and adapting it to our tokens.
2. **Their motion vocabulary is springs with three tiers; ours is durations with one ease.** Theirs: `spring.fast {duration .08, bounce 0, exit .06}`, `spring.moderate {.16, 0, .12}`, `spring.slow {.24, bounce .12, exit .16}`. Ours: `EASE [0.22,1,0.36,1]`, hover 180ms, reveal 600ms, pinned by `design/motion.json` and a contract test. Adopting their components means adopting a spring system — that is a token-level decision, not a component-level one.

---

## 3. The system is worth more than the components

Four of their "System" pages address gaps that are ours, and none of them is a component you can copy in isolation:

1. **Fluid hover** — one `useFluidHover` hook plus one moving highlight element per list. Each row registers its rect; the highlight springs between rows on pointer move, `nearest` mode lights the closest row so padding and gaps never go dark, and `gapClick` routes a dead-space click to the lit row. Rows read a shared `activeStore` so a pointer move re-renders two rows, not the list. **We have no equivalent**: `grep` finds the word "fluid" only in prose. This is the single most transferable idea in the library — it is what makes their menus feel unlike shadcn.
2. **An eight-level surface ladder.** Ours has two (`--surface`, `--surface-2`). Theirs is `Elevated`, which reads the current substrate from context, computes `min(substrate + offset, 8)` and re-provides it, so a popover inside a dialog keeps climbing instead of re-declaring its elevation; `shadowLevel` pins the shadow so a dropdown does not get heavier the deeper it nests. Our 2-level ladder is the reason our nested dialogs/sheets/selects currently all sit on the same plane.
3. **A two-step size ladder** — 36px default, 28px compact, across buttons, inputs, selects, tabs, table rows, banner, card, chat. One `SizeProvider` pins a subtree; `useSize()` returns a *type-scale map* (gap, control, text, icon px), so compact is a full scale swap and not just a shorter box. We have per-component sizes and no shared ladder.
4. **Reflow-free weight animation.** Labels change weight without changing width. They get this by loading Inter with `opsz` as well as `wght`. **We get it for free and differently:** our face is Geist Mono, where every glyph has the same advance width, so a weight change cannot reflow a label no matter which axes are loaded. Nothing to adopt — it is a property of being monospaced. (An earlier revision of this note claimed "we already use Inter, we do not load `opsz`". That was wrong: no digiweb surface paints Inter. See hard rule 2 in `design-memory.md`.)

---

## 4. Ten components mapped to our gaps

Scope: digithings (site + console), digiquant (fintech app), DigiDev dashboard (the `default`-palette leaves — shell, card, meter, milestone — and the L0–L5 suites). "Gap" is measured against the inventoried `@digithings-ai/ui` 0.3.0 export surface (111 names, 34 primitive families; full list in the evidence note of §8).

| # | Component | Our current state | The gap it fills | Where it lands | Value |
|---|---|---|---|---|---|
| 1 | **Sidebar** | none; closest is `components/NavShell.tsx`, which is *site* navigation | App chrome: offcanvas collapse, a **real drag-resize rail** (160–360px, drag past minimum to collapse), mobile drawer, and `[` / `]` keyboard side-switching that the trigger tooltip, rail and drawer direction all follow | DigiDev dashboard and the digiquant console both need app chrome; NavShell is the wrong shape for either | **high** |
| 2 | **ColorPicker** | none | HEX/RGB/HSL/**OKLCH** + alpha from one parsed colour object, swatches with labels used for both tooltip and SR, an eyedropper that hides itself where unsupported instead of failing | The DigiDev dashboard *is* a palette/livery tool — the theme switcher picks from the registry but there is no picker; also digiquant chart-colour config | **high** |
| 3 | **Calendar** | none — `DatePager` is a pager, not a grid | Month grid, one fluid hover across two months, a range band that follows the pointer, booked/unavailable days, week numbers | digiquant return windows and tearsheet periods; DigiDev suite date scoping | **high** |
| 4 | **DatePicker** | none | `single` / `range` / date+time with presets, time slots that show **their own duration**, moving the start preserves duration, `fitLabel` so the trigger does not push content when the date changes | digiquant period selection; the dashboard's "as of" control | **high** (ships with #3) |
| 5 | **Combobox** | `SearchBar` + `Select` as separate controls; no type-to-filter | Items are plain data and rows are yours; keyboard highlight and pointer highlight share **one** active state; the clear button's slot is always reserved so the field never shifts width | Palette search in the dashboard, symbol picker in digiquant, filter fields in the console | **medium-high** |
| 6 | **Banner** | `effects-chrome/AnnouncementBar` is marketing, not in-app | 5 statuses × 2 contrasts (tint only the icon, or the whole surface), up to 3 actions, dismiss that **collapses its height**, per-banner motion config, and a `Confirmation` part that swaps its buttons for the recorded answer | Console error/degraded states; digiquant stale-or-partial data notices — exactly the states where we currently improvise | **medium** |
| 7 | **DataTable** | `desk/DataTable.tsx` + finance `SortableTable` / `PrecisionTable` / `TradeLogTable` | In-place **cell editing**, column resize (64px floor, double-click reset), column and row reorder with ⌘Z/⇧⌘Z undo, keyboard cell nav, and **conditional row hover** — hover only where a row actually answers a click | Editing rows in the digichat desk; trade-log correction in digiquant | **medium** |
| 8 | **InputGroup** | `Field` + `Input`, no grouping | Each field takes an `index` so **one** highlight travels between grouped fields; per-field errors below the input; `labelHidden` keeps the label for assistive tech where the placeholder carries meaning | digiquant amount / currency / date composite entry; settings sheets | **medium** |
| 9 | **AskUserQuestions** | none — the question card is a bespoke pattern | One question at a time, numbered chip per row, submit arrow on the row edge, `allowOther` inline textarea (Enter submits, Shift+Enter newlines), per-question `freeText` | Directly the shape of the question-card flow used to ask Chris things — designed for one-word answers | **medium** (app pattern, not a primitive) |
| 10 | **Accordion** | `Collapsible` (3 parts) only | Spring expand/collapse, and in grouped mode the shared fluid highlight driven by item `index`; `highlight="item"` holds one block across the row *and* its open panel | Docs FAQ, dashboard "what changed" detail, evidence sections on PR pages | **low-medium** |

**Deliberately not on the list**, because we already ship an equivalent: ChatMessage (`components/chat/ChatMessage`), ThinkingIndicator (`ChatThinking`), ThinkingSteps (stock `reasoning`), CodeBlock (`ChatCodeBlock`), CommandMenu (`CommandPalette`, cmdk), InputCopy (`CopyCommand`), plus Badge/Breadcrumb/Button/Card/Checkbox/Dialog/Dropdown/Field/Input/RadioGroup/Select/Slider/Switch/Table/Tabs/Textarea/Tooltip.
**Low value for us:** CarouselDots, CheckboxGroup, ContextMenu (we have DropdownMenu; theirs is the same menu at the pointer), InputMessage.

---

## 5. What the system is worth, and why we are not taking it

*Withdrawn: "`opsz` on Inter". It rested on the claim that we already load Inter. We do not — no digiweb surface paints it, and `--font-sans` is aliased to the mono stack. On a monospaced face a weight change cannot reflow, so the benefit it promised is already ours. Corrected 2026-11-24.*

1. **The fluid-hover primitive** — one hook + one highlight element, retrofitted onto our existing menus, command palette and table rows. No new component, large perceived-quality change. Taking it would have needed a token decision (springs added next to our durations). Not taken.
2. **Surface ladder 2 → 8** — the change with the widest blast radius. It alters every nested popover/dialog/sheet, so it would need its own spec and a visual round, not a port. Not taken.
3. **One vertical slice, not ten components** — Calendar + DatePicker behind a real digiquant period selector, or ColorPicker behind the dashboard theme tool. It would have been the way to prove a port discipline with one slice. There is nothing to prove now: the source is out.

## 6. What this does **not** authorise

**Decided by Chris, 2026-11-24: reference only — no ports.** Not this library's components, not its skills, not its token ladder. It stays in `design-memory.md` and `refs/` for the write-up and the screenshots, and the component list in §4 is a map of where our own gaps are, not a shopping list.

So: no UI change, no dependency addition, no `shadcn` CLI run, no port, no copy of its source into `@digithings-ai/ui`. It remains input to digithings#342 (design-language exploration, post-RC1). Adding `@digithings-ai/ui` a `motion` spring tier or an 8-level surface ladder would each be a token-contract change with its own tests — and neither is authorised by this note.

---

## 7. Screenshots

All captured 2026-11-24 02:11–02:14Z, headless Chromium, 1440×900 viewport, full-page, `prefers-reduced-motion: reduce` (so motion is shown by its static landing state, not mid-animation). The captures are **not** committed (6.7 MB of PNGs). They live beside the design lane at `.digidev-workspace/private/lanes/digiweb/refs/fluidfunctionalism-20261124/`; re-run the capture command above to regenerate them.

| File | Page | What it shows |
|---|---|---|
| `01-showcase.png` | `/` | The whole showcase grid, all 37 components in one page, with the theme bar (theme / accent / heading font / radius / size / icons / hover / primitive) |
| `02-fluid-hover.png` | `/docs/fluid-hover` | The system page for the shared highlight — the mechanism in §3.1 |
| `03-surfaces.png` | `/docs/surfaces` | The 8-level ladder, light and dark |
| `04-sizes.png` | `/docs/sizes` | 36 / 28 ladder across controls |
| `05-sidebar.png` | `/docs/sidebar` | App chrome: variants, collapse, rail, drawer |
| `06-color-picker.png` | `/docs/color-picker` | Format switcher, swatches, popover trigger |
| `07-calendar.png` | `/docs/calendar` | Range band across two months, booked days |
| `08-date-picker.png` | `/docs/date-picker` | Presets, time slots with durations, range mode |
| `09-combobox.png` | `/docs/combobox` | Type-to-filter, single active state, reserved clear slot |
| `10-banner.png` | `/docs/banner` | Statuses × contrasts, actions, fixed variant |
| `11-input-group.png` | `/docs/input-group` | Grouped fields with one travelling highlight |
| `12-ask-user-questions.png` | `/docs/ask-user-questions` | Stepped flow, chips, `allowOther` |
| `13-accordion.png` | `/docs/accordion` | Grouped highlight across row + panel |
| `14-data-table.png` | `/docs/data-table` | Column menu, inline edit, row hover, pagination |

## 8. Method, and what I did not verify

- Licence read from the GitHub API and the raw `LICENSE` file, not from site copy — the site itself does not state a licence.
- Component docs read as Markdown (`/docs/<name>.md`), which the site serves deliberately for this purpose; props and mechanisms in §4 come from those pages, not from the screenshots.
- Our own gap list comes from an inventory of `packages/ui` (v0.3.0, 111 exports / 34 families). **Note:** `@digithings-ai/ui` lives in the **digithings** monorepo, not in `digithings-web` — a check of the export surface, not of intent.
- The site's bot protection (Cloudflare) returned `403 This request was blocked` on two of the first captures and once on retry; those two were re-captured with content assertions until each page's own heading was present, so no blocked-page screenshot ships here. Every other capture was verified by page title.
- **Checked 2026-11-24, the earlier negative resolved:** I read the token default and then the app-level `next/font` calls. `apps/digiweb/app/layout.tsx` loads Geist via `geist/font/*` plus seven specimen faces for the live type switcher — **no Inter**. `packages/ui/design/tokens.css` aliases `--font-sans` to `--font-stack-mono`. Inter *is* still loaded on three digichat route groups (`(digichat)`, `(baseline)`, `(devkit)`), which is a conformance bug against the Geist-Mono-only rule, filed as digithings#370, not something this note introduces.
- **Still not verified:** the skills repo's licence (separate from the component repo) and whether their Base UI flavour's peer ranges match ours exactly.
