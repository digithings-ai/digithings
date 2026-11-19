/**
 * Foundry agent preflight for per-trial routing (DigiChat 2.7.1).
 *
 * A trial URL names its Foundry agent (`agentNameTemplate` + `{trialId}`), so
 * an id nobody provisioned must be refused *before* the chat stream opens.
 * The streaming adapter cannot answer 404 once it has started writing, which
 * is why this is a separate check: `GET` the agent on the project and let the
 * chat route return the plain-text 404 when it is absent.
 *
 * Error shape mapped here: Azure core throws a `RestError` carrying
 * `statusCode: 404` (`status` on some SDK wrappers; the protocol code is
 * `AgentNotFound` / `agent_not_found`). Every other failure is rethrown so the
 * caller can fail closed without mistaking an outage for a missing trial.
 */
import { DefaultAzureCredential } from "@azure/identity";
import { AIProjectClient } from "@azure/ai-projects";

export function isFoundryAgentNotFound(err: unknown): boolean {
  if (typeof err !== "object" || err === null) return false;
  const candidate = err as { status?: unknown; statusCode?: unknown; code?: unknown };
  const status =
    typeof candidate.status === "number"
      ? candidate.status
      : typeof candidate.statusCode === "number"
        ? candidate.statusCode
        : undefined;
  if (status === 404) return true;
  return typeof candidate.code === "string" && /agent[_\- ]?not[_\- ]?found/i.test(candidate.code);
}

/** The narrow slice of `AIProjectClient` this preflight needs. */
export type FoundryAgentClient = {
  agents: { get(agentName: string): Promise<unknown> };
};

export type FoundryAgentClientFactory = (projectEndpoint: string) => FoundryAgentClient;

/**
 * One client (and its credential chain) per project endpoint. The container
 * talks to a single project, so this is a single entry.
 */
const clients = new Map<string, FoundryAgentClient>();

/** The process-wide client for a project, shared with the agent-surface reader. */
export const defaultFoundryAgentClient: FoundryAgentClientFactory = (projectEndpoint) => {
  const existing = clients.get(projectEndpoint);
  if (existing) return existing;
  const client = new AIProjectClient(
    projectEndpoint,
    new DefaultAzureCredential(),
  ) as unknown as FoundryAgentClient;
  clients.set(projectEndpoint, client);
  return client;
};

export type FoundryAgentLookup = (
  projectEndpoint: string,
  agentName: string,
) => Promise<boolean>;

/** Build a lookup against an injectable client (tests supply a fake). */
export function createFoundryAgentLookup(
  factory: FoundryAgentClientFactory = defaultFoundryAgentClient,
): FoundryAgentLookup {
  return async function hasFoundryAgent(projectEndpoint, agentName) {
    try {
      await factory(projectEndpoint).agents.get(agentName);
      return true;
    } catch (err) {
      if (isFoundryAgentNotFound(err)) return false;
      throw err;
    }
  };
}

/** The process-wide lookup the chat route uses. */
export const hasFoundryAgent: FoundryAgentLookup = createFoundryAgentLookup();
