import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  TRIAL_TOKEN_HEADER,
  getTrialReadinessClient,
  readTrialGate,
  setTrialReadinessClientForTests,
} from "./trial-gate";
import { createFixtureReadinessClient, type TrialReadinessClient } from "./trial-readiness";

const ID = "0123456789abcdef0123456789abcdef";
const TOKEN = "tok-abc";

function req(headers: Record<string, string> = {}) {
  return new Request("http://localhost/api/chat", { headers });
}

afterEach(() => {
  setTrialReadinessClientForTests(null);
  vi.unstubAllEnvs();
});

describe("readTrialGate", () => {
  it("lets a ready trial through when the request carries the right token", async () => {
    setTrialReadinessClientForTests(
      createFixtureReadinessClient({ [ID]: { token: TOKEN, states: ["ready"] } }),
    );
    await expect(readTrialGate(req({ [TRIAL_TOKEN_HEADER]: TOKEN }), ID)).resolves.toEqual({
      open: true,
    });
  });

  it("denies a request with no token as unknown, without asking Apollo", async () => {
    const check = vi.fn();
    setTrialReadinessClientForTests({ check } as unknown as TrialReadinessClient);
    await expect(readTrialGate(req(), ID)).resolves.toEqual({ open: false, reason: "unknown" });
    expect(check).not.toHaveBeenCalled();
  });

  it("denies a wrong token exactly as an unknown trial", async () => {
    setTrialReadinessClientForTests(
      createFixtureReadinessClient({ [ID]: { token: TOKEN, states: ["ready"] } }),
    );
    await expect(
      readTrialGate(req({ [TRIAL_TOKEN_HEADER]: "wrong" }), ID),
    ).resolves.toEqual({ open: false, reason: "unknown" });
  });

  it.each([
    ["pending_resources", "not_ready"],
    ["pending_chat", "not_ready"],
    ["unavailable", "unavailable"],
    ["failed", "closed"],
    ["expired", "closed"],
  ] as const)("denies the %s state as %s", async (state, reason) => {
    setTrialReadinessClientForTests(
      createFixtureReadinessClient({ [ID]: { token: TOKEN, states: [state] } }),
    );
    await expect(readTrialGate(req({ [TRIAL_TOKEN_HEADER]: TOKEN }), ID)).resolves.toEqual({
      open: false,
      reason,
    });
  });

  it("denies as unavailable when readiness cannot be checked", async () => {
    setTrialReadinessClientForTests(
      createFixtureReadinessClient({ [ID]: { token: TOKEN, states: ["retry"] } }),
    );
    await expect(readTrialGate(req({ [TRIAL_TOKEN_HEADER]: TOKEN }), ID)).resolves.toEqual({
      open: false,
      reason: "unavailable",
    });
  });
});

describe("getTrialReadinessClient", () => {
  beforeEach(() => setTrialReadinessClientForTests(null));

  it("fails closed when nothing is configured", async () => {
    const client = getTrialReadinessClient();
    await expect(client.check({ registrationId: ID, token: TOKEN })).resolves.toEqual({
      kind: "retry",
    });
  });

  it("uses Apollo when DIGICHAT_TRIAL_READINESS_URL is set", async () => {
    vi.stubEnv("DIGICHAT_TRIAL_READINESS_URL", "https://apollo.example.test");
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue(new Response(JSON.stringify({ state: "ready" }), { status: 200 }));
    const result = await getTrialReadinessClient().check({ registrationId: ID, token: TOKEN });
    expect(result).toEqual({ kind: "state", state: "ready" });
    expect(String(fetchSpy.mock.calls[0]![0])).toBe(
      `https://apollo.example.test/api/trial/${ID}/chat-readiness`,
    );
    fetchSpy.mockRestore();
  });

  it("reads a scripted fixture from DIGICHAT_TRIAL_READINESS_FIXTURE outside production", async () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv(
      "DIGICHAT_TRIAL_READINESS_FIXTURE",
      JSON.stringify({ [ID]: { token: TOKEN, states: ["pending_chat"] } }),
    );
    await expect(
      getTrialReadinessClient().check({ registrationId: ID, token: TOKEN }),
    ).resolves.toEqual({ kind: "state", state: "pending_chat" });
  });

  it("ignores the fixture in production", async () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv(
      "DIGICHAT_TRIAL_READINESS_FIXTURE",
      JSON.stringify({ [ID]: { token: TOKEN, states: ["ready"] } }),
    );
    await expect(
      getTrialReadinessClient().check({ registrationId: ID, token: TOKEN }),
    ).resolves.toEqual({ kind: "retry" });
  });
});
