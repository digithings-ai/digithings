# Brand and design

Both start from the same running app, digiweb. Do not hand-draw a logo, a wordmark, a token or a
tile: change the studio, the preset or the live code that documents them.

```bash
npm run dev --workspace @digithings-ai/digiweb -- --port 4013
# brand studio  http://127.0.0.1:4013/brand/
# design reference  http://127.0.0.1:4013/
```

## Brand work

`/brand` composes the logo and the 4×4 hero wordmark, previews every upload format, exports PNG and SVG,
and renders all 15 module banners from `packages/ui/src/hero-banner/definitions/index.ts`.
The canonical upload artboards live in `apps/digiweb/public/brand/studio/` (no `packages/brand/` exists); the wordmark component is `packages/ui/src/components/brand/BrandWordmark.tsx`.

**The studio SVGs are inline-only.** Every file in that directory paints `currentColor`, or carries no paint of its own and takes it from the host page's classes. Loaded through `<img>`, `<picture>` or a CSS `background-image`, `currentColor` resolves inside the image's own document, so it renders black — invisible on the dark ground, which is the default. Consume them as a CSS `mask`, as inline SVG markup, or through `BrandWordmark`; never as an image. No light or dark variants ship and no theme swap is wired: one source, recoloured by the consumer.

## Design work

`/` is the **baseline design document**: the eight rules the shipped surfaces already follow, each
with a live witness and a specimen in the real tile grammar. `/foundations` is the token table,
`/components` the kit index, and `/rtl` the direction proof. Read it before restyling a surface, and
change it only by changing the live code it documents.

**Read [`packages/ui/design-library/README.md`](../../packages/ui/design-library/README.md)
before adding or restyling a component.** It is the one-page entry point; the
details load on demand. The standing rule is **source components, don't build
them** — the need → source lookup is
[`component-sourcing.md`](../../packages/ui/design-library/component-sourcing.md)
(one-page sheet: `component-sourcing-lookup.png`). Every UI brief names its
sources and every UI PR body carries a `Sourced from:` line.

The backlog of elements still to absorb is
[`docs/design/live-ui-inventory.md`](../design/live-ui-inventory.md) — every shipped surface, with
what digiweb already carries marked. And pointer cursors are kit-level here: an app-local `cursor-*`
utility is refused by the canon guard (`apps/digiweb` excepted), so a missing cursor means a missing
kit part rather than a missing utility.
