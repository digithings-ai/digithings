# digiquant-tui

OpenTUI terminal client for the digiquant desk. Bun reconciles terminal cells
(`box`, `text`, `input`). Catalog blocks are reads of the dashboard API at
`DQ_API_URL` (default `http://127.0.0.1:8788`). A missing field is an em dash;
an empty payload stays an empty state; stub envelopes are withheld.

## Verified environment

macOS arm64, Bun 1.4.2 and tmux 3.6b, verified 2026-11-24 at commit `51776c50c3`.
Other platforms and terminal emulators are untested, not supported.

## Terminal size

- 80×24 recommended.
- 40×15 is readable but degraded: panes collapse to their titles.
- Below 64 columns the rail becomes a one-line page selector and the braille
  mark becomes the text brand `digiquant`.

## Run and CLI

```bash
bun install
DQ_API_URL=http://127.0.0.1:8788 bun src/index.tsx
```

`bun src/index.tsx --help` (or `-h`) prints usage and exits 0.
`bun src/index.tsx --version` (or `-V`) prints `digiquant-tui <version>` and
exits 0. An unknown flag prints usage to stderr and exits 1; the TUI does not
start. A catalog path such as `/brief` may be passed to open it on launch.

The frame exporter has its own CLI: `bun src/export-frame.ts --help` documents
`--out <file>` and `--captured-at <ISO>`. `--captured-at` pins the exporter's
capture field; it does not pin the frame's own dates (that row stays open).

`bun test` needs `packages/contract/src/desk-manifest`, imported from
`src/rail.test.ts` as `../../../packages/contract/src/desk-manifest`. This
client stays outside the root npm workspaces.

## Keys and recovery

The header carries the `desk: Baseline ▾` control and the path. The sidebar is
the rail: page rows come from the desk API manifest. `/` focuses the path and
filters those pages; `src/web-slots.ts` holds this client's copy of the web rail's
browser-only slots from a pre-split commit (`a5131a4bf0`), not a
guarantee that the pages, order or labels match the public web desk.

`↑` `↓` moves between pages. `→` or tab focuses a block on a catalog page;
arrows move it and shift+arrows resize it. `[` `]` change rail width, `d` opens
the desk list and `Escape` closes overlays. `r` retries the manifest and page
reads in-session after the dashboard comes back; `q` quits.

A digichat terminal tab is parked and not built here. Terminal, Gloomberb,
Vela and digichat stay on the rail; they are not drawn in this terminal.
