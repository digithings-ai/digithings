# @digithings-ai/durable-object-reconnect

Shared reconnect for Workers that hand requests to a Durable Object owning a
container. When the platform closes the instance mid-request, the hop fails
with "Connection closed: this Durable Object instance is no longer active."
This module reconnects once through a fresh stub; if the instance is still
gone it raises a typed retryable error so the Worker answers `503` +
`Retry-After`. Dependency-free, so plain vitest can import it.

Workspace-only (`"private": true`, `0.0.0`, unpublished); `.` exports TS source `src/index.ts`.

## Exports

- `fetchDurableObject(connect, makeRequest, options?)` — fetch with one reconnect
  on eviction; fresh `DurableObjectFetcher` stub per attempt, request rebuilt each
  time (bodies are single-use); `options.attempts` defaults to 2.
- `DurableObjectFetcher` — the Durable Object stub shape, narrowed to
  `fetch(request) => Promise<Response>`; what `fetchDurableObject`'s `connect`
  callback returns.
- `DurableObjectUnavailableError` — typed retryable error; `lastError` holds the cause.
- `durableObjectUnavailableResponse(detail)` — `503` + `Retry-After: 30`, JSON body
  `{ error: "durable_object_unavailable", detail }`; the cause never goes in the body.
- `DURABLE_OBJECT_UNAVAILABLE` (`"durable_object_unavailable"`) and
  `RECONNECT_RETRY_AFTER_SECONDS` (`30`) — the body code and the retry delay.
- `isDurableObjectGone(error)` — message names a Durable Object + "no longer active"/"is gone"/"reset".
- `isNonErrorRejection(error)` — the hop rejected with a non-Error value.
- `errorMessage(error)` — safe, always-string description of any thrown value.
- `stripUrlQuery(text)` — strips URL query strings/fragments from free text and
  redacts authority credentials; scheme, host and path stay.

## Usage

```ts
import { DurableObjectUnavailableError, durableObjectUnavailableResponse,
  fetchDurableObject, type DurableObjectFetcher } from "@digithings-ai/durable-object-reconnect";

export async function runBatch(getStub: () => DurableObjectFetcher, payload: string) {
  try {
    return await fetchDurableObject(getStub, () =>
      new Request("https://runner.internal/batch", { method: "POST", body: payload }));
  } catch (error) {
    if (error instanceof DurableObjectUnavailableError) {
      return durableObjectUnavailableResponse("batch runner is restarting");
    }
    throw error;
  }
}
```

## Error behavior

Eviction gets one reconnect (the id is a name; the next call reaches the live
instance). Non-Error rejections are never retried — a replay could submit twice —
and raise the typed error at once; other errors rethrow untouched. Total failure:
`503` + `Retry-After: 30`; URL query strings are stripped from logged messages.

## Tests

```bash
cd packages/durable-object-reconnect
npm test            # vitest run
npm run typecheck   # tsc --noEmit
```
