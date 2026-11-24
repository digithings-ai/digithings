/**
 * The markdown twin of every digiweb page.
 *
 * One registry feeds both doors to it: the `html | md` slider in the top bar
 * and the `route + ".md"` static export (`app/<route>.md/route.ts`). An agent
 * can read the page without a DOM; a human can flip the slider and see exactly
 * what the agent reads.
 *
 * Keep each entry a clean, self-contained rendering of its page — headings,
 * lists and the shipped values, no JSX scaffolding and no marketing copy the
 * page does not carry.
 */

export type MarkdownTwin = {
  /** Served path, e.g. `/foundations.md`. */
  file: string;
  body: string;
};

const BASELINE = `# digiweb — baseline

The design reference for every digithings web surface. One hairline system,
one mono typeface, tabular numbers, and two honest grounds — pure black and
pure white — with everything else earned by spacing and hairlines, not paint.

## the four surfaces

$ ls surfaces/
- digithings-web — the open-core home: docs, the book, licensing, the brand studio
- digiquant-web — market and portfolio surfaces; numbers tabular, colour is money
- digichat-embed — the chat surface tenants embed; same tokens, their livery
- digitrace — ops traces; densest rung of the density ladder

## the tile

background   var(--bg)       #000000 / #FFFFFF
surface      var(--surface)  #101214 / #F5F5F7
hairline     var(--hair)     rgba(255,255,255,.12) / rgba(0,0,0,.10)
depth        none            one hairline is the only depth cue

## the eight rules

1. One hairline is the only depth cue.
2. Zero radius, enforced.
3. The gap is the rule.
4. Three grounds on a pure ground. (amended 2026-11-23)
5. Mono for chrome; meta is micro-caps; display is weight 400. (amended 2026-11-23)
6. Numbers are tabular; colour is money. Green and red are the only colour.
7. A section is a hairline and an airy step: 96px between major blocks. (amended 2026-11-23)
8. Density is a ladder, not a skin. (amended 2026-11-23)

## motion budget

- states: 120–240ms ease
- arrival: one fade + <=4px rise, <=600ms, once per load
- reduced motion: all of the above off

## tokens

ground   #000000 / #FFFFFF (pure)
surface  #101214 / #F5F5F7 (steps away from the ground)
hair     rgba(255,255,255,.12) / rgba(0,0,0,.10)
accent   none in base chrome — ink, grey, black only
money    --up / --down on signed values only

Every route serves its markdown twin at route + ".md".
`;

const FOUNDATIONS = `# digiweb — foundations

Roles before hexes. Every value below is generated from
packages/ui/design/tokens.css into designTokens, so this page cannot disagree
with the shipped palette. Dark and light are the same roles in two polarities.

## palette roles

ground   --bg        #000000 / #FFFFFF       page ground — pure
         --surface   #101214 / #F5F5F7       tile — one step off the ground
         --surface-2 #16181C / #EDEDF0       nested tile
line     --hair      rgba(255,255,255,.12) / rgba(0,0,0,.10)   the only depth cue
         --hair-2    rgba(255,255,255,.15) / rgba(0,0,0,.18)
ink      --ink       #ECEEF0 / #14181B       primary text
         --ink-soft  #9AA0A6 / #5C636A       secondary text
         --ink-mute  #7D8389 / #666C73       meta

The light ladder inverts direction: surfaces step *down* from pure white, not
up. The tint survives only in the surface rungs.

## accent boundary

The base theme carries no accent. Focus, selection and brackets resolve to
--ink. Money (--up / --down / --warn) is data, not accent, and appears only on
signed values. Module liveries (--accent-digi*) live only inside their scope
classes on module surfaces; they never colour base chrome.

## type ladder

display  clamp(2.75rem, 6vw, 5rem) / weight 400
hero     clamp(2rem, 4.5vw, 2.75rem)
section  1.375rem
body     1rem / 1.55
meta     10.5px caps / .14em tracking
numbers  tabular-nums wherever a figure appears

Size carries the hierarchy, not weight.

## rules

01 one hairline is the only depth cue
02 zero radius, enforced
03 the gap is the rule
04 three grounds on a pure ground (amended)
05 mono for chrome; meta is micro-caps; display is weight 400 (amended)
06 numbers are tabular; colour is money
07 a section is a hairline and an airy step — 96px between majors (amended)
08 density is a ladder, not a skin (amended)
`;

