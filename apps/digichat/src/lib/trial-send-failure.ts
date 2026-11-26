import { ASSISTANT_UNAVAILABLE_TEXT } from "./assistant-unavailable";

/**
 * What a failed trial chat send means for the landing page:
 * - `unavailable`: the assistant or a tool is down; show maintenance in place.
 * - `recheck`: the trial is no longer open (not ready, closed, unknown); ask
 *   the readiness route for the real state.
 * - null: an ordinary failure, left to the normal error UI.
 */
export type TrialSendFailure = "unavailable" | "recheck";

/** Classify a chat POST refused by the server-side readiness gate. */
export async function classifyTrialSendRefusal(res: Response): Promise<TrialSendFailure | null> {
  if (res.ok) return null;
  if (res.status === 404 || res.status === 410) return "recheck";
  if (res.status !== 503) return null;
  let error: unknown;
  try {
    error = ((await res.clone().json()) as { error?: unknown } | null)?.error;
  } catch {
    return null;
  }
  if (error === "trial_unavailable") return "unavailable";
  if (error === "trial_not_ready") return "recheck";
  return null;
}

/** Classify a stream error surfaced mid-turn. */
export function classifyTrialSendError(error: unknown): TrialSendFailure | null {
  const text = error instanceof Error ? error.message : typeof error === "string" ? error : "";
  return text.includes(ASSISTANT_UNAVAILABLE_TEXT) ? "unavailable" : null;
}

/**
 * Wrap the chat transport's fetch: a send the readiness gate refuses is
 * reported to `notify`, and the response passes through untouched so the
 * normal error path still runs.
 */
export function withTrialSendFailure(
  base: typeof fetch,
  notify: (failure: TrialSendFailure) => void,
): typeof fetch {
  return (async (input: RequestInfo | URL, init?: RequestInit) => {
    const res = await base(input, init);
    const failure = await classifyTrialSendRefusal(res);
    if (failure) notify(failure);
    return res;
  }) as typeof fetch;
}
