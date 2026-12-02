import { isTrialId } from "@/lib/trial-agent";
import { getTrialReadinessClient } from "@/lib/trial-gate";

export const dynamic = "force-dynamic";

const NO_STORE = { "cache-control": "no-store" } as const;

/** One body for every "unknown" cause so none can be told apart. */
function unknown(): Response {
  return new Response(null, { status: 404, headers: NO_STORE });
}

function bearerToken(req: Request): string | null {
  const match = /^Bearer\s+(\S+)$/i.exec(req.headers.get("authorization")?.trim() ?? "");
  return match?.[1] ?? null;
}

/**
 * `GET /api/trial/{id}/chat-readiness` — the trial landing page's status poll.
 *
 * Public by design (no `requireDigiChatAuth`): the caller is a prospect with
 * no machine key, and the route self-authenticates by forwarding the trial's
 * bearer token to Apollo, which is the only judge of it. The token comes from
 * the page's URL fragment, so it reaches this route only as a header, and is
 * never echoed or logged. Unknown id, bad id and bad or missing token are all
 * the same bare 404; an unreadable status is a retryable 503. Polling never
 * provisions, creates an agent or sends email — it only reads.
 */
export async function GET(
  req: Request,
  ctx: { params: Promise<{ trialId?: string | string[] }> },
): Promise<Response> {
  const raw = (await ctx.params).trialId;
  const trialId = typeof raw === "string" ? raw : "";
  const token = bearerToken(req);
  if (!isTrialId(trialId) || !token) return unknown();

  const result = await getTrialReadinessClient().check({
    registrationId: trialId,
    token,
    signal: req.signal,
  });
  if (result.kind === "unknown") return unknown();
  if (result.kind === "retry") return new Response(null, { status: 503, headers: NO_STORE });
  return new Response(JSON.stringify({ state: result.state }), {
    status: 200,
    headers: { ...NO_STORE, "content-type": "application/json" },
  });
}
