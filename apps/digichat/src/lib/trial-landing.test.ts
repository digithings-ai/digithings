import { describe, expect, it } from "vitest";
import {
  LANDING_COPY,
  MAX_CONSECUTIVE_FAILURES,
  POLL_BUDGET_MS,
  pollDelayMs,
  readFragmentToken,
  viewForState,
} from "./trial-landing";
import { TRIAL_READINESS_STATES } from "./trial-readiness";

describe("readFragmentToken", () => {
  it("reads the k parameter of the fragment", () => {
    expect(readFragmentToken("#k=abc123")).toBe("abc123");
    expect(readFragmentToken("#x=1&k=abc123")).toBe("abc123");
  });

  it("decodes a percent-encoded token", () => {
    expect(readFragmentToken("#k=a%2Bb")).toBe("a+b");
  });

  it("returns null when there is no usable token", () => {
    expect(readFragmentToken("")).toBeNull();
    expect(readFragmentToken("#")).toBeNull();
    expect(readFragmentToken("#k=")).toBeNull();
    expect(readFragmentToken("#key=abc")).toBeNull();
    expect(readFragmentToken("#k=%E0%A4%A")).toBeNull();
  });
});

describe("viewForState", () => {
  it("maps every known readiness state to its landing view", () => {
    expect(viewForState("pending_resources")).toBe("resources");
    expect(viewForState("pending_chat")).toBe("setup");
    expect(viewForState("ready")).toBe("ready");
    expect(viewForState("unavailable")).toBe("maintenance");
    expect(viewForState("failed")).toBe("failed");
    expect(viewForState("expired")).toBe("expired");
    expect(TRIAL_READINESS_STATES).toHaveLength(6);
  });
});

describe("LANDING_COPY", () => {
  it("carries the approved copy for each view", () => {
    expect(LANDING_COPY.resources.status).toBe("Provisioning resources");
    expect(LANDING_COPY.setup.status).toBe("Preparing chat");
    expect(LANDING_COPY.failed.status).toBe("Your trial could not be set up");
    expect(LANDING_COPY.expired.status).toBe("Your trial has ended");
    expect(LANDING_COPY.unknown.status).toBe("Trial link unavailable");
    expect(LANDING_COPY.retry.status).toBe("We couldn’t check your trial status");
    expect(LANDING_COPY.retry.action).toBe("Check again");
    expect(LANDING_COPY.maintenance.description).toContain(
      "temporarily unavailable for maintenance",
    );
    expect(LANDING_COPY.maintenance.description).toContain("reconnect automatically");
  });

  it("pulses only while the page is still working toward ready", () => {
    expect(LANDING_COPY.resources.loading).toBe(true);
    expect(LANDING_COPY.setup.loading).toBe(true);
    expect(LANDING_COPY.maintenance.loading).toBe(true);
    for (const v of ["failed", "expired", "unknown", "retry"] as const) {
      expect(LANDING_COPY[v].loading).toBe(false);
    }
  });
});

describe("pollDelayMs", () => {
  it("backs off and caps", () => {
    const d = [0, 1, 2, 3, 10, 100].map(pollDelayMs);
    expect(d[0]).toBeLessThan(d[1]);
    expect(d[1]).toBeLessThan(d[2]);
    expect(d[4]).toBe(d[5]);
    expect(d[5]).toBeLessThanOrEqual(15_000);
    expect(d[0]).toBeGreaterThanOrEqual(1_000);
  });

  it("has bounded failure and time budgets", () => {
    expect(MAX_CONSECUTIVE_FAILURES).toBeGreaterThan(1);
    expect(POLL_BUDGET_MS).toBeGreaterThan(60_000);
  });
});
