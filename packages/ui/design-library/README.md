# Design library — digithings

The single home for digithings design knowledge, and the **entry point every
agent reads first**. This file is an index. Read this, open the one page you
need, and stop — the rest is detail you do not have to load.

Owner: digiweb lane. Lives beside `packages/ui/design/`, so the design system owns
its own rules. Status: reversible docs. Nothing here adds a dependency,
ports a component or changes a shipped token.

**If you are about to touch UI, this is the file to open.** It is the agent
entry point: one page in, then one page out. Everything it names loads on
demand — do not read the directory.

## The rule the library serves

> **Source components. Don't build them.**

We own the high-level look and feel — tokens, type, grounds, motion budget,
`taste.md`, logos. Components come from existing libraries and are tuned with
our tokens. Build from scratch only as a last resort, with a written reason.
Every UI brief names its source components; every UI PR body carries a
`Sourced from:` line. The rule and the lookup table: [`component-sourcing.md`](./component-sourcing.md)
— or the one-page [lookup sheet](./component-sourcing-lookup.png) for a glance.

## Read order

| You are about to | Read | Stop when |
|---|---|---|
| pick a component for a job | [`component-sourcing.md`](./component-sourcing.md) — need → source table, or the [one-page lookup](./component-sourcing-lookup.png) | you have a source and its licence |
| open a new direction or a new source | [`design-memory.md`](./design-memory.md) — the library index, 24 sources | you have the best-for, licence, cost and how-to-pull row |
| start any design job | [`workflow.md`](./workflow.md) — the six steps | you have written the 5-line brief |
| judge whether something looks like us | `taste.md` in the private kit (`~/Code/.digidev-workspace/private/design-kit/profiles/digithings/taste.md`) — brand reasoning, not published | you can say which rule it breaks |
| touch colour, type, spacing, radius | [`tokens.md`](./tokens.md) | you know which token, not which hex |
| add motion or an arrival | [`motion.md`](./motion.md) | you are inside the budget |
| review a visual change | [`checklist.md`](./checklist.md) | every box has evidence |
| build or test a keyboard-complete table, grid or toolbar | [`keyboard-navigation.md`](./keyboard-navigation.md) | every box in its §1–§3 is an assertion |
| lay out the ops view (agents, sessions, roster) | [`ops-view-ia.md`](./ops-view-ia.md) | you know the five borrowings and what is deferred |
| start a surface and want a first-party example | [`gallery/INDEX.md`](./gallery/INDEX.md) | you have a code path and a screenshot |
| go deeper on a reference | [`refs/INDEX.md`](./refs/INDEX.md), then `refs/north-star/<site>/SOURCE.md` (provenance; the text is in the private design kit) | you have the traits, not the pixels |

## Layout

```
packages/ui/design-library/
  README.md                     this index, and the agent entry point
  component-sourcing.md         the rule + need -> source lookup (start here for parts)
  component-sourcing-lookup.png the same lookup as one sheet, for a glance or a PR body
  design-memory.md              the library index: every source, licence, cost, how to pull
  workflow.md                   brief -> source -> tokens -> review, six steps
  tokens.md                     where the shipped values live; never hardcode them
  motion.md                     motion budget and the film system
  checklist.md                  the visual review gate, including the sourcing block
  keyboard-navigation.md        grid focus, cell ranges and the one shortcut registry
  ops-view-ia.md                the ops view's sidebar and session model
  gallery/INDEX.md              approved first-party sections (code + screenshot), examples only
  refs/
    INDEX.md                    the four north-star references and what to borrow
    north-star/<site>/          SOURCE.md (repo, commit, SHA256) — the DESIGN.md text is private, not vendored
    fluidfunctionalism.md       a full reference with its licence check
```

## How to pull it into context

- **From a checkout:** `packages/ui/design-library/<page>.md`. Read one page.
- **Without a checkout:** `/library.md` serves the map below as plain markdown,
  the same way every other digiweb page has a `.md` twin.
- **Never** paste the whole directory into a context. The point of the index is
  that you do not have to: one row here is enough to choose a source.

## Two halves, one index

This directory is the **published** half: our own rules and the provenance of
every source. The **private** half lives in the design kit
(`~/Code/.digidev-workspace/private/design-kit/`): the mirrored third-party
`DESIGN.md` texts and `taste.md`, whose reasoning is internal. Read this index
first, then open what it points at — in either half.

## What is deliberately not here

- **Raster captures.** Reference screenshots are 6.7 MB of PNGs for one site
  alone. They are reproducible (every `refs/*.md` records its capture command)
  and they bloat a shipped app, so they stay in the design lane's working
  directory. The written finding is the durable part. The one exception is
  `component-sourcing-lookup.png`: our own one-page table, not a capture, and
  the sheet a brief or a PR body points at. It is generated from the §4 table,
  so the table stays canonical.
- **Brand artwork.** Logos and the wordmark are `/brand` and
  `public/brand/studio/` — one canonical copy, not a second one here.
- **The shipped token values.** `packages/ui/design/tokens.css` is the source of
  truth and `/foundations` renders it. `tokens.md` points at it rather than
  restating it, so a token change cannot leave this library stale.
