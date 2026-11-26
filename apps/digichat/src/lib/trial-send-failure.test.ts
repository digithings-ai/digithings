import { describe, expect, it } from "vitest";
import { ASSISTANT_UNAVAILABLE_TEXT } from "./assistant-unavailable";
import {
  classifyTrialSendError,
  classifyTrialSendRefusal,
  withTrialSendFailure,
  type TrialSendFailure,
} from "./trial-send-failure";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

describe("classifyTrialSendRefusal (chat POST refused by the readiness gate)", () => {
  it("shows maintenance for a trial_unavailable refusal", async () => {
    expect(await classifyTrialSendRefusal(json(503, { error: "trial_unavailable" }))).toBe(
      "unavailable",
    );
  });

  it.each([
    [json(503, { error: "trial_not_ready" })],
    [json(410, { error: "trial_closed" })],
    [new Response("trial not found", { status: 404 })],
  ])("asks the server for the real state on %#", async (res) => {
    expect(await classifyTrialSendRefusal(res)).toBe("recheck");
  });

  it("leaves success and unrelated errors to the normal error path", async () => {
    expect(await classifyTrialSendRefusal(new Response("ok", { status: 200 }))).toBeNull();
    expect(await classifyTrialSendRefusal(json(503, { error: "something_else" }))).toBeNull();
    expect(await classifyTrialSendRefusal(new Response("boom", { status: 500 }))).toBeNull();
    expect(await classifyTrialSendRefusal(new Response("nope", { status: 503 }))).toBeNull();
  });

  it("does not consume the response body", async () => {
    const res = json(503, { error: "trial_unavailable" });
    await classifyTrialSendRefusal(res);
    expect(await res.json()).toEqual({ error: "trial_unavailable" });
  });
});

describe("classifyTrialSendError (stream error mid-turn)", () => {
  it("treats the generic unavailable stream error as maintenance", () => {
    expect(classifyTrialSendError(new Error(ASSISTANT_UNAVAILABLE_TEXT))).toBe("unavailable");
    expect(classifyTrialSendError(`Error: ${ASSISTANT_UNAVAILABLE_TEXT}`)).toBe("unavailable");
  });

  it("ignores other errors", () => {
    expect(classifyTrialSendError(new Error("network down"))).toBeNull();
    expect(classifyTrialSendError(undefined)).toBeNull();
  });
});

describe("withTrialSendFailure (chat fetch wrapper)", () => {
  it("reports a refused send and still returns the response untouched", async () => {
    const seen: TrialSendFailure[] = [];
    const res = json(503, { error: "trial_unavailable" });
    const wrapped = withTrialSendFailure(
      (async () => res) as unknown as typeof fetch,
      (failure) => seen.push(failure),
    );
    const out = await wrapped("/api/chat", { method: "POST" });
    expect(out).toBe(res);
    expect(seen).toEqual(["unavailable"]);
    expect(await out.json()).toEqual({ error: "trial_unavailable" });
  });

  it("stays silent on success and ordinary failures", async () => {
    const seen: TrialSendFailure[] = [];
    for (const res of [new Response("ok"), new Response("boom", { status: 500 })]) {
      const wrapped = withTrialSendFailure(
        (async () => res) as unknown as typeof fetch,
        (failure) => seen.push(failure),
      );
      await wrapped("/api/chat");
    }
    expect(seen).toEqual([]);
  });
});
