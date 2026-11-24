# Review checklist (a visual change passes all of these before a human sees it)

## Sourcing
- [ ] Every new component in the diff names its source in the PR body ("Sourced from: … @ version (licence)") — a from-scratch component with no written reason is a **rejection**, not a preference.
- [ ] The source's licence was read, not assumed, and recorded in `design-memory.md`'s Library index. If the source was ported, **one `THIRD_PARTY_NOTICES` ships inside the published package** and there are **no per-file headers** (`design-memory.md` hard rule 3).
- [ ] The adaptation is token-level only (colour, radius, space, type, motion). Any rewrite of a sourced component's internals means the wrong source was chosen.
- [ ] The source version or commit is pinned in the lock file.
- [ ] **No registry CLI was run against this repo.** No `npx shadcn add …`, no `components.json`, no `@/components/ui/*` output. `--overwrite` replaces same-named files and we ship same-named `button`, `dialog`, `select`, `tabs` + 8 more — a CLI run is a data-loss event, not an install. Port by reading the registry source (`design-memory.md`, hard rule 1).

## Brand
- [ ] Product names exactly as the profile spells them (digithings: all lowercase).
- [ ] Only the profile's font(s); no stray family.
- [ ] Every colour, size and space is a token; no hard-coded value in UI code.
- [ ] One accent per view; money colours only on signed money.
- [ ] Taste rules held (digithings: `~/Code/.digidev-workspace/private/design-kit/profiles/digithings/taste.md`; other brands: `profiles/<brand>/taste.md` in the private kit), including its "still forbidden" list.

## Legibility
- [ ] Body text ≥ 16 px on web; on video, captions ≥ 30 units on a 1280×720 canvas.
- [ ] Contrast AA: 4.5:1 for text, 3:1 for large text and UI marks, in light and dark.
- [ ] Line length under 80 characters.
- [ ] Density: one idea per beat or block; nothing that only an engineer would read in marketing.

## Marks and copy
- [ ] Every third-party mark is the official file, unaltered, with a recorded source and terms check; marks needing approval are out.
- [ ] Banned-term grep is clean (profile voice list: e.g. "open source" embargo, client names, "from scratch").
- [ ] Copy is plain and specific; every CTA says what happens.

## Interaction and motion
- [ ] Keyboard focus visible; pointer cursors come from the kit, not app code.
- [ ] Reduced motion respected.
- [ ] Video: no A-B-A flicker, no one-frame luma jumps, cut points land on the shared hot point.

## Evidence (attach to the PR or review)
- [ ] Screenshots at 3 widths (e.g. 390, 1024, 1440) in light and dark; key states (empty, loading, error, hover/focus).
- [ ] A recording for any interaction or motion.
- [ ] The tested revision, route, viewport and data source named.
