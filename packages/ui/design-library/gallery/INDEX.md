# Section gallery — first-party index

A catalogue of **our own approved sections**, each with its code path and a screenshot, so a
new surface starts from something we shipped instead of something we liked on a feed.

Verdict on #122 replies #333 and #354; job #410. Canon: `CURRENT_UI_LANGUAGE.md` and
`packages/ui/DESIGN.md` decide the language. This index is examples, never an authority.

## Rules

- **First-party only** — sections from digiweb and `packages/ui`. Nothing from a client
  gallery, a swipe file or a third-party library.
- **Never scrape, never copy a shot.** Kargul's swipe file and similar are browse-only craft
  benchmarks (#122 #356).
- **An entry needs both** a code path in this repo and a screenshot at 1440 and 390 in the
  surface's real theme. An entry without a screenshot is indexed, not approved.
  Screenshots stay in the private design kit, at the absolute path
  `~/Code/.digidev-workspace/private/design-kit/gallery/<slug>/` (never inside this repo:
  `private/` here is not gitignored), with the capture command recorded on the row — the
  same rule that keeps reference captures out of this repo (`README.md`, "What is
  deliberately not here").
- **Approved means it passed the review step**: every scored axis ≥ 8 with an empty
  default-AI pattern list (`CURRENT_UI_LANGUAGE.md` §10.5). Score history lives in the PR or
  the review record.
- **Search here first** when starting a surface, then open the one entry that fits.
- Starts properly when the Impeccable detector trial lands; until then this index lists only
  what is already live, with its capture marked pending.

## Index

`State`: `indexed` = live code path, capture pending. `approved` = capture in
`gallery/shots/`, review passed, listed in `CURRENT_UI_LANGUAGE.md` where it teaches a rule.

| # | Section | Surface | Code path | Screenshot | State |
|---|---|---|---|---|---|
| 1 | Home tile grammar (hairline mosaic, density ladder) | digiweb | `apps/digiweb/app/page.tsx` | pending | indexed |
| 2 | Type ladder | digiweb `/foundations` | `apps/digiweb/app/foundations/page.tsx` | pending | indexed |
| 3 | Brand studio shell | digiweb `/brand` | `apps/digiweb/app/brand/page.tsx` | pending | indexed |
| 4 | RTL reference layout | digiweb `/rtl` | `apps/digiweb/app/rtl/page.tsx` | pending | indexed |
| 5 | Component index rows | digiweb `/components` | `apps/digiweb/app/components/page.tsx` | pending | indexed |
| 6 | Pixel wordmark | digiweb + `packages/ui` | `apps/digiweb/components/brand/wordmark.tsx` | pending | indexed |
| 7 | Module livery switcher | digiweb | `apps/digiweb/components/livery-switcher.tsx` | pending | indexed |
| 8 | Section rail | digiweb | `apps/digiweb/components/section-rail.tsx` | pending | indexed |
| 9 | Site nav shell (roving tab index, Escape path) | `packages/ui` | `packages/ui/src/components/NavShell.tsx` | pending | indexed |

## Adding an entry

1. Pick a section that is live on develop, not a mock.
2. Capture 1440 and 390, light and dark where the surface has both, into
   `~/Code/.digidev-workspace/private/design-kit/gallery/<slug>/`, and write the capture command on the row.
3. Add the row above with the code path and the kit path.
4. Run the review step (§10.5). Only then change `State` to `approved`.
5. If the section teaches a rule, cite it from `CURRENT_UI_LANGUAGE.md` rather than copying
   the prose here.

## Not eligible

- `apps/digiquant-web` desk sections: that app is not in this snapshot. Add them when the
  desk lands here; the paper-book table is the first one worth capturing.
- Anything from a swipe file, a client gallery, a design-skill demo or a template pack.
- The three.js card and the outside component libraries listed as skips in #122 #333.
