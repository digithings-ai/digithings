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

## End-to-end smoke

The #81 acceptance pass pinned this dependency-free Bun run (no new packages):

```ts
import { BANNERS } from "@digithings-ai/ui/hero-banner/definitions";
import { nextTickMs, sampleBanner, settledSvg } from "@digithings-ai/ui/hero-banner";
const def = BANNERS.digithings; // seed 0xd161
for (const t of [0, 40, 200, 1200]) sampleBanner(def, { t, motion: "full" });
const r = sampleBanner(def, { t: 5000, motion: "reduced" });
if (r.phase !== "still" || nextTickMs(def, r.phase) !== null) throw new Error("reduced");
if (def.label !== def.id) throw new Error("label");
if (!settledSvg(def).includes('viewBox="0 0 88 10"')) throw new Error("settled");
```

It proves the documented subpaths resolve, the settled frame is deterministic
at 88x10, reduced motion stops the clock, and the label is the lowercase module id.

Tests: `npm run test:hero-banner --workspace @digithings-ai/ui` (Bun). Build (type
declarations): `npm run build --workspace @digithings-ai/ui`.
