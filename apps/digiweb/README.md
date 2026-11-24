# @digithings-ai/digiweb

The live design reference for digithings — **digiweb**. It renders the current
generation's tokens, kit and brand as working code in a React / Next.js /
Tailwind / Motion app, and its home page is the **baseline design document**:
the rules the shipped surfaces already follow, each with a live witness. When
you build a frontend surface, start here: import the kit, keep its grammar, and
only add a specimen when the pattern belongs to the language.

It replaces the retired 2026-08 blend corpus that lived in `apps/reference`.

## Run it

```bash
npm run dev --workspace @digithings-ai/digiweb -- --port 4013
# Reference:    http://127.0.0.1:4013/
# Brand studio: http://127.0.0.1:4013/brand/
```

It consumes the shared workspaces from source: `@digithings-ai/ui` (the kit,
including `./design/*` tokens and hero-banner subpaths for the wordmark
banners). Edits to that package hot-reload here.

## Page map

| route | kind | what it is |
|---|---|---|
| `/` | reference | **Baseline** — the eight rules the live surfaces follow, rendered in the tile grammar, plus the surfaces table, density ladder and known deltas |
| `/foundations` | reference | Palette roles, liveries and the type ladder, read from `designTokens` |
| `/components` | reference | Every kit primitive and composite, parsed from the package barrels |
| `/rtl` | reference | The direction proof — the kit under a `dir=ltr`/`dir=rtl` toggle |
| `/brand` | reference-only | Brand studio — compose the logo + 4x4 wordmark, export PNG/SVG, every module banner |

The top bar (`components/site-nav.tsx`) is the only shared chrome. The
route/nav inventory is machine-readable in `lib/specimen-inventory.ts` and
`lib/nav.ts`, and pinned by `lib/*.test.ts`: a page that is not in both fails
the suite.

## The design library

The design library left this app on 2026-11-24 (Chris, via Orchestrator): the
documents a design job needs now live beside the tokens, at
[`packages/ui/design-library/`](../../packages/ui/design-library/), so the system
that owns the rules owns the pages. Start at its
[`README.md`](../../packages/ui/design-library/README.md) — it is an index (the
rule, the read order, the layout) and the only page you need before choosing
what to open. `taste.md` and the mirrored third-party `DESIGN.md` texts are in
the private design kit, not in the repo.

It carries the standing rule — **source components, don't build them** — the
need → source lookup, the library index of reference sources with their
licences, the workflow, taste, token pointers, motion budget and the review
checklist. `/library.md` serves the index as markdown for an agent without a
checkout, the same way every other page has a `.md` twin. It has no HTML page:
the library is documents, not a specimen.

## It does not drift

- **Tokens** are read from the generated `designTokens` table, so the
  foundations page shows the shipped values.
- **The kit index** parses `packages/ui/src/ui/index.ts` and
  `packages/ui/src/index.ts`; a new export appears without an edit here.
- **The module banners** render from `BANNERS` in
  `@digithings-ai/ui/hero-banner/definitions`; nothing is copied.
- **Brand studio assets** are the canonical originals in
  `apps/digiweb/public/brand/studio/`; nothing is copied from another path.

## What it is meant to absorb

`docs/design/live-ui-inventory.md` is the sourced list of every UI element the
shipped surfaces carry — marketing, desk, dashboard, chat, trace, TUI, icons,
themes, toolbars, motion — with the ones already here marked. It is the backlog
for new specimens.

## Not shipped

This app is a local reference. It is not deployed to digithings.ai or
digiquant.io, and no product surface imports it. Product apps import
`@digithings-ai/ui` (design tokens via `@digithings-ai/ui/design/*`) directly.
