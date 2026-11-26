/**
 * Pure model for the `/t/{id}` trial landing: where the access token comes
 * from, how a readiness answer maps to a view, the approved copy, and the
 * polling schedule. No React, no I/O.
 */
import type { TrialReadinessState } from "./trial-readiness";

export type LandingView =
  | "checking"
  | "resources"
  | "setup"
  | "ready"
  | "maintenance"
  | "failed"
  | "expired"
  | "unknown"
  | "retry";

/**
 * The token lives in the URL fragment (`#k=<token>`), which browsers never
 * send to a server. Null when the fragment carries no usable token.
 */
export function readFragmentToken(hash: string): string | null {
  const raw = hash.startsWith("#") ? hash.slice(1) : hash;
  if (!raw) return null;
  for (const part of raw.split("&")) {
    const eq = part.indexOf("=");
    if (eq < 0 || part.slice(0, eq) !== "k") continue;
    try {
      const value = decodeURIComponent(part.slice(eq + 1));
      return value ? value : null;
    } catch {
      return null;
    }
  }
  return null;
}

export function viewForState(state: TrialReadinessState): LandingView {
  switch (state) {
    case "pending_resources":
      return "resources";
    case "pending_chat":
      return "setup";
    case "ready":
      return "ready";
    case "unavailable":
      return "maintenance";
    case "failed":
      return "failed";
    case "expired":
      return "expired";
  }
}

/**
 * Each non-ready view is the deployment mark plus one short status line.
 * Only a view the visitor can act on carries a control (`action`).
 */
export type LandingCopy = {
  status: string;
  /** Pulsing dot: the page is still working toward `ready`. */
  loading: boolean;
  action?: string;
};

type CopiedView = Exclude<LandingView, "ready">;

export const LANDING_COPY: Record<CopiedView, LandingCopy> = {
  checking: { status: "Checking trial", loading: true },
  resources: { status: "Setting up trial", loading: true },
  setup: { status: "Preparing chat", loading: true },
  maintenance: { status: "Chat is under maintenance", loading: true },
  failed: { status: "Something went wrong", loading: false },
  expired: { status: "Trial ended", loading: false },
  unknown: { status: "Link not found", loading: false },
  retry: { status: "Status check failed", loading: false, action: "Check again" },
};

/** Consecutive failed status checks before the page stops and offers a retry. */
export const MAX_CONSECUTIVE_FAILURES = 3;

/** Total time a page keeps polling before it stops and offers a retry. */
export const POLL_BUDGET_MS = 15 * 60_000;

/** Delay before poll number `attempt` (0-based): 2s, growing 1.5x, capped at 15s. */
export function pollDelayMs(attempt: number): number {
  const n = Math.max(0, attempt);
  return Math.min(15_000, Math.round(2_000 * 1.5 ** n));
}
