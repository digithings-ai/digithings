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
--font-stack-mono                     Geist Mono — chrome, display, numbers
--font-stack-sans                     Inter — body copy only
```

Motion is in the same file (`--ease`, `--duration-*`); its budget is in
[`motion.md`](./motion.md).

## Rules that are not negotiable

1. **A hex in a component is a bug.** If the value you want is missing, add it
   to `tokens.css` with a name — do not inline it.
2. **Zero radius, one hairline, no shadow.** Depth is `--hair`, never a blur.
3. **Type is mono-first.** Chrome, labels and numbers are `--font-stack-mono`;
   body copy is the one place Inter appears. Display weight stays 400.
4. **Numbers are tabular.** Anything that can change width is
   `font-variant-numeric: tabular-nums`.
5. **Colour is money, and state.** Green and red mean a number moved; the
   palette accents (`--accent-digiquant`, `--accent-digichat`, …) are per-product
   liveries, not decoration.
6. **Two grounds, both pure.** No grey ground, no gradient, no glass.

If a rule here and `tokens.css` disagree, `tokens.css` wins and this page is
wrong — fix the page.
