# Tokens — where the shipped values live

This page is a pointer, not a copy. A design library that restates token values
goes stale the first time a token changes; the library's job is to tell you
which file to read and which rule applies.

## Source of truth

| What | Where |
|---|---|
| Values (CSS custom properties) | `packages/ui/design/tokens.css` |
| Typed accessors | `packages/ui/design/tokens.ts` |
| The rendered table of shipped values | `/foundations` in this app (`designTokens`) |
| The dashboard's own ground | `digidev/dashboard/theme/tokens.css` |

Product apps import `@digithings-ai/ui/design/*` directly. Nothing in this
library, and nothing in `apps/digiweb`, is a distribution channel for tokens.

## The variables you will actually use

Dark and light are both defined; the names are stable across the two.

```
--bg            #000000 / #FFFFFF     the ground, pure, no tint
--surface       #101214 / #F5F5F7     the one raised step
--hair          rgba(255,255,255,.12) / rgba(0,0,0,.10)
--ink           #ECEEF0 / #14181B
--ink-soft  --ink-mute                meta and micro-caps
--font-stack-mono                     Geist Mono — the only face: chrome, display, body, numbers
--font-stack-sans                     legacy fallback — survives for surfaces that still set
                                      --font-sans-face; no surface here paints with it
```

Motion is in the same file (`--ease`, `--duration-*`); its budget is in
[`motion.md`](./motion.md).

## Rules that are not negotiable

1. **A hex in a component is a bug.** If the value you want is missing, add it
   to `tokens.css` with a name — do not inline it.
2. **Zero radius, one hairline, no shadow.** Depth is `--hair`, never a blur.
3. **One face: Geist Mono.** Chrome, labels, numbers *and body copy* are
   `--font-stack-mono`; `tokens.css` aliases `--font-sans` to it, so there is no
   second family to justify. Display weight stays 400 — size carries the
   hierarchy. A second face in a diff is the bug, not a style choice.
   *The one exception, and it is not a precedent:* `app/layout.tsx` loads seven
   specimen faces (Fraunces, the IBM Plex trio, Newsreader, JetBrains Mono,
   Bricolage) for the type-suite switcher. The default suite keeps the surface
   on Geist Mono (`app/globals.css` pins all three font tokens to it), but
   `components/type-store.ts` sets `--font-sans` / `--font-display` /
   `--font-mono` inline while a non-default suite is active, and the choice
   persists. That is a specimen control on the design site, not a licence to
   paint another family on a product surface.
4. **Numbers are tabular.** Anything that can change width is
   `font-variant-numeric: tabular-nums`.
5. **Colour is money, and state.** Green and red mean a number moved; the
   palette accents (`--accent-digiquant`, `--accent-digichat`, …) are per-product
   liveries, not decoration.
6. **Two grounds, both pure.** No grey ground, no gradient, no glass.

If a rule here and `tokens.css` disagree, `tokens.css` wins and this page is
wrong — fix the page.
