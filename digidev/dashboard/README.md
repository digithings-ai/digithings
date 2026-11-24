# digidev dashboard

This tree is a **repo-only fixture**. It is not published in the npm package —
`digidev/package.json` `files` deliberately excludes `dashboard/` — and it is
not part of the digidev CLI.

Pages are single, self-contained `file://` documents with **zero requests**:
no build step, no framework, no external assets and no storage. Open a page
directly in a browser.

Tests run with `npm test` from `digidev/`. That command runs the Vitest suite
over `dashboard/**/*.test.ts` and then `dashboard/theme/contrast.test.mjs`,
which is a `node:test` script and is chained as
`node dashboard/theme/contrast.test.mjs` so it is not a file nothing executes.
It reports its source-dependent checks as skipped when the palette registry
and design-token sources are absent.

**Private data stays local.** The end-of-day report rendered by
`.digidev-workspace/tools/eod_report.py` contains private priorities and is
never committed. `ui/reports.html` ships an obviously fictional sample only.
To view a real report locally, copy `private/reports/eod/latest.html` to
`ui/reports.local.html`, which is **gitignored**, and open that file directly;
the sample page never loads it.
