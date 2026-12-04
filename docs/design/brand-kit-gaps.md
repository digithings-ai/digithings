# Brand kit — gap check against the Covalent surface list

Job #306, from #122 reply #291 (Covalent brand identity) and the Web verdict on #122 reply
#352. **Adopt the coverage checklist, not the look.** The brand stays as it is: digimono
(OpenMono), Geist Sans body, square corners, black, hairlines, one accent. Nothing here
proposes a visual change.

## Method

The reference is a complete brand kit for one company, so it is useful as a list of
**surfaces a brand has to cover**, not as a style. Each row below was checked against what
this repository actually ships.

Scope note: `packages/brand/` does **not** exist in this repository (it is the R0 mirror).
The full internal brand tree lives outside it; the check here reads `docs/design/`,
`packages/ui/design/` (tokens, `motion.json`, `palettes.css`), `apps/digiweb` (the studio and
its presets) and `CURRENT_UI_LANGUAGE.md`. Where a gap is really "the internal tree has it
and this mirror does not", the row says so rather than claiming credit.

## Coverage

| # | Surface (Covalent's list) | What we have | Status |
|---|---|---|---|
| 1 | Logo | Pixel mark and wordmark (`apps/digiweb/components/brand/wordmark.tsx`), 7×10 grid, 2px strokes | **Covered** |
| 2 | Palette | `packages/ui/design/palettes.css` (33 palettes per its header, 18 module liveries), brand-studio `palettes.json` | **Covered** |
| 3 | Type | digimono = OpenMono (Nerd build for terminals), Geist Sans body — locked 2 Dec, `CURRENT_UI_LANGUAGE.md` §2.2 | **Partial** — decision recorded; the shared ladder still aliases sans to mono, so body-as-Geist-Sans is not shipped yet (§2.2, contradiction row 18) |
| 4 | Graphic language | Square frames, telemetry rulers, hairline mosaic, density ladder | **Covered** |
| 5 | Tone | `packages/ui/design/COPY_GUIDE.md` plus the banned-term voice list | **Covered** |
| 6 | Icons | `lucide-react` through `packages/ui`, drawn at tokens | **Covered** |
| 7 | Charts | Product chart family (`tokens.css:98-114`, `packages/ui/CHARTS.md`), digiquant tearsheet tokens | **Partial** — product only |
| 8 | Motion rules | `packages/ui/design/motion.json`, `CURRENT_UI_LANGUAGE.md` §2.7 (`reduced` = final state, never blank) | **Partial** — UI only |
| 9 | Social templates | Headers dropped 3 Nov; the studio composes covers on demand | **Partial** — deliberate, no fixed templates |
| 10 | Slides | Nothing | **Missing** |
| 11 | Docs | Nothing (no page or deck template) | **Missing** |
| 12 | Email signatures | A text sign-off only | **Partial** — no designed signature |
| 13 | Campaign imagery | Nothing | **Missing** |
| 14 | Studio presets (ours, not their row) | 15 presets (`apps/digiweb/public/brand/studio/presets.json`) | **Covered** |

## The gaps, and which are worth a later ticket

1. **Brand-level chart and tearsheet language for decks and leave-behinds — worth a ticket.**
   We own product chart tokens; what is missing is the same language at deck scale (the
   digiquant tear sheet is the obvious first artefact). Highest value of the five, because
   tearsheets leave the building.
2. **Slide templates — worth a ticket, when a deck is actually needed.** One title, one
   section, one data slide in the hairline language; not a 40-layout system.
3. **Doc templates — worth a ticket, low urgency.** One long-form page and one one-pager,
   sharing the type ladder and hairlines.
4. **A designed email signature — worth a ticket, small.** Square mark, one hairline rule,
   no banner image, no icons row. Can ride with the doc templates.
5. **Campaign imagery and motion beyond UI tokens — not yet.** There is no campaign to serve.
   Revisit when one is scheduled; a stock of speculative art is waste.

Deliberately not doing: fixed social template sets (the studio composes covers), a second
palette for brand-vs-product, and any new look borrowed from the reference.

## Where this list lives

The internal brand tree is the place `packages/brand/README.md` would be if it were in this
mirror. When that tree next takes a docs change, paste rows 7–14 there and drop the mirror
duplicate, so the list is not maintained twice.

Sources: #122 replies #291 (reference) and #352 (Web gap check); job #306.
