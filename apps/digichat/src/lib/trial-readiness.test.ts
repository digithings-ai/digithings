import { describe, expect, it, vi } from "vitest";
import {
  createApolloReadinessClient,
  createFixtureReadinessClient,
} from "./trial-readiness";

const ID = "0123456789abcdef0123456789abcdef";
const TOKEN = "tok-abc";
const BASE = "https://apollo.example.test";

function respond(status: number, body?: unknown): typeof fetch {
  return vi.fn(async () =>
    new Response(body === undefined ? null : JSON.stringify(body), {
      status,
      headers: { "content-type": "application/json" },
    }),
  ) as unknown as typeof fetch;
}

describe("createApolloReadinessClient", () => {
  it("asks Apollo's chat-readiness endpoint with the bearer token and maps a 200 state", async () => {
    const fetchImpl = respond(200, { state: "pending_chat" });
    const client = createApolloReadinessClient({ baseUrl: `${BASE}/`, fetchImpl });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "state",
      state: "pending_chat",
    });
    const [url, init] = vi.mocked(fetchImpl).mock.calls[0]!;
    expect(String(url)).toBe(`${BASE}/api/trial/${ID}/chat-readiness`);
    expect(new Headers(init?.headers).get("authorization")).toBe(`Bearer ${TOKEN}`);
    expect(init?.method ?? "GET").toBe("GET");
    expect(init?.cache).toBe("no-store");
  });

  it.each(["pending_resources", "pending_chat", "ready", "unavailable", "failed", "expired"])(
    "passes the %s state through",
    async (state) => {
      const client = createApolloReadinessClient({
        baseUrl: BASE,
        fetchImpl: respond(200, { state }),
      });
      await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
        kind: "state",
        state,
      });
    },
  );

  it("maps 404 to unknown", async () => {
    const client = createApolloReadinessClient({ baseUrl: BASE, fetchImpl: respond(404) });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "unknown",
    });
  });

  it.each([429, 500, 502, 503])("maps %s to retry", async (status) => {
    const client = createApolloReadinessClient({ baseUrl: BASE, fetchImpl: respond(status) });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "retry",
    });
  });

  it("maps a network failure to retry", async () => {
    const fetchImpl = vi.fn(async () => {
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    const client = createApolloReadinessClient({ baseUrl: BASE, fetchImpl });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "retry",
    });
  });

  it("treats a state it does not know as retry rather than guessing progress", async () => {
    const client = createApolloReadinessClient({
      baseUrl: BASE,
      fetchImpl: respond(200, { state: "provisioning_soon" }),
    });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "retry",
    });
  });

  it("treats a malformed 200 body as retry", async () => {
    const fetchImpl = vi.fn(
      async () => new Response("not json", { status: 200 }),
    ) as unknown as typeof fetch;
    const client = createApolloReadinessClient({ baseUrl: BASE, fetchImpl });
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "retry",
    });
  });

  it("never puts the token in the URL", async () => {
    const fetchImpl = respond(200, { state: "ready" });
    const client = createApolloReadinessClient({ baseUrl: BASE, fetchImpl });
    await client.check({ registrationId: ID, token: TOKEN });
    expect(String(vi.mocked(fetchImpl).mock.calls[0]![0])).not.toContain(TOKEN);
  });
});

describe("createFixtureReadinessClient", () => {
  it("answers unknown for an unknown registration and for a wrong or missing token alike", async () => {
    const client = createFixtureReadinessClient({ [ID]: { token: TOKEN, states: ["ready"] } });
    const unknown = { kind: "unknown" };
    await expect(client.check({ registrationId: "f".repeat(32), token: TOKEN })).resolves.toEqual(unknown);
    await expect(client.check({ registrationId: ID, token: "nope" })).resolves.toEqual(unknown);
    await expect(client.check({ registrationId: ID, token: "" })).resolves.toEqual(unknown);
  });

  it("steps through the scripted outcomes and repeats the last one", async () => {
    const client = createFixtureReadinessClient({
      [ID]: { token: TOKEN, states: ["pending_resources", "retry", "ready"] },
    });
    const seen = [];
    for (let i = 0; i < 5; i += 1) seen.push(await client.check({ registrationId: ID, token: TOKEN }));
    expect(seen).toEqual([
      { kind: "state", state: "pending_resources" },
      { kind: "retry" },
      { kind: "state", state: "ready" },
      { kind: "state", state: "ready" },
      { kind: "state", state: "ready" },
    ]);
  });
});
