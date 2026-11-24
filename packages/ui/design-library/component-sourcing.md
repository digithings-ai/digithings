# Component sourcing framework

**Version** 1.0 · **2026-11-24** · Owner: digiweb lane · Standing rule from Chris (2026-11-24, 01:56Z)
**Companion:** `design-memory.md` is the single library index; this doc is the rule that index serves.
**Status:** reversible doc. No dependency added, no component ported by it.

---

## 1. The rule

> **Source components. Don't build them.**
>
> We own the high-level look and feel: tokens, type (Geist Mono), grounds, motion budget, `taste.md` (private kit: `~/Code/.digidev-workspace/private/design-kit/profiles/digithings/taste.md`), logos.
> Components come from existing libraries and we tune them with our tokens.
> **Build from scratch only as a last resort, with a written reason.**

Three consequences, stated plainly because they are the part people skip:

1. **"We own the look" is not "we own the parts."** A card, a dialog, a table, a select — someone has already solved the keyboard, focus trap, screen-reader and collision-edge cases. Building our own is not originality; it is an unpaid a11y debt.
2. **Tuning happens in tokens, not in the component.** If adapting a source means rewriting its internals, the source was wrong — go back to the table in §4. If it means changing colours, radii, spacing, type scale and motion, that is exactly our job and it belongs in our CSS.
3. **A last-resort build is allowed and must be cheap to review.** It is not banned; it is *written down* (see §5.4).

## 2. What we own, what we never own

| We own | We never own |
|---|---|
| Tokens (`packages/ui/design/tokens.css`, `motion.json`) | Component internals: focus traps, roving focus, collision handling, ARIA wiring |
| Type: Geist Mono alone, scale and weight rules | A date grid, a virtualiser, a table sort model |
| Grounds (`#000` / `#fff`), surface ladder, accent budget | Drag maths, ranges, keyboard cell navigation |
| Motion budget and the ease/spring vocabulary | Spring solver, enter/exit orchestration library |
| `taste.md`, the "still forbidden" list (private kit: `~/Code/.digidev-workspace/private/design-kit/profiles/digithings/taste.md`) | Icon paths (use the official file) |
| Logos, marks, wordmark | Third-party marks (official file, unaltered, recorded source) |

## 3. Source index — where it lives

The per-source record (what it is best for · licence · cost · how to pull) is **not duplicated here**. It lives in `design-memory.md` under **"Library index"**, which is the single source index for the company.

Two rules keep that index usable:

- **A source enters the index with its licence field filled, or it does not enter.** A missing licence is not "unknown", it is "not admitted".
- **`VERIFY` is a real state**, not a placeholder: it means the marketplace or repo sells per-item terms and someone must read the individual item before copying it.

Licence values below and in the index were read from the package registry or repository on 2026-11-24 and are dated by that. Re-read before any port that matters.

## 4. Lookup table — need → first choice → fallback

This table is the canonical version. [`component-sourcing-lookup.png`](./component-sourcing-lookup.png) is the same rows rendered as one sheet — for a glance, a brief or a PR body; if the two disagree, this table is right. **Fluid Functionalism appears nowhere in it** — Chris ruled it reference-only on 2026-11-24 (no port, no dependency, no CLI run); its write-up and screenshots stay in `design-memory.md` §B and [`refs/fluidfunctionalism.md`](./refs/fluidfunctionalism.md) as a map of our gaps, not a shopping list.

| Component need | First choice | Fallback | Never |
|---|---|---|---|
| **Data table / grid** | TanStack Table + our Table markup | design.how Sodium rows | A hand-rolled sort/filter/virtualiser |
| **Command palette** | cmdk | Base UI Combobox + cmdk rows | A bespoke overlay + key handler |
| **Log viewer / run output** | design.how Sodium log viewer | our `ChatCodeBlock` + a scroll container | A `<div>` with `overflow:auto` and a regex |
| **Code block / diff** | shadcn CodeBlock pattern | our `ChatCodeBlock` + a copy button | Custom highlighter |
| **Charts / time series** | Recharts | uPlot (dense) · visx (bespoke shapes) | Hand-drawn SVG paths |
| **Nav rail / app sidebar** | shadcn Sidebar | our `NavShell` adapted | New app chrome from zero |
| **Dialog / sheet / popover** | Base UI | Radix | A portal and a fixed overlay |
| **Toasts** | sonner | Base UI toast | Our own queue |
| **Form field + validation** | shadcn Field + Base UI | Base UI Field + our error slot | Per-form error plumbing |
| **Date / range picker** | react-day-picker grid + our trigger | react-day-picker grid + our own popover | A text input pretending to be a picker |
| **Combobox / autocomplete** | Base UI Combobox | cmdk for action lists | `datalist` |
| **Colour picker** | — no admitted source | Build with a written reason (§5) | — |
| **Banner / inline alert** | shadcn Alert | — | A coloured div with text |
| **Accordion / disclosure** | Base UI Accordion | our `Collapsible` | `details`-plus-JS |
| **Tabs / segmented control** | our `Tabs` / Base UI Tabs | — | — |
| **Kanban board** | dnd-kit + our lanes | VegaStack / UISet Board (**VERIFY** licence per item) | Drag maths from zero |
| **Chat transcript** | our `ChatMessage` + Vercel AI SDK types | design.how tool-call rows | New bubble component |
| **Motion primitive** | `motion` | CSS transition for a single property | A bespoke rAF loop |
| **Film / video** | Remotion (the default) | OpenMotion pilot (one film, after RC1; no key, no spend) | Screen recording as a deliverable |
| **Invoice / quote PDF** | @react-pdf/renderer | Print CSS on the HTML template | A second HTML template |
| **Icons** | Lucide | Pixelarticons (terminal accents) | Hand-drawn paths |
| **Marketing hero / block** | 21st.dev (**VERIFY**) | shadcn blocks | A new page from zero |
| **Avatar / badge / skeleton / separator / tooltip / switch / slider / progress** | our `@digithings-ai/ui` (already sourced) | Base UI | — |

