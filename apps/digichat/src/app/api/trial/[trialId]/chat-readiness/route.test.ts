import { afterEach, describe, expect, it, vi } from "vitest";
import { GET } from "./route";
import { setTrialReadinessClientForTests } from "@/lib/trial-gate";
import {
  createFixtureReadinessClient,
  type TrialReadinessClient,
} from "@/lib/trial-readiness";

const ID = "0123456789abcdef0123456789abcdef";
const TOKEN = "tok-abc";

function call(id: string, headers: Record<string, string> = {}) {
  return GET(new Request(`http://localhost/api/trial/${id}/chat-readiness`, { headers }), {
    params: Promise.resolve({ trialId: id }),
  });
}

function useFixture(states: Parameters<typeof createFixtureReadinessClient>[0][string]["states"]) {
  setTrialReadinessClientForTests(
    createFixtureReadinessClient({ [ID]: { token: TOKEN, states } }),
  );
}

afterEach(() => setTrialReadinessClientForTests(null));

describe("GET /api/trial/[trialId]/chat-readiness", () => {
  it.each([
    "pending_resources",
    "pending_chat",
    "ready",
    "unavailable",
    "failed",
    "expired",
  ] as const)("returns the %s state, uncached", async (state) => {
    useFixture([state]);
    const res = await call(ID, { authorization: `Bearer ${TOKEN}` });
    expect(res.status).toBe(200);
    expect(res.headers.get("cache-control")).toBe("no-store");
    await expect(res.json()).resolves.toEqual({ state });
  });

  it("answers a missing token as unknown without asking Apollo", async () => {
    const check = vi.fn();
    setTrialReadinessClientForTests({ check } as unknown as TrialReadinessClient);
    const res = await call(ID);
    expect(res.status).toBe(404);
    expect(check).not.toHaveBeenCalled();
  });

  it("answers a wrong token and an unknown id with the same 404 body", async () => {
    useFixture(["ready"]);
    const wrong = await call(ID, { authorization: "Bearer nope" });
    const other = await call("f".repeat(32), { authorization: `Bearer ${TOKEN}` });
    expect(wrong.status).toBe(404);
    expect(other.status).toBe(404);
    expect(await wrong.text()).toBe(await other.text());
  });

  it("answers a malformed id as unknown without asking Apollo", async () => {
    const check = vi.fn();
    setTrialReadinessClientForTests({ check } as unknown as TrialReadinessClient);
    const res = await call("not-an-id", { authorization: `Bearer ${TOKEN}` });
    expect(res.status).toBe(404);
    expect(check).not.toHaveBeenCalled();
  });

  it("ignores a non-bearer Authorization header", async () => {
    useFixture(["ready"]);
    const res = await call(ID, { authorization: `Basic ${TOKEN}` });
    expect(res.status).toBe(404);
  });

  it("answers an unreadable status as a retryable 503, uncached", async () => {
    useFixture(["retry"]);
    const res = await call(ID, { authorization: `Bearer ${TOKEN}` });
    expect(res.status).toBe(503);
    expect(res.headers.get("cache-control")).toBe("no-store");
  });

  it("never echoes the token", async () => {
    useFixture(["ready"]);
    const res = await call(ID, { authorization: `Bearer ${TOKEN}` });
    expect(await res.text()).not.toContain(TOKEN);
  });
});
