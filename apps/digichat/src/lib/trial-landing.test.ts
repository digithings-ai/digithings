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
  const LINES = {
    checking: "Checking trial",
    resources: "Setting up trial",
    setup: "Preparing chat",
    maintenance: "Chat is under maintenance",
    failed: "Something went wrong",
    expired: "Trial ended",
    unknown: "Link not found",
    retry: "Status check failed",
  } as const;

  it("gives every non-ready view one short status line and nothing else", () => {
    expect(Object.keys(LANDING_COPY).sort()).toEqual(Object.keys(LINES).sort());
    for (const [view, line] of Object.entries(LINES)) {
      const copy = LANDING_COPY[view as keyof typeof LINES];
      expect(copy.status).toBe(line);
      expect(Object.keys(copy).sort()).toEqual(
        view === "retry" ? ["action", "loading", "status"] : ["loading", "status"],
      );
    }
  });

  it("keeps the lines short, sentence case and free of punctuation", () => {
    for (const { status } of Object.values(LANDING_COPY)) {
      expect(status.length).toBeLessThanOrEqual(28);
      expect(status[0]).toBe(status[0].toUpperCase());
      expect(status.slice(1)).toBe(status.slice(1).toLowerCase());
      expect(status).toMatch(/^[A-Za-z ]+$/);
    }
  });

  it("offers a control only where the visitor can act", () => {
    expect(LANDING_COPY.retry.action).toBe("Check again");
    const withAction = Object.entries(LANDING_COPY)
      .filter(([, copy]) => "action" in copy)
      .map(([view]) => view);
    expect(withAction).toEqual(["retry"]);
  });

  it("pulses only while the page is still working toward ready", () => {
    for (const v of ["checking", "resources", "setup", "maintenance"] as const) {
      expect(LANDING_COPY[v].loading).toBe(true);
    }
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