## 5. The workflow rule

### 5.1 Every brief or `lock.md` names its sources
The lock file already records *carry / reject / token commitments*. It gains one required field:

```
## Source components
- <component need> → <source> <name> @ <version or commit> — tuned by <tokens touched>
- (none) → build from scratch — reason: <one sentence, see 5.4>
```

A lock with no `## Source components` section is incomplete, the same way it would be with no carry/reject.

### 5.2 Every UI PR body carries a "Sourced from" line
One line, not a section:

```
Sourced from: shadcn Sidebar @ 4.23.0 (MIT), TanStack Table @ 9.3.1 (MIT) — tuned via --surface, --radius-control, --duration-hover.
```

If nothing was sourced: `Sourced from: none — built from scratch; reason: <same reason as the lock>.`

### 5.3 The review checklist rejects unsourced from-scratch components
A new component in a diff with no `Sourced from` entry and no written reason is a **review failure**, not a preference. This belongs in `review/checklist.md` under Brand or Interaction — added there in the same change as this doc.

### 5.4 The last-resort build, written down
A from-scratch component is allowed when one of these is true, and the reason goes in the lock *and* the PR line:
1. No source ships the behaviour, and the closest source would have to be gutted to fit (name it, say what breaks).
2. The source's licence forbids what we need (rare — say which clause).
3. The source is unmaintained and carries a security or a11y defect we cannot patch in a fork we would not maintain.
4. The component *is* the brand surface — a ground, a mark, a wordmark, a signature motion. These are ours by definition.

"It was quicker" is not on the list.

## 6. Port discipline

### 6.1 Never run the shadcn CLI with `--overwrite` against `@digithings-ai/ui`
`npx shadcn add --overwrite` replaces same-named files, and our package already has `button`, `dialog`, `select`, `tabs`, `input`, `table`, `badge`, `checkbox`, `switch`, `slider`, `tooltip`, `textarea` by those names. One `--overwrite` deletes our component. Pull into a scratch project or read the registry JSON, then adapt.

### 6.2 MIT and Apache source carries a notice obligation
Ported source (shadcn, design.how, or any MIT library) must carry its copyright + permission notice **inside the published package**: one `THIRD_PARTY_NOTICES` file in `@digithings-ai/ui`'s tarball (`files` list), **no per-file headers** (decided 2026-11-24). Our "root LICENSE is enough" rule covers **our own** Apache-2.0 code; it does not cover third-party source admitted by copy. Dependencies (`DEP` rows) need no notice file — their licence travels with the package. **Fluid Functionalism is not a port candidate at all:** reference only, decided 2026-11-24.

### 6.3 Pin the source
Every sourced component records version or commit in the lock. A component whose origin cannot be named cannot be reviewed or upgraded.

## 7. Keeping the index honest

- A source enters `design-memory.md` with **best for / licence / cost / how to pull** filled. A missing licence field means it does not enter.
- Licence values in this doc were read from the package registry or repository **on 2026-11-24** and are dated by that. Re-read before any port that matters; licences change.
- `VERIFY` is a real state, not a placeholder: it means "this marketplace sells per-item terms" and someone must read the item.
- When a source is dropped, it moves to `not_adopted` in `manifest.json` with the reason — so the next person does not rediscover it.

## 8. What this doc does not do

It adds no dependency, ports no component, and changes no UI. It is the rule and the index; adopting any single row is a normal UI job with its own brief, lock and PR — the first of which must now name its source.
