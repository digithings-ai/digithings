# Design library — digithings

The single home for digithings design knowledge, and the **entry point every
agent reads first**. This file is an index. Read this, open the one page you
need, and stop — the rest is detail you do not have to load.

Owner: digiweb lane. Lives beside `packages/ui/design/`, so the design system owns
its own rules. Status: reversible docs. Nothing here adds a dependency,
ports a component or changes a shipped token.

## The rule the library serves

> **Source components. Don't build them.**

We own the high-level look and feel — tokens, type, grounds, motion budget,
`taste.md`, logos. Components come from existing libraries and are tuned with
our tokens. Build from scratch only as a last resort, with a written reason.
Every UI brief names its source components; every UI PR body carries a
`Sourced from:` line. The rule and the lookup table: [`need-to-source.md`](./need-to-source.md).

## Read order

| You are about to | Read | Stop when |
|---|---|---|
| pick a component for a job | [`need-to-source.md`](./need-to-source.md) — need → source table | you have a source and its licence |
| open a new direction or a new source | [`design-memory.md`](./design-memory.md) — the library index, 24 sources | you have the best-for, licence, cost and how-to-pull row |
| start any design job | [`workflow.md`](./workflow.md) — the six steps | you have written the 5-line brief |
| judge whether something looks like us | `taste.md` in the private kit (`~/Code/.digidev-workspace/private/design-kit/profiles/digithings/taste.md`) — brand reasoning, not published | you can say which rule it breaks |
| touch colour, type, spacing, radius | [`tokens.md`](./tokens.md) | you know which token, not which hex |
| add motion or an arrival | [`motion.md`](./motion.md) | you are inside the budget |
| review a visual change | [`checklist.md`](./checklist.md) | every box has evidence |
| go deeper on a reference | [`refs/INDEX.md`](./refs/INDEX.md), then `refs/north-star/<site>/SOURCE.md` (provenance; the text is in the private design kit) | you have the traits, not the pixels |

## Layout

```
library/
  README.md            this index
  need-to-source.md    the rule + need -> source lookup (start here for parts)
  design-memory.md     the library index: every source, licence, cost, how to pull
  workflow.md          brief -> source -> tokens -> review, six steps
  tokens.md            where the shipped values live; never hardcode them
  motion.md            motion budget and the film system
  checklist.md         the visual review gate, including the sourcing block
  refs/
    INDEX.md           the four north-star references and what to borrow
    north-star/<site>/ SOURCE.md (repo, commit, SHA256) — the DESIGN.md text is private, not vendored
    fluidfunctionalism.md  a full reference with its licence check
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
  directory. The written finding is the durable part.
- **Brand artwork.** Logos and the wordmark are `/brand` and
  `public/brand/studio/` — one canonical copy, not a second one here.
- **The shipped token values.** `packages/ui/design/tokens.css` is the source of
  truth and `/foundations` renders it. `tokens.md` points at it rather than
  restating it, so a token change cannot leave this library stale.
