import { describe, expect, it } from "vitest";
import {
  buildGatedMessage,
  isUnlockedMessage,
  MAX_GATED_QUESTION_CHARS,
  PARENT_GATE_TIMEOUT_MS,
  resolveGateFallbackCard,
  UNLOCKED_MESSAGE_TYPE,
} from "@/lib/embed-trial-messages";

const parent = "https://tenanta.stream";
const ev = (origin: string, data: unknown) => ({ origin, data }) as MessageEvent;

describe("isUnlockedMessage", () => {
  it("accepts the unlock type only from the exact parent origin", () => {
    expect(isUnlockedMessage(ev(parent, { type: UNLOCKED_MESSAGE_TYPE }), parent)).toBe(true);
  });
  it("rejects a wrong origin", () => {
    expect(isUnlockedMessage(ev("https://evil.example", { type: UNLOCKED_MESSAGE_TYPE }), parent)).toBe(false);
  });
  it("rejects a wrong type", () => {
    expect(isUnlockedMessage(ev(parent, { type: "datatap:gated" }), parent)).toBe(false);
  });
  it("rejects when the parent origin is unknown", () => {
    expect(isUnlockedMessage(ev(parent, { type: UNLOCKED_MESSAGE_TYPE }), undefined)).toBe(false);
  });
  it("still accepts the pre-fix unlock name from the same parent origin", () => {
    expect(isUnlockedMessage(ev(parent, { type: "tenanta:unlocked" }), parent)).toBe(true);
  });
  it("rejects the pre-fix unlock name from a wrong origin", () => {
    expect(isUnlockedMessage(ev("https://evil.example", { type: "tenanta:unlocked" }), parent)).toBe(
      false,
    );
  });
});

const msg = (role: string, content: string) => ({ role, content });

describe("buildGatedMessage", () => {
  it("carries the session id and the first 3 user questions in order", () => {
    expect(
      buildGatedMessage("sess-1", [
        msg("user", "q1"),
        msg("assistant", "a1"),
        msg("user", "q2"),
        msg("assistant", "a2"),
        msg("user", "q3"),
        msg("user", "q4"),
      ]),
    ).toEqual({ type: "datatap:gated", sessionId: "sess-1", questions: ["q1", "q2", "q3"] });
  });

  it("omits absent fields rather than sending empty ones", () => {
    expect(buildGatedMessage(null, [])).toEqual({ type: "datatap:gated" });
  });

  /**
   * The wire names are a contract with datatap-web's own listener
   * (`GATED_MESSAGE_TYPE = 'datatap:gated'`), not branding. This pins them
   * literally: a rename here is invisible to every other test and shows up live
   * as a "trial form" link that does nothing.
   */
  it("posts the exact type the parent site listens for", () => {
    expect(buildGatedMessage(null, [])).toEqual({ type: "datatap:gated" });
    expect(UNLOCKED_MESSAGE_TYPE).toBe("datatap:unlocked");
  });

  it("truncates an over-long question and session id", () => {
    const long = "x".repeat(MAX_GATED_QUESTION_CHARS + 50);
    const out = buildGatedMessage("y".repeat(300), [msg("user", long)]);
    expect(out.questions?.[0]).toHaveLength(MAX_GATED_QUESTION_CHARS);
    expect(out.sessionId).toHaveLength(200);
  });

  it("skips blank user turns", () => {
    expect(
      buildGatedMessage(null, [msg("user", "  "), msg("user", "q1")]).questions,
    ).toEqual(["q1"]);
  });

  it("does not let a blank turn consume one of the 3 slots", () => {
    expect(
      buildGatedMessage(null, [
        msg("user", "  "),
        msg("user", "q1"),
        msg("user", "q2"),
        msg("user", "q3"),
        msg("user", "q4"),
      ]).questions,
    ).toEqual(["q1", "q2", "q3"]);
  });
});

describe("resolveGateFallbackCard", () => {
  it("shows the placeholder when a parent channel exists and has answered in time", () => {
    expect(
      resolveGateFallbackCard({ noParentChannel: false, parentUnresponsive: false }),
    ).toBe("placeholder");
  });

  it("shows the paywall contact card when there is no parent channel at all", () => {
    expect(
      resolveGateFallbackCard({ noParentChannel: true, parentUnresponsive: false }),
    ).toBe("paywall");
  });

  it("keeps the trial-form control once the parent has gone unresponsive", () => {
    // DataTap DEV, 3 Dec 2026: the 8s downgrade replaced the "the trial form" /
    // "Retry" controls with a mailto-only card, so a host that was merely slow
    // left the visitor with no way back to the form. Only a missing parent
    // channel may remove the control.
    expect(
      resolveGateFallbackCard({ noParentChannel: false, parentUnresponsive: true }),
    ).toBe("placeholder");
  });

  it("still shows the paywall card if somehow both fallback reasons are true", () => {
    expect(
      resolveGateFallbackCard({ noParentChannel: true, parentUnresponsive: true }),
    ).toBe("paywall");
  });

  it("uses an 8s timeout", () => {
    expect(PARENT_GATE_TIMEOUT_MS).toBe(8000);
  });
});
