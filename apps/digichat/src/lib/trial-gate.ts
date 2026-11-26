import {
  createApolloReadinessClient,
  createFixtureReadinessClient,
  type FixtureOutcome,
  type TrialReadinessClient,
} from "./trial-readiness";

/**
 * Header carrying the trial access token on DigiChat's own routes (chat POST,
 * agent-surface). `Authorization` stays reserved for machine keys
 * (`requireDigiChatAuth`), so the trial token never competes with it.
 */
export const TRIAL_TOKEN_HEADER = "x-trial-access-token";

/** Why a trial request was denied. `unknown` is indistinguishable from a bad id or token. */
export type TrialGateDenial = "unknown" | "not_ready" | "unavailable" | "closed";

export type TrialGateResult = { open: true } | { open: false; reason: TrialGateDenial };

type FixtureTable = Record<string, { token: string; states: readonly FixtureOutcome[] }>;

let override: TrialReadinessClient | null = null;
let fixtureCache: { raw: string; client: TrialReadinessClient } | null = null;

/** Test seam: inject a readiness client, or pass null to restore env-driven selection. */
export function setTrialReadinessClientForTests(client: TrialReadinessClient | null): void {
  override = client;
  fixtureCache = null;
}

const FAIL_CLOSED: TrialReadinessClient = {
  async check() {
    return { kind: "retry" };
  },
};

/**
 * Readiness client for this process. Order: test override; a scripted fixture
 * (`DIGICHAT_TRIAL_READINESS_FIXTURE`, ignored in production, for local
 * preview); Apollo (`DIGICHAT_TRIAL_READINESS_URL`); otherwise fail closed, so
 * an unconfigured deployment never opens trial chat.
 */
export function getTrialReadinessClient(): TrialReadinessClient {
  if (override) return override;
  const fixture = process.env.DIGICHAT_TRIAL_READINESS_FIXTURE;
  if (fixture && process.env.NODE_ENV !== "production") {
    if (fixtureCache?.raw !== fixture) {
      try {
        fixtureCache = {
          raw: fixture,
          client: createFixtureReadinessClient(JSON.parse(fixture) as FixtureTable),
        };
      } catch {
        return FAIL_CLOSED;
      }
    }
    return fixtureCache.client;
  }
  const base = process.env.DIGICHAT_TRIAL_READINESS_URL?.trim();
  if (base) return createApolloReadinessClient({ baseUrl: base });
  return FAIL_CLOSED;
}

/**
 * The server-side gate shared by the chat entry path and the agent-surface
 * metadata path: a trial opens only when Apollo reports `ready` for the token
 * on the request. A missing token is denied without asking Apollo.
 */
export async function readTrialGate(req: Request, trialId: string): Promise<TrialGateResult> {
  const token = req.headers.get(TRIAL_TOKEN_HEADER)?.trim();
  if (!token) return { open: false, reason: "unknown" };
  const result = await getTrialReadinessClient().check({
    registrationId: trialId,
    token,
    signal: req.signal,
  });
  if (result.kind === "unknown") return { open: false, reason: "unknown" };
  if (result.kind === "retry") return { open: false, reason: "unavailable" };
  switch (result.state) {
    case "ready":
      return { open: true };
    case "pending_resources":
    case "pending_chat":
      return { open: false, reason: "not_ready" };
    case "unavailable":
      return { open: false, reason: "unavailable" };
    case "failed":
    case "expired":
      return { open: false, reason: "closed" };
  }
}
