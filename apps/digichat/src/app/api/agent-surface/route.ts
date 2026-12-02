import { embedHostOf, resolveVerifiedEmbedTenant } from "@/lib/embed-chat-tenant";
import { inviteRequiredButMissing } from "@/lib/embed-invite-only";
import { getDigichatConfig, getPrimaryDeployment } from "@/lib/deploy-config/loader";
import { isTrialId, renderTrialAgentName } from "@/lib/trial-agent";
import { readTrialGate } from "@/lib/trial-gate";
import {
  readAgentSurface,
  type AgentSurfaceTarget,
} from "@/lib/adapters/foundry/agent-surface";

export const dynamic = "force-dynamic";

type ServerRow = { id: string; allowedTools?: readonly string[] };

/** Tool names per MCP server id, from the manifest's own allowlist. */
function manifestMcpTools(servers: readonly ServerRow[] | undefined): Record<string, string[]> {
  const out: Record<string, string[]> = {};
  for (const server of servers ?? []) {
    if (server.allowedTools?.length) out[server.id] = [...server.allowedTools];
  }
  return out;
}

/**
 * The agent a request names, resolved the way the chat resolves it:
 * `?trialId=` renders the deployment's `agentNameTemplate` (`/t/{id}`),
 * otherwise the verified embed tenant (`X-Embed-Token` + `X-Embed-Host`)
 * names its `backend.agentName`. Null when nothing resolves to a Foundry
 * agent; the client never supplies an agent name.
 */
function resolveTarget(req: Request): AgentSurfaceTarget | null {
  const trialId = new URL(req.url).searchParams.get("trialId");
  if (trialId !== null) {
    if (!isTrialId(trialId)) return null;
    const deployment = getPrimaryDeployment(getDigichatConfig());
    const backend = deployment?.backend;
    if (!deployment || backend?.type !== "foundry" || !backend.agentNameTemplate) return null;
    return {
      projectEndpoint: backend.projectEndpoint,
      agentName: renderTrialAgentName(backend.agentNameTemplate, trialId),
      manifestMcpTools: manifestMcpTools(deployment.mcp?.servers),
      discoverMcp: true,
    };
  }
  const tenant = resolveVerifiedEmbedTenant(req);
  if (!tenant || inviteRequiredButMissing(embedHostOf(req), tenant.slug)) return null;
  const backend = tenant.backend;
  if (backend.type !== "foundry" || !backend.agentName) return null;
  return {
    projectEndpoint: backend.projectEndpoint,
    agentName: backend.agentName,
    manifestMcpTools: manifestMcpTools(tenant.mcp?.servers),
  };
}

/**
 * `GET /api/agent-surface` — the tools and MCP servers of the Foundry agent
 * behind this chat, as a display summary (see `agent-surface.ts`). Fails
 * soft: an unresolvable chat is a bare 404 and an unreadable agent a bare
 * 503, so the toolbar falls back to agent, provider and language. Neither
 * body names the agent, the endpoint or the reason.
 */
export async function GET(req: Request): Promise<Response> {
  // A trial's agent surface is gated like its chat: nothing is read until
  // Apollo reports `ready` for the token on this request. Not-ready and
  // unavailable are a retryable 503; unknown, bad token and closed are a 404.
  const trialId = new URL(req.url).searchParams.get("trialId");
  if (trialId !== null && isTrialId(trialId)) {
    const gate = await readTrialGate(req, trialId);
    if (!gate.open) {
      return status(gate.reason === "not_ready" || gate.reason === "unavailable" ? 503 : 404);
    }
  }
  let target: AgentSurfaceTarget | null;
  try {
    target = resolveTarget(req);
  } catch {
    target = null;
  }
  if (!target) return status(404);
  const surface = await readAgentSurface(target);
  if (!surface) return status(503);
  return new Response(JSON.stringify(surface), {
    status: 200,
    headers: { "content-type": "application/json", "cache-control": "no-store" },
  });
}

function status(code: 404 | 503): Response {
  return new Response(null, { status: code, headers: { "cache-control": "no-store" } });
}
