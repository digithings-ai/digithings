# caniuse-lite 1.0.30001826 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/caniuse-lite/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**BUILD-ONLY (POLICY §4)** — confirms the ratified provisional direction.

- Verdict: NOT in the digisearch shipped closure; build-time-only data in every digithings release artifact measured, and not shipped in the digichat standalone runner tree either.
- Justification: browserslist compatibility data consumed only at build time by Next.js/SWC/babel/shadcn; measured absent from the digichat `.next/standalone` runner tree and from digiweb's static export; not in the digisearch Python closure.
- No NOTICE entry is required for #149. Conditional add-on: if a future published artifact ships `node_modules` containing caniuse-lite, add an attribution line instead.
- Not build-only-tooling in the sense of a build script: it is a data package that is only ever read at build time and never redistributed.

## Licence facts

- Ecosystem: npm. Inventory: `text: "CC-BY-4.0"`, `metadata_kind: "expression"`, `notice_status: "licence-file-present-no-notice"`.
- Lock record: root `package-lock.json`, version 1.0.30001826, `license: "CC-BY-4.0"`, integrity-pinned registry tarball, **no `dev: true` flag** — it is a production dependency of `next`, so npm marks it prod in the workspace lock.
- Upstream licence verified: full CC-BY-4.0 text at https://raw.githubusercontent.com/browserslist/caniuse-lite/main/LICENSE (fetched).
- Tiering: CC-BY-4.0 is not in the Tier A list, not Tier B (MPL/LGPL/EPL), not Tier C (GPL/AGPL/proprietary/unknown). It is an attribution-only data licence. If shipped it would need Tier-A-style notice treatment (attribution line plus licence); as build-only it is outside the closure per §4.
- Unmodified registry tarball, integrity-pinned; no patch, fork or vendoring. Root `package.json` overrides touch browserslist's version range only, not caniuse-lite content.

## Reachability

- digisearch (the #149 published image): Python-only closure. `grep -c caniuse` over the closure file returns **0**. npm package, so no Python path exists.
- npm dependency graph (root lock, workspaces `apps/*` and `packages/*`) — exactly two direct dependents:
  - `next@16.4.6` → `caniuse-lite ^1.0.30001579` (hard prod dependency, consumed at build time for SWC/browserslist targets).
  - `browserslist@4.29.5` → `caniuse-lite ^1.0.30001819`, reached via `@babel/helper-compilation-targets@7.29.13` ← `@babel/core@7.29.13` ← `shadcn@4.23.0` (a dependency of digichat; a CLI dev tool declared prod, never imported at runtime). shadcn also depends on browserslist directly, and `update-browserslist-db` sits under browserslist.
- No autoprefixer or postcss-preset-env in the lock. Tailwind v4 runs through `lightningcss@1.33.0`, which does NOT depend on caniuse-lite.
- Other lockfiles: `digivoice/tui/package-lock.json` and `apps/digichat/cli/package-lock.json` each have 0 caniuse-lite matches. `digidev/` and `clients/*` have no next/tailwind/browserslist. No `.browserslistrc` anywhere, so Next default modern targets apply.

## Build-only evidence (digichat Node image, excluded from #149 but measured)

- The runner stage copies ONLY `.next/standalone`, `.next/static`, `public`, `scripts/trusted-proxy-server.mjs`, `drizzle` and `config`. The deps/builder-stage `node_modules` is NOT carried over.
- Measured on the built tree in the worktree (BUILD_ID `WvqPkyn0nwfbmiJy0B2d6`, built 2026-11-19 07:21, standalone `next` 16.4.6 matching the lock): no `*caniuse*` file anywhere under `.next/standalone`.
- The only `*browserslist*` file there is `node_modules/next/dist/shared/lib/modern-browserslist-target.js`, a hardcoded 4-entry array (chrome 111, edge 111, firefox 111, safari 16.4) generated upstream at Next dev time — Next's own MIT code, containing no caniuse-lite data.
- Standalone `node_modules` top level: `@img @next @opentelemetry @swc client-only detect-libc next open powershell-utils react react-dom semver sharp styled-jsx` — no caniuse-lite, no browserslist, no `next/dist/compiled/browserslist`.
- `next/dist/compiled/browserslist` requires caniuse-lite externally, but every file requiring it is build-time (browser-target resolution, babel bundle, cssnano-simple, webpack bundle). Nothing under `next/dist/server` requires it.
- Grep over `.next/static` and `.next/server` matches only 3 source maps, and the matched text is a comment hyperlink to caniuse.com inside a buffer polyfill — a URL, not data.

## Conditions / obligations

- None while build-only: build-time consumption (reading support facts to pick compile targets and CSS prefixes) is not Sharing under CC-BY-4.0 §3(a), which conditions attribution on redistributing the Licensed Material itself. The emitted JS/CSS contains derived factual outcomes, not the database. This is the standard industry treatment and is JUDGED (legal interpretation, not advice).
- If the package files ever ship in a published artifact (e.g. a promoted assistant-ui template image), satisfy §3(a) with creator identification (caniuse-lite / browserslist contributors, data from caniuse.com), the CC-BY-4.0 licence text or URI (https://creativecommons.org/licenses/by/4.0/), and a link to the material — a NOTICE attribution line plus the package's own shipped LICENSE file covers it.
- No permissive drop-in exists: caniuse-lite IS the canonical browserslist compatibility dataset, and browserslist and next hard-depend on it. Avoiding it means a toolchain migration, not a drop-in, and is unnecessary because the package is build-only.

## Open items / caveats

- The assistant-ui reference templates (excluded from #149) are single-stage Dockerfiles that keep `node_modules` in the final image, with `next ^16.2.9/^16.3.4` — caniuse-lite files WOULD be present in those template images. They are reference templates, not digithings release artifacts; if ever promoted, add the attribution line then.
- digiweb sets `output: "export"` (static HTML/CSS/JS), so no Node runtime, no `node_modules` shipped, no Dockerfile; caniuse-lite is consumed only during `next build`.
- Judged: that the existing `.next` build is representative of the release image build (same lock and config, fresh date — but it was not rebuilt); and that no runtime path embeds the data without the string "caniuse" (no runtime import path exists, so near-certain).

## What this does not cover

- No `next build` or `docker build` was run; the existing built `.next` in the worktree was used.
- The published digichat registry image was not inspected (no registry access); the verdict is from the Dockerfile contract plus the built tree.
- No exhaustive scan of every static chunk for embedded data lacking the "caniuse" string, and no legal review of the CC-BY §3(a) "Sharing" interpretation.
- A stale comment in the digichat config points at a Cloudflare Dockerfile that no longer exists at this head; only `apps/digichat/Dockerfile` is the digichat contract.
