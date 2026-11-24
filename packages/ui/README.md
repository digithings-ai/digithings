# @digithings-ai/ui

The shared React component layer for the digithings surfaces: the terminal and
emblem grammar, `ThemeProvider`, motion primitives, the chat kit
(`assistant-ui` skins), the finance chart shells and the stylesheets that pin
them. Design tokens and primitives live under `./design/*`; hero-banner and
former digichat-ui entrypoints ship as subpaths of this package. No bundled
data, and no network I/O at import time or in ordinary rendering. Network
access is opt-in: `fetchRepoActivityLive` fetches GitHub only when a caller
enables the live repo-activity refresh, and the chat image copy action fetches
an image when it is a URL rather than a data URI. The repo-activity,
artifacts-panel and replay tests inject a fake `fetch` and run offline; the
chat image copy action's network path is not covered by a test.

```tsx
import { Terminal, ThemeProvider } from "@digithings-ai/ui";
import "@digithings-ai/ui/styles/web-theme.css";
import "@digithings-ai/ui/design/tokens.css";
import "@digithings-ai/ui/design/site/site.css";

export function InstallHero() {
  return (
    <ThemeProvider>
      <Terminal
        title="digithings — setup"
        lines={[
          { kind: "cmd", text: "npm i @digithings-ai/ui" },
          { kind: "ok", name: "installed", text: "1 package in 1.2s" },
          { kind: "gap" },
          { kind: "out", text: "Kit ready; subpaths unchanged." },
        ]}
      />
    </ThemeProvider>
  );
}
```

`ThemeProvider` takes `children` and an optional `dir` — the theme itself is
resolved on the client and written to `<html data-theme>`; pass no theme prop.
`Terminal` renders `lines` (typed `TermLine[]`), not children, and requires a
`title` for the window bar.

## Subpath map

One npm tarball; import the narrowest subpath you need. CSS entries end in `.css`, the three plain-JS design entries (`./design/quant-native`, `./design/app-shell-terminal`, `./design/html-escape.js`) are JavaScript, the two `./design/*.json` entries are JSON, and everything else is TS/TSX source (see `exports` in [`package.json`](package.json)).

| Area | Subpath prefix | Notes |
|------|----------------|-------|
| **Kit** | `@digithings-ai/ui` | Barrel (`.`), `./theme`, `./ui`, `./cn`, `./chart-scale`, `./data/modules`, `./data/subsystems`, … |
| **Kit — chat** | `@digithings-ai/ui/chat/*` | Thread, launcher, skins, transcript, stock surfaces |
| **Kit — styles** | `@digithings-ai/ui/styles/*` | Product CSS bundles (`web-theme`, `chat-*`, finance, nav, …) |
| **Design** (was `@digithings-ai/design`) | `@digithings-ai/ui/design/*` | `tokens.css`, `palettes.css`, `tokens`, `fonts`, `quant-native`, `app-shell-terminal`, `site/*`, `releases.json`, `motion.json` |
| **Hero banner** (was `@digithings-ai/hero-banner`) | `@digithings-ai/ui/hero-banner` | `./hero-banner/definitions`, `./hero-banner/web` |
| **digichat-ui** (folded) | `@digithings-ai/ui/digichat-ui` | `./digichat-ui/styles/session.css`, `./digichat-ui/styles/cursor.css` |

The kit grammar, the tokens-never-literals rule and the chart house rules are
described in [`DESIGN.md`](DESIGN.md), [`CHAT_THEME.md`](CHAT_THEME.md) and
[`CHARTS.md`](CHARTS.md).

## Publishing

This package is published to npm as part of the digithings R0 release. Its
`exports` point at **source** — TypeScript for most entries, plain JavaScript
for three design entries, plus CSS and JSON — not a build output, so the
published tarball is the same code the workspace consumes.

Checklist for publish/unpublish and orphan registry names: [`PUBLISH.md`](PUBLISH.md).

A Next.js consumer must therefore transpile it — add the package (and workspace
transitives such as `@digithings-ai/perf-math` if you depend on them) to
`transpilePackages` in `next.config.mjs`:

```js
const nextConfig = {
  transpilePackages: [
    "@digithings-ai/ui",
    "@digithings-ai/perf-math",
  ],
};
```

A bundler that already compiles TS (Vite, tsup, Bun) resolves the source
directly and needs no extra configuration. The source subpaths carry the
`"use client"` directive; in the built `dist` only `dist/hero-banner/web.js`
keeps it — the tsup `onSuccess` hook re-adds it there because bundling strips
module-level directives (#329) — while `dist/index.js` has none. `react` and
`react-dom` are peers; `@assistant-ui/react` is a peer because the chat entries
import it.

Two more settings are needed on a fresh Next.js app, and neither failure names
its own cause:

- **`moduleResolution: "bundler"`** in `tsconfig.json` (`node16` and `nodenext`
  also work). The export map has no `main`, so the legacy `node` resolution
  cannot resolve the subpaths at all.
- **`declare module "*.css";`** in a `.d.ts` the app includes. Every CSS entry
  in the subpath map is a side-effect import; without the declaration the build
  stops with `Cannot find module or type declarations for side-effect import of
  '@digithings-ai/ui/styles/brand-wordmark.css'`. The package ships its own
  declaration at `src/components/chat/gallery-thread/css.d.ts`, but nothing in
  the export map or a `types` field pulls it into a consumer's program, so the
  app still needs one of its own.

The published `@digithings-ai/ui@0.3.0` tarball was verified in a separate
environment: installed into an empty Next 15.5.29 / React 19 app, `next build`
exited 0 with four static pages, and the emitted stylesheet still carried
`--brand-wordmark`. That check was run outside this repository, not in it.
Import the export key — `@digithings-ai/ui/styles/brand-wordmark.css` — rather
than reaching for that path on disk: the key resolves to `./src/styles/…`, and
that directory does not exist.

Tests: `npm test --workspace @digithings-ai/ui`.