const COMPONENTS = `# digiweb — components

The kit, indexed. The lists behind this page are parsed from the package's own
barrels (@digithings-ai/ui/ui and @digithings-ai/ui) at build time, so a part
that is not exported there is not part of the language yet.

## proof

Buttons: default, outline, secondary, ghost, destructive, link.
Badges: default, neutral, accent, up, down, warn.
Input: one hairline, no shadow.

## primitives

Import from @digithings-ai/ui/ui. Each row is one module in packages/ui/src/ui/.

## modules

Import from @digithings-ai/ui. Each row is one exported composite module.

All parts share the same dress in every surface that imports them: zero radius,
hairline borders, mono chrome, tabular figures.
`;

const RTL = `# digiweb — rtl

The canon, mirrored. Every kit part is authored with logical properties, so
flipping dir=ltr / dir=rtl mirrors the whole tree: buttons and fields, Select
and its inline popup, checkbox and switch, menus, dialog and both sheet sides,
both tab systems, tooltips, pagers, tables with end-aligned numerics, badge
tones, empty state, cards and a pinned two-column layout.
`;

const BRAND = `# digiweb — brand studio

Compose the logo and the 4x4 wordmark, preview every format, export PNG/SVG.
The studio renders from the same tokens as the reference pages; it is local
artwork, not part of the shared language.
`;

const LIBRARY = `# digiweb — design library

The single home for digithings design knowledge, and the entry point every
agent reads first. This is an index: read the row you need, open one page.
The docs live beside the tokens, at packages/ui/design-library/; taste.md and
the mirrored third-party DESIGN.md texts live in the private design kit.

## the rule it serves

Source components. Don't build them. We own the tokens, type, grounds, motion
budget, taste and logos; components come from existing libraries and are tuned
with our tokens. From scratch only as a last resort, with a written reason.
Every UI brief names its sources; every UI PR body carries a "Sourced from:" line.

## index

$ ls packages/ui/design-library/
- README.md            this index, in full (read order and layout)
- component-sourcing.md the rule + need -> source lookup table
- component-sourcing-lookup.png  the same lookup as one sheet, for a glance
- design-memory.md    the library index: 24 sources with best-for, licence, cost, how to pull
- workflow.md         brief -> source -> tokens -> review, six steps
- tokens.md           where the shipped values live; never hardcode them
- motion.md           motion budget and the film system
- checklist.md        the visual review gate, including the sourcing block
- refs/INDEX.md       the four north-star references and what to borrow
- refs/north-star/    SOURCE.md per site (repo, commit, SHA256); the DESIGN.md text is private
- refs/fluidfunctionalism.md   a full reference with its licence check

## pull it into context

- from a checkout: packages/ui/design-library/<page>.md
- without one: this route, or any page's .md twin
- never paste the whole directory into a context - the index exists so you
  do not have to
- taste.md (brand reasoning) is private: the private design kit, profiles/digithings/taste.md

## not here on purpose

- raster captures (reproducible, and they bloat a shipped app; each ref records
  its capture command)
- brand artwork (one canonical copy at /brand and public/brand/studio/)
- the shipped token values (packages/ui/design/tokens.css is the source of
  truth; /foundations renders it)
`;

export const MARKDOWN: Readonly<Record<string, MarkdownTwin>> = {
  "/": { file: "/index.md", body: BASELINE },
  "/foundations": { file: "/foundations.md", body: FOUNDATIONS },
  "/components": { file: "/components.md", body: COMPONENTS },
  "/rtl": { file: "/rtl.md", body: RTL },
  "/brand": { file: "/brand.md", body: BRAND },
  "/library": { file: "/library.md", body: LIBRARY },
};

/** Longest-prefix match, so `/foundations/anything` still finds its page. */
export function markdownFor(pathname: string): MarkdownTwin | null {
  if (MARKDOWN[pathname]) return MARKDOWN[pathname];
  const base = Object.keys(MARKDOWN)
    .filter((route) => route !== "/" && pathname.startsWith(`${route}/`))
    .sort((a, b) => b.length - a.length)[0];
  return base ? MARKDOWN[base] : null;
}
