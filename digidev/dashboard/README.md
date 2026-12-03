# digidev dashboard

This tree is a **repo-only fixture**. It is not published in the npm package —
`digidev/package.json` `files` deliberately excludes `dashboard/` — and it is
not part of the digidev CLI.

Pages are single, self-contained `file://` documents with **zero requests**:
no build step, no framework, no external assets and no storage. Open a page
directly in a browser.

From `digidev/` in a Git checkout, use Node.js 24 and run:

```sh
npm install --no-package-lock
npm exec -- playwright install --only-shell chromium
npm test
```

On Linux, add `--with-deps` to the Playwright install command if the system
libraries are missing. Playwright selects the browser revision for the host.
The default suite checks browser layout and navigation without writing images.
Run `npm run screenshots` to regenerate the four milestone-strip PNGs under
`dashboard/screenshots/l5/`.

`npm test` runs the dashboard Vitest suite and then
`dashboard/theme/contrast.test.mjs`. The contrast suite skips source-dependent
checks when the palette registry and design-token sources are absent.
After rebuilding the palette table or editing `ui/reports.ts`, run
`npm run reports:sync` to regenerate the standalone page's inline blocks.

**Private data stays local.** The end-of-day report rendered by
`.digidev-workspace/tools/eod_report.py` contains private priorities and is
never committed. `ui/reports.html` ships an obviously fictional sample only.
To view a real report locally, copy `private/reports/eod/latest.html` to
`ui/reports.local.html`, which is **gitignored**, and open that file directly;
the sample page never loads it.
