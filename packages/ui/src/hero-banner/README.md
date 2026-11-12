# Hero banner (`@digithings-ai/ui/hero-banner`)

One banner definition, rendered to a terminal (half-blocks, OpenTUI) and to the web
(canvas). Spec: [`docs/architecture/hero-banner-spec.md`](../../../../docs/architecture/hero-banner-spec.md).

```ts
import { BANNERS } from "@digithings-ai/ui/hero-banner/definitions";
```

| Subpath | Role |
|---------|------|
| `@digithings-ai/ui/hero-banner` | Engine: `sampleBanner`, `canonicalLayout`, `fitTerminal`, animation builders, layout maths |
| `@digithings-ai/ui/hero-banner/definitions` | Shipped banner definitions (`BANNERS`), one per module |
| `@digithings-ai/ui/hero-banner/web` | Canvas renderer for React surfaces (`react` is an optional peer) |

Next.js consumers transpile `@digithings-ai/ui` (hero-banner is a subpath of that package).

Tests: `npm run test:hero-banner --workspace @digithings-ai/ui` (Bun). Build (type
declarations): `npm run build --workspace @digithings-ai/ui`.
