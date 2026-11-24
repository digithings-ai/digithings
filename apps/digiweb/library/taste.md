# digithings taste override

Read this before any direction-setting or review skill (impeccable, frontend-design, emil-design-eng, ui-review, web-design-guidelines). Where a skill disagrees with this file, this file wins. Where this file disagrees with `packages/ui/design/tokens.css`, the tokens win.

## The look in one line
A terminal that reports state precisely: pure grounds — true black in dark, true white in light — one mono voice, square corners, hairline depth, ink standing in for any accent, and colour spent only as a signal.

## Intended here (generic skills flag these as AI tells; for digithings they are the brand)
- Pure grounds (`--bg` **#000000** dark, **#FFFFFF** light — Chris, 2026-11-23: "complete black backgrounds" dark, "complete white" light) with **no accent in the base theme** — white, grey, black only (Chris, 2026-11-23: "no accent just white, gray and black tones for the base digithings"). Module liveries live in their scope classes on module surfaces, one per view, never in base chrome.
- Geist Mono for everything: headings, body, labels, numbers, buttons. No second family. Display type is weight 400 — size carries the hierarchy.
- Mono micro-labels for chrome and data (table heads, figure captions, pane chrome). Prose stays sentence case.
- Square corners everywhere (`--r-*` = 0). Circles only where geometry needs them: live dots, spinners, avatars.
- Hairline borders as the only depth cue on content. Shadows only on floating overlays (menu, tooltip, toast, command palette).
- Faint grid and glyph fields as texture (the film and hero banners), always behind content and never louder than it.

## Still forbidden (the generic tells that do not apply to us stay forbidden)
- Cream or paper backgrounds with serif display type; terracotta or clay accents.
- Gradient washes, glass, glow blobs, purple-to-blue heroes.
- Identical rounded SaaS cards with soft grey shadows.
- One word in a headline set in italic, bold or a different colour.
- `→` glued to link or button text; `WORD — fragment` labels; `A · B · C` meta strings as decoration.
- Numbered markers (01 / 02) on content that is not a sequence.
- Scattered fade-and-slide entrances on every section. One orchestrated moment per surface.
- Lift-on-hover cards. The tile does not move.

## Colour domains (never blend)
- Identity: ink. The base theme defines **no accent token**; module liveries (`--accent-digi*`) live only in their scope classes on module surfaces.
- Money: `--up` / `--down` / `--warn`. Only on signed financial reads. A livery never repaints them.
- Status and danger: `--status-*`, `--danger`. Not money, not identity.

## Words
- digithings and every digi* module name: lowercase, always, including at the start of a sentence.
- Plain, direct, specific. Numbers and names over adjectives. No hype, no emoji in product text.
- Never "open source" in public copy until January 2027. "digithings.ai" under the wordmark is fine.
- Never a client name in anything public or cloud-hosted.

## Third-party marks
Official file, unaltered, or nothing. If the owner's terms need approval, leave it out; never substitute plain text. See `logos.md`.

## References we adapt (never clone)
Linear, Vercel, x.ai, OpenCode: `refs/north-star/<site>/SOURCE.md` for provenance, text in the private design kit. Borrow structure (spacing scale, type steps, hierarchy by weight and ink), never a palette, logo, signature graphic or hero.
