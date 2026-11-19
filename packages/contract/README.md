# @digiquant-io/contract

The shared contract for the digiquant desk and its API: types and pure
functions, with no React, no DOM and no I/O, so the same module runs in a
browser bundle, a Worker and a Node service.

| Entry | What it is |
|---|---|
| `@digiquant-io/contract` | Every type and helper, re-exported |
| `@digiquant-io/contract/types` | The wire types the desk and the API exchange |
| `@digiquant-io/contract/accounting-views` | Accounting view models |
| `@digiquant-io/contract/benchmark-tickers` | Benchmark ticker identity |
| `@digiquant-io/contract/book-reconciliation` | Book reconciliation shapes and helpers |
| `@digiquant-io/contract/brief-book-event` | The brief book-event shape |
| `@digiquant-io/contract/dashboard-ssot` | The dashboard's single source of truth |
| `@digiquant-io/contract/desk-manifest` | The desk manifest payload and its rail projection |
| `@digiquant-io/contract/performance-ssot` | The performance single source of truth |
| `@digiquant-io/contract/position-event-economics` | Position event economics |

```ts
import type { Position } from "@digiquant-io/contract/types";
```

Portfolio performance maths lives in `@digithings-ai/perf-math`, which this
package depends on at an exact version.

## Publishing

This package is published to npm as part of the digithings R0 release. Its
`exports` point at **TypeScript source**, not a build output, so the published
tarball is the same code the workspace consumes.

A Next.js consumer must therefore transpile it — add the package to
`transpilePackages` in `next.config.mjs`:

```js
const nextConfig = {
  transpilePackages: ["@digiquant-io/contract", "@digithings-ai/perf-math"],
};
```

A bundler that already compiles TS (Vite, tsup, Bun) resolves the source
directly and needs no extra configuration.

Tests: `npm test --workspace @digiquant-io/contract`.
Typecheck: `npm run typecheck --workspace @digiquant-io/contract`.
