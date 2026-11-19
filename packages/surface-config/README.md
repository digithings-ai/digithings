# @digithings-ai/surface-config

Environment-driven endpoint resolution for the digithings surfaces (ADR D5).
One function — `endpoint(service, env)` — resolves a surface service to its
base URL for the active profile. Zero runtime dependencies: Bun, Node, and
Next server code can import it directly.

## Install

This package is workspace-only: `package.json` sets `"private": true` and
version `0.0.0`, and it is not published to npm. It is consumed inside this
monorepo, where the workspace install links it as
`@digithings-ai/surface-config`. Both export keys (`.` and `./endpoints`)
point at TypeScript source (`src/endpoints.ts`), not a build output, so a
consumer that does not compile TypeScript must transpile it.

## API

```ts
import { endpoint } from "@digithings-ai/surface-config";

endpoint(service, env?) // env defaults to process.env
```

`service` is one of `"desk" | "chat" | "mcp" | "graph" | "stack"`.
Resolution order, first match wins:

1. `DIGI_<SERVICE>_URL` (for example `DIGI_CHAT_URL`),
2. a deprecated one-release alias (`DQ_API_URL` for desk,
   `DIGICHAT_DEVKIT_URL` for chat),
3. the `DIGI_ENV` profile default,
4. otherwise it throws `endpoint("<service>") is unset for DIGI_ENV=<profile>`.

Override values are trimmed and trailing slashes are removed; a blank or
whitespace-only value is ignored.

## Environment variables and defaults

`DIGI_ENV` selects the profile: `"cloud"` uses the cloud defaults; any other
value — including unset — uses the local defaults.

| Service | `DIGI_ENV=local` (default) | `DIGI_ENV=cloud` |
|---|---|---|
| `desk` | `http://127.0.0.1:8788` | `https://dashboard-api.example.workers.dev` |
| `chat` | `http://127.0.0.1:3005` | `https://digithings.ai` |
| `mcp` | `http://127.0.0.1:8787/mcp` | unset — throws |
| `graph` | unset — throws | `https://graph.digithings.ai` |
| `stack` | unset — throws | unset — throws |

The local chat port `3005` is the default host publish port in
`docker-compose.yml` (`127.0.0.1:3005` → container `3000`). The cloud `desk`
default is a placeholder host pinned by the test suite; set `DIGI_DESK_URL`
for a real cloud desk.

## Usage

These calls are pure and run offline:

```ts
import { endpoint } from "@digithings-ai/surface-config";

endpoint("chat", {});
// → "http://127.0.0.1:3005"

endpoint("chat", { DIGI_CHAT_URL: "http://127.0.0.1:3999/" });
// → "http://127.0.0.1:3999" (override wins; trailing slash trimmed)

endpoint("desk", { DIGI_ENV: "cloud" });
// → "https://dashboard-api.example.workers.dev"

endpoint("graph", {});
// throws: endpoint("graph") is unset for DIGI_ENV=local
```

## Tests

```bash
cd packages/surface-config
bun test            # or: npm test
npm run typecheck   # tsc --noEmit
```
