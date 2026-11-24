# ADR: Surfaces 1.0 architecture

- Status: accepted 2026-10-10 (board confirmation on REF-2694). Amended 2026-10-10 with the maintainer's locked picks (REF-2693 `surfaces-brief`): the Brief desk is the one digiquant app (D2), and the DigiChat devkit is TUI-first with a full CLI (D9). The public MCP hostname (D5) stays a human gate. **Amended 2026-10-23 (factual corrections only; the decisions stand):** `clients/` and `digivoice/tui/` are on `develop`; `apps/digiquant-app` was parked rather than deleted; the shared font loader is `Geist_Mono` only, while digichat and `digiquant-app` still load `Inter` from their own layouts (digichat fixed in digithings#370, 2026-11-24); `apps/dashboard` pins Next 16.4.0.
- Date: 2026-10-10
- Scope: DigiChat, digiquant, DigiVoice and the dashboard, on the TUI and the web.
- Companion: [`parity-matrix.md`](parity-matrix.md). The matrix is the source of truth for scope; this ADR fixes the shape every row is built on.
- Evidence ref: `cursor/ui-surfaces-d8c5` at `35ee78cf8` (PR #4986). That branch has since merged: `clients/` (all four packages) and `digivoice/tui/` are on `develop` (checked 2026-10-23 with `git ls-tree develop clients/`).

## Context

Code-presence audit, not run-tested:

- **Three TUIs, two OpenTUI flavours, one non-TUI.** `clients/digichat-tui`, `clients/digiquant-tui` and `clients/digichat-devkit` use `@opentui/react` 0.5.14 on Bun. `digivoice/tui` uses `@opentui/core` ^0.5.10 in plain JS. `digiquant/src/digiquant/cli/` is a Python argparse CLI. It is not a TUI and it is not a parity surface.
- **Shared render models already work.** `clients/digichat-tui/src/wordmark.tsx` imports `packages/ui/src/components/chat/digichat-wordmark.ts`, which is the same cell model the web `DigichatWordmark.tsx` draws. The digiquant TUI tearsheet renders from the shared `finance-tearsheet` model. The pattern is proven. It is just not applied everywhere.
- **The wordmark glyph table is still copied.** `digivoice/tui/src/hero.js`, `clients/digiquant-tui/src/mark.ts` and both `FooterWordmark.tsx` files (`apps/digithings-web/components/landing/`, `apps/digiquant-web/app/_chrome/`) carry their own cells. `QuantWordmark` and `PixelWordmark` now render `@digithings-ai/ui/hero-banner` instead. [Corrected 2026-10-23: the original list cited `PixelWordmark.tsx` and `digivoice-wordmark.js` under the web apps; both have since moved or gone.]
- **There are two digiquant web desks.** `apps/digiquant-web/app/app/*` imports the TUI catalog, so its pages match by construction. `apps/digiquant-app` (catch-all `[[...path]]`) hand-copies it in `lib/pages.ts` and `lib/nav.ts`, and it drifts (REF-2700 audit: 1 block TUI-only, 23 web-only). Resolved in D2: the desk stays, the terminal app folds into it.
- **Fonts.** One loader, `packages/ui/design/fonts.ts`, loads `Geist_Mono` only. Every surface `app/fonts.ts` re-exports it and none calls `next/font`: `digithings-web`, `dashboard` and `digiquant-web` from the start, and `apps/digichat`'s three route groups since digithings#370 (2026-11-24). One consumer remains: `apps/digiquant-app` still calls `next/font` itself and loads `Inter`, and `font-tokens.contract.test.ts` keeps it as the only pending entry (REF-3449). `packages/ui/design/tokens.css` maps `--font-sans` to the mono stack on themed surfaces, so `Inter` was loaded there and never painted. [Corrected 2026-10-23: the original audit counted five `fonts.ts` files and four `Inter` loaders in them. Updated 2026-11-24: digichat is off the pending list.]
- **Endpoints.** `DQ_API_URL ?? "http://127.0.0.1:8788"` is repeated in 8 TUI files. `DIGICHAT_DEVKIT_URL` defaults to `:3000`. The web apps each carry their own. The cloud hosts that exist today are `digithings.ai/api/chat*` and `/api/embed*` (`apps/digichat-cloudflare`), `graph.digithings.ai` and `key.digithings.ai` (`apps/digithings-stack-cloudflare`) and `dashboard-api.example.workers.dev`. The dashboard-api `POST /mcp` (`apps/dashboard-api/src/mcp.ts`) is **local `wrangler dev` only**. Its header says that a public hostname is a human gate.
- **Motion.** On the web: `--ease` / `--ease-glide` `cubic-bezier(0.22,1,0.36,1)` with a `linear()` twin, `--duration-hover` 0.18s, `--duration-reveal` 0.6s and `--duration-copied` 1.5s, plus a reduced-motion contract test (`packages/ui/src/styles/reduced-motion.contract.test.ts`). In the TUIs: literal numbers (spinner 80 ms, caret 530 ms, wordmark tick 40 ms, DigiVoice `BUILD_MS` 1400, desk clock 100 ms, welcome type-on 16 ms/char), and **no reduced-motion switch**. The only escape is `DIGICHAT_WORDMARK_MS`, which freezes one wordmark.
- **Chat backends split (matrix C1).** The DigiChat TUI reads `DQ_API_URL` `/chat/sessions/*` on the digiquant runner. The DigiChat web uses its own BFF (`/api/chat`, `/api/v1/chat`, which re-exports the same `POST`, and `/api/conversations`).
- **Dashboard CSP is a closed list** (`apps/dashboard/lib/security-headers.mjs`, mirrored to `apps/digiquant-web/public/_headers`, guard test `security-headers.test.ts:36`). `frame-src` has no digiquant web origin. `connect-src` has no TUI host.

## Decisions

### D1. TUI foundation: OpenTUI on Bun, with shared models in `packages/ui`

- Every Surfaces 1.0 TUI is OpenTUI on Bun. DigiChat and digiquant stay on `@opentui/react`. DigiVoice stays on `@opentui/core` in JS (REF-2701, already in review). A rewrite buys no parity. All three pin the **same OpenTUI minor**. One bump moves all three.
- Anything both a TUI and a web page draw is a **framework-free TS model** in `packages/ui` that returns cells or lines, not JSX. Web and TUI are thin painters over it. This is the `digichat-wordmark.ts` pattern, which is already shipped. New shared models: `wordmark` (one glyph table and one build/glint timeline for DIGICHAT, DIGIQUANT, DIGIVOICE and DIGITHINGS), `spinner`/`status`, and every desk block formatter that the web also renders.
- DigiVoice JS imports the compiled model, or a generated `glyphs.json`, rather than keeping its own table.
- The Python `digiquant` CLI is out of scope for parity. It stays an operator tool.

### D2. Web layer: one web surface per product, and the catalog is the contract

- Parity pairs: DigiChat TUI ↔ `apps/digichat`. digiquant TUI ↔ **the Brief desk** (`apps/digiquant-web` `/app/*`, pixel logo top-right, tiles). DigiVoice TUI ↔ none (TUI-only, with the web hero only on marketing). The dashboard is web-only, and it previews the others until it retires (below).
- **The Brief desk is the one digiquant app** (locked by the maintainer, 2026-10-10). `apps/digiquant-web` serves the marketing site at `/` (the #4986 pixel-logo hero replaces the live digiquant.io landing) and the desk at `/app/*`. There is no second digiquant web app.
- **Update 2026-10-11 (the maintainer):** the Brief desk is served at `/app` (`/app/brief` → `/app`), and `apps/digiquant-app` retires now rather than after the fold; only its keyboard shortcuts were ported (`docs/surfaces/digiquant-app-shortcuts.md`). The `/fx/*`, `/settings` and tier-ladder carry-overs below stay open on the desk. [Corrected 2026-10-23: the package was parked, not deleted. It is still in the tree and is an input to the consolidation in `docs/plans/deslop-epic.md` (slice UC).]
- **`apps/digiquant-app` (the "terminal" web app) folds into the desk, then retires.** It is the same product. The desk takes over what only the terminal has: `/fx/*` (summary, ideas, rates, watch, settings), `/settings` and `/settings/paper`, and the desk access/tier ladder (including the client_repo group lock). When those pages render on the desk with live data, `apps/digiquant-app` is deleted in its own PR. Nothing new is built on it in the meantime.
- **`apps/dashboard` retires** once the Brief desk has live data. Until then it keeps the D7 previews; after that the desk is the operator surface.
- **The digiquant page/block catalog has one copy.** Move `clients/digiquant-tui/src/catalog.ts` to `packages/ui` (or a `packages/digiquant-catalog`). The TUI and the desk both import it. The hand copies in `apps/digiquant-app/lib/pages.ts` and `lib/nav.ts` go away with that app, which removes the drift class instead of fixing rows one by one (REF-2700).
- The web keeps Next.js and the existing apps. No new framework.

### D3. Chat backend: the DigiChat BFF, for both TUIs (matrix C1, Q6)

- The DigiChat TUI and the digiquant desk chat (TUI and web) talk to the **DigiChat BFF**: `/api/v1/chat` for send and stream, and `/api/conversations` for threads. BYOK (C5), MCP (C6), attachments (C4) and tenant (C10) already live behind that BFF. Wiring the TUI to the runner would mean building them twice.
- The runner `/chat/sessions/*` is no longer a client contract. It may stay as an internal endpoint until nothing calls it.
- The TUI authenticates to the BFF with the same session or bearer the BFF already accepts for `/api/v1`. A terminal-only login, if one is needed, is a device-code hop. It shares the MCP OAuth hop decision in C6.

### D4. One font config

- **The web face is Geist Mono, and no other face is loaded.** The `next/font` call lives once, in `packages/ui/design/fonts.ts` (REF-3000): `Geist_Mono`, `subsets: ['latin']`, `variable: '--font-mono-face'`, `display: 'swap'`, exported as `fontVariables`. Every surface's `app/fonts.ts` re-exports it — a one-line file, no face of its own — and its root layout puts `fontVariables` on `<html>`. A contract test (`packages/ui/src/styles/font-tokens.contract.test.ts`) asserts that re-export, that `next/font` is called in the shared loader and nowhere else, and that no surface names a retired face. `Inter` is gone from every surface, including digichat's three route groups (digithings#370). `--font-stack-sans` is an alias of `--font-stack-mono`, so even an unthemed `:root` paints the mono stack.
- **TUIs cannot choose a font.** The terminal owns it. The TUI "font config" is the pixel wordmark, built from cells and so font-independent, plus a README line ("set your terminal to Geist Mono"). No TUI code depends on the glyph metrics of any font beyond the braille and half-block ranges that the wordmark already uses.

### D5. One local/cloud endpoint config

- A single module, `packages/surface-config/src/endpoints.ts`, has no dependencies and works on Bun, Node and Next.js server code. It exports `endpoint(service, env?)` for `service ∈ { desk, chat, mcp, graph, stack }`.
- Resolution order: `DIGI_<SERVICE>_URL`, then the profile default for `DIGI_ENV` (`local` | `cloud`, default `local`), then an error. There is no silent fallback to a cloud host.
- The `local` profile is today's ports: desk `http://127.0.0.1:8788`, chat `http://127.0.0.1:3000` (`next dev` default, and the devkit default), mcp `http://127.0.0.1:8787/mcp` (dashboard-api `wrangler dev` default port). Note: the dashboard `frame-src` allows `:3005`, not `:3000`. REF-2703 pins one port and makes the profile and the CSP agree. The `cloud` profile has only the hosts that exist and are approved: chat `https://digithings.ai`, graph `https://graph.digithings.ai`, desk `https://dashboard-api.example.workers.dev`. **cloud `mcp` stays unset** until a public MCP hostname is approved. That is a human gate per `apps/dashboard-api/src/mcp.ts` and goes to REF-2703 as an [external]/[security] card.
- `DQ_API_URL` and `DIGICHAT_DEVKIT_URL` stay as deprecated aliases for one release, and then they go. Web apps read the same names server-side. Browser code gets only what a route hands it, never a `NEXT_PUBLIC_` copy of the MCP key.
- Every `connect-src` / `frame-src` origin a profile can produce is listed **exactly** in `security-headers.mjs`, and the guard test enforces it. No wildcards. Adding an origin is a security-posture change, so it gets its own reviewed PR.

### D6. Motion tokens: one JSON, generated into CSS and read by the TUIs

- Source: `packages/ui/design/motion.json`. It is plain JSON, so TS, JS, Python (DigiVoice CLI) and Lua (Hammerspoon banner) can all read it:

```json
{
  "ease":      { "house": [0.22, 1, 0.36, 1] },
  "duration":  { "hover": 180, "reveal": 600, "copied": 1500, "build": 1400 },
  "frame":     { "tick": 40, "spinner": 80, "caret": 530, "type": 16, "clock": 100 },
  "reduced":   { "duration": 0, "frame": null }
}
```

- Units: integer milliseconds. Easing is a cubic-bezier 4-tuple. The CSS `linear()` spring twin stays hand-written in `tokens.css` behind `@supports`, because it is a rendering of `house`, not a separate token.
- The web gets it through a small generator, or a contract test, that keeps `--duration-*` and `--ease` in `tokens.css` equal to the JSON. `prefers-reduced-motion` keeps working as it does now.
- **TUI reduced motion:** `DIGI_REDUCED_MOTION=1` (also honoured: `NO_MOTION=1`). When it is set, every animated element draws its **final frame**. The wordmark draws at full build with no glint, the type-on shows the full text, the caret is steady, and the spinner becomes a static `·` with its status text kept. `DIGICHAT_WORDMARK_MS` becomes the test-only freeze it already is in practice.
- This unblocks REF-2702: the hero banners consume `duration.build`, `frame.tick` and `ease.house` from the JSON on both the web and the TUI.

### D7. Dashboard previews: live iframes for web surfaces, recorded frames for TUIs

- The web previews (DigiChat, the Brief desk) are iframes. Each origin is named exactly in `frame-src` (D5), and the change is approved as its own security PR.
- **TUI previews are not live sockets in 1.0.** The three TUIs are on different runtimes, and a live render needs a `connect-src` host and a server-side PTY. Instead, each TUI exports recorded frames with OpenTUI `captureCharFrame()` (already used in `clients/digiquant-tui` tests). The dashboard renders them as text in Geist Mono. This needs no CSP change, works offline and is safe for screenshots. A live TUI preview is a post-1.0 decision.

### D8. Gloomberb and LuxAlgo/Vela (matrix Q7)

- On the web: they stay behind their flags. Gloomberb is default-off since #5245. Featuring them waits on the REF-2704 legal and vendor-terms review.
- On the TUI: **link out, no text-mode re-implementation** in 1.0. The page shows its catalog entry, a one-line status and the web URL from `endpoint("desk")`. A text-mode chart is a separate, post-1.0 decision.

### D9. DigiChat devkit: TUI-first, with a full CLI; web devkit is phase 2

- `clients/digichat-devkit` is a **TUI** with the same look as the digiquant and DigiVoice TUIs (D1 foundation, shared wordmark and motion). It is for local deployment: configure an instance (sessions, UI theme/layout, tools, connectors, MCP servers, prompts, skills, tenant, invite link) and export it as a config file or a Docker setup that launches locally with all MCP tooling and APIs connected.
- **Every TUI function has a CLI subcommand** in the same binary, so an agent or a human drives the same app: non-interactive flags, JSON output (`--json`), non-zero exit on failure. The TUI and the CLI call one command layer; the TUI holds no logic the CLI cannot reach.
- Endpoints come from D5 (`endpoint("chat")`, `endpoint("mcp")`); the old `DIGICHAT_DEVKIT_URL` is an alias for one release.
- **No web devkit in 1.0.** The web version (clients customize a chat and deploy it on a ~2-week trial tenant / Cloudflare Worker) is phase 2, on its own parked ticket.

## Consequences

- REF-2695 owns D4 and D6 (the fonts contract, `motion.json` and the TUI reduced-motion switch). REF-2703 owns D5. REF-2700 owns the catalog move in D2 and the digiquant TUI ↔ desk parity. The fold of `apps/digiquant-app` into the desk and its retirement are Claude-bench slices on REF-2693. REF-2699 owns D3. REF-2698 owns D7 and the exact-origin CSP PR. REF-2702 builds on the shared wordmark model (D1) and the motion tokens (D6). REF-2704 owns D8. REF-2696 owns D9.
- Rejected: one web terminal render for all TUIs (three runtimes, CSP cost). A shared `fonts.ts` import (`next/font` needs literal options). Keeping the runner as the DigiChat TUI backend (it duplicates BYOK, MCP and attachments). A CSS-first motion source (TUIs cannot read CSS). Keeping `apps/digiquant-app` as a second digiquant web app (it duplicates the desk and its catalog drifts). A web devkit in 1.0 (phase 2).
- Open, not decided here: the public MCP hostname (the maintainer, human gate).
