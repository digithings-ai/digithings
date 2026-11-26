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

export type LandingCopy = {
  status: string;
  description: string;
  /** Pulsing dot: the page is still working toward `ready`. */
  loading: boolean;
  action?: string;
};

type CopiedView = Exclude<LandingView, "checking" | "ready">;

export const LANDING_COPY: Record<CopiedView, LandingCopy> = {
  resources: {
    status: "Provisioning resources",
    description:
      "Chat opens here when your trial and its tools are ready. You can return using the same link.",
    loading: true,
  },
  setup: {
    status: "Preparing chat",
    description:
      "We’re checking that chat and its tools are ready. You can return using the same link.",
    loading: true,
  },
  maintenance: {
    status: "Temporarily unavailable",
    description:
      "Your assistant is temporarily unavailable for maintenance; this page will reconnect automatically.",
    loading: true,
  },
  failed: {
    status: "Your trial could not be set up",
    description: "Contact DataTap support for help with your trial.",
    loading: false,
  },
  expired: {
    status: "Your trial has ended",
    description: "Contact DataTap if you’d like to continue using chat.",
    loading: false,
  },
  unknown: {
    status: "Trial link unavailable",
    description: "Check the link in your trial email and try opening it again.",
    loading: false,
  },
  retry: {
    status: "We couldn’t check your trial status",
    description: "You can try again or reopen the same link later.",
    loading: false,
    action: "Check again",
  },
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
