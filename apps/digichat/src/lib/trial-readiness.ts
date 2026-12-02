/**
 * Trial chat readiness: what Apollo says about a trial's chat, and the
 * injectable client DigiChat's server uses to ask.
 *
 * Contract (`GET /api/trial/{registrationId}/chat-readiness`, bearer token):
 * `200 {state}`; `404` for an unknown registration, an unverified one and a
 * missing or invalid token alike; `429` when the polling limiter trips.
 * Polling never provisions, creates an agent or sends email. The token is
 * only ever sent as a header, never in a URL, and nothing here logs it.
 */

export const TRIAL_READINESS_STATES = [
  "pending_resources",
  "pending_chat",
  "ready",
  "unavailable",
  "failed",
  "expired",
] as const;

export type TrialReadinessState = (typeof TRIAL_READINESS_STATES)[number];

/**
 * - `state`: Apollo answered with a state this build knows.
 * - `unknown`: 404. Unknown registration, unverified, bad or missing token.
 * - `retry`: nothing trustworthy (network, 5xx, 429, unreadable or unknown
 *   body). Progress is never inferred from it.
 */
export type TrialReadinessResult =
  | { kind: "state"; state: TrialReadinessState }
  | { kind: "unknown" }
  | { kind: "retry" };

export type TrialReadinessQuery = {
  registrationId: string;
  token: string;
  signal?: AbortSignal;
};

export interface TrialReadinessClient {
  check(query: TrialReadinessQuery): Promise<TrialReadinessResult>;
}

export function isTrialReadinessState(value: unknown): value is TrialReadinessState {
  return (
    typeof value === "string" &&
    (TRIAL_READINESS_STATES as readonly string[]).includes(value)
  );
}

const RETRY: TrialReadinessResult = { kind: "retry" };
const UNKNOWN: TrialReadinessResult = { kind: "unknown" };

export function createApolloReadinessClient(opts: {
  baseUrl: string;
  fetchImpl?: typeof fetch;
}): TrialReadinessClient {
  const base = opts.baseUrl.replace(/\/+$/, "");
  const doFetch = opts.fetchImpl ?? fetch;
  return {
    async check({ registrationId, token, signal }) {
      let res: Response;
      try {
        res = await doFetch(`${base}/api/trial/${registrationId}/chat-readiness`, {
          method: "GET",
          headers: { authorization: `Bearer ${token}`, accept: "application/json" },
          cache: "no-store",
          signal,
        });
      } catch {
        return RETRY;
      }
      if (res.status === 404) return UNKNOWN;
      if (res.status !== 200) return RETRY;
      try {
        const body = (await res.json()) as { state?: unknown };
        return isTrialReadinessState(body?.state)
          ? { kind: "state", state: body.state }
          : RETRY;
      } catch {
        return RETRY;
      }
    },
  };
}

export type FixtureOutcome = TrialReadinessState | "retry";

/**
 * A scripted stand-in for Apollo, for tests and local preview. Each check of
 * a registration returns the next outcome in `states`; the last one repeats.
 * A wrong or missing token answers exactly as an unknown registration does.
 */
export function createFixtureReadinessClient(
  table: Record<string, { token: string; states: readonly FixtureOutcome[] }>,
): TrialReadinessClient {
  const cursor = new Map<string, number>();
  return {
    async check({ registrationId, token }) {
      const entry = Object.hasOwn(table, registrationId) ? table[registrationId] : undefined;
      if (!entry || !token || token !== entry.token || entry.states.length === 0) return UNKNOWN;
      const at = cursor.get(registrationId) ?? 0;
      cursor.set(registrationId, at + 1);
      const outcome = entry.states[Math.min(at, entry.states.length - 1)]!;
      return outcome === "retry" ? RETRY : { kind: "state", state: outcome };
    },
  };
}
