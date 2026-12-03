import { describe, expect, it } from "vitest";
import {
  buildGatedMessage,
  DEFAULT_GATE_NAMESPACE,
  gatedMessageType,
  isUnlockedMessage,
  MAX_GATED_QUESTION_CHARS,
  PARENT_GATE_TIMEOUT_MS,
  resolveGateFallbackCard,
  unlockedMessageType,
} from "@/lib/embed-trial-messages";

const parent = "https://example.test";
const ev = (origin: string, data: unknown) => ({ origin, data }) as MessageEvent;
const UNLOCKED = unlockedMessageType();

describe("gate message names", () => {
  /**
   * This is public OSS: the namespace is deployment config, and the repository
   * must not name a client. The default is the product's own name.
   */
  it("defaults to the product namespace, not a client's", () => {
    expect(DEFAULT_GATE_NAMESPACE).toBe("digichat");
    expect(gatedMessageType()).toBe("digichat:gated");
    expect(unlockedMessageType()).toBe("digichat:unlocked");
  });

  it("derives both names from the configured namespace", () => {
    expect(gatedMessageType("site")).toBe("site:gated");
    expect(unlockedMessageType("site")).toBe("site:unlocked");
  });
});

describe("isUnlockedMessage", () => {
  it("accepts the unlock type only from the exact parent origin", () => {
    expect(isUnlockedMessage(ev(parent, { type: UNLOCKED }), parent)).toBe(true);
  });
  it("rejects a wrong origin", () => {
    expect(isUnlockedMessage(ev("https://evil.example", { type: UNLOCKED }), parent)).toBe(false);
  });
  it("rejects a wrong type", () => {
    expect(isUnlockedMessage(ev(parent, { type: gatedMessageType() }), parent)).toBe(false);
  });
  it("rejects when the parent origin is unknown", () => {
    expect(isUnlockedMessage(ev(parent, { type: UNLOCKED }), undefined)).toBe(false);
  });
  it("accepts a configured namespace only", () => {
    expect(
      isUnlockedMessage(ev(parent, { type: "site:unlocked" }), parent, "site"),
    ).toBe(true);
    expect(
      isUnlockedMessage(ev(parent, { type: UNLOCKED }), parent, "site"),
    ).toBe(false);
  });
  it("does not accept the old client-branded name", () => {
    expect(isUnlockedMessage(ev(parent, { type: "tenanta:unlocked" }), parent)).toBe(false);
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
    ).toEqual({ type: "digichat:gated", sessionId: "sess-1", questions: ["q1", "q2", "q3"] });
  });

  it("omits absent fields rather than sending empty ones", () => {
    expect(buildGatedMessage(null, [])).toEqual({ type: "digichat:gated" });
  });

  /**
   * The wire names are a contract with the embedding site, and the site's
   * namespace is deployment config: this public repository must never carry a
   * client's brand. The default is the product's own name, and a deployment
   * sets its own via `gate.trialGateNamespace`. A wrong namespace is invisible
   * to every other test and shows up live as a "trial form" link that does
   * nothing, so the derived pair is pinned here.
   */
  it("posts the configured namespace and defaults to the product's own", () => {
    expect(buildGatedMessage(null, [])).toEqual({ type: "digichat:gated" });
    expect(buildGatedMessage(null, [], "site")).toEqual({ type: "site:gated" });
    expect(unlockedMessageType("site")).toBe("site:unlocked");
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
