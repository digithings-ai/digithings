/**
 * What a Foundry agent can call, read from its live definition (DataTap chat
 * surface §3.1).
 *
 * The composer toolbar used to count only the MCP servers digichat's own
 * config listed, so a Foundry agent's real tools were invisible. The source
 * of truth is the agent: `GET .../agents/{name}` returns
 * `versions.latest.definition.tools`, and this module turns that into the
 * display summary the browser gets. The browser never holds a Foundry token.
 *
 * The summary is an allowlist, built field by field: a tool kind and label,
 * a web-search domain list, an MCP server's label, host and tool names. The
 * definition also carries connection ids, index names, headers, server URLs
 * and the agent's instructions; none of them has a branch here, so none of
 * them can reach the response.
 */
import { readFileSync } from "node:fs";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { defaultFoundryAgentClient } from "./agent-lookup";

/** Foundry tool types → the kind and label the toolbar and `/tools` show. */
export const FOUNDRY_TOOL_KINDS: Readonly<Record<string, { kind: string; label: string }>> = {
  azure_ai_search: { kind: "docs_search", label: "Documentation search" },
  web_search: { kind: "web_search", label: "Web search" },
  web_search_preview: { kind: "web_search", label: "Web search" },
  code_interpreter: { kind: "code", label: "Code" },
  file_search: { kind: "file_search", label: "File search" },
};

const TOOL_TYPE_RE = /^[a-z0-9_]{1,48}$/;
const MODEL_RE = /^[A-Za-z0-9._:-]{1,64}$/;
/** Foundry agent names: letters, digits and hyphens, at most 63. */
const AGENT_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9-]{0,62}$/;
const SERVER_LABEL_RE = /^[A-Za-z0-9_-]{1,64}$/;
const TOOL_NAME_RE = /^[A-Za-z0-9_.-]{1,128}$/;
const DOMAIN_RE = /^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*$/;
/** Bounds on what one definition can put on the wire. */
const MAX_TOOLS = 64;
const MAX_MCP_TOOLS = 256;
const MAX_DOMAINS = 16;

const record = (value: unknown): Record<string, unknown> | null =>
  typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;

const strings = (value: unknown): string[] =>
  Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];

/** The agent's latest definition, from the SDK object or the raw REST body. */
function latestDefinition(agent: unknown): Record<string, unknown> | null {
  const latest = record(record(record(agent)?.versions)?.latest);
  return record(latest?.definition) ?? record(record(agent)?.definition);
}

/** `allowed_tools` is a name list, or a filter object carrying `tool_names`. */
function allowedToolNames(value: unknown): string[] {
  const names = Array.isArray(value) ? strings(value) : strings(record(value)?.tool_names);
  return names.filter((name) => TOOL_NAME_RE.test(name)).slice(0, MAX_MCP_TOOLS);
}

/** An MCP server URL, reduced to its host. Anything that does not parse is dropped. */
function urlHost(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  try {
    const url = new URL(value);
    if (url.protocol !== "https:" && url.protocol !== "http:") return undefined;
    return url.hostname || undefined;
  } catch {
    return undefined;
  }
}

export type SummarizeInput = {
  /** The agent name the chat resolved, used when the body carries none. */
  agentName?: string;
  /**
   * Tool names per MCP server label from the deployment manifest
   * (`mcp.servers[].allowedTools`), used when the agent's own MCP entry has
   * no `allowed_tools`.
   */
  manifestMcpTools?: Readonly<Record<string, readonly string[]>>;
};

/**
 * The display summary of one agent, or null when the body carries no
 * definition. Pure: the route, the cache and the tests share it.
 */
export function summarizeFoundryAgent(agent: unknown, input: SummarizeInput = {}): AgentSurface | null {
  const definition = latestDefinition(agent);
  if (!definition) return null;
  const model =
    typeof definition.model === "string" && MODEL_RE.test(definition.model)
      ? definition.model
      : undefined;
  const tools: Array<{ kind: string; label: string; detail?: string }> = [];
  const mcp: Array<{ label: string; host?: string; tools: string[] }> = [];
  const rawTools = Array.isArray(definition.tools) ? definition.tools.slice(0, MAX_TOOLS) : [];
  for (const entry of rawTools) {
    const tool = record(entry);
    const type = typeof tool?.type === "string" ? tool.type : "";
    if (!tool || !TOOL_TYPE_RE.test(type)) continue;
    if (type === "mcp") {
      const label =
        typeof tool.server_label === "string" && SERVER_LABEL_RE.test(tool.server_label)
          ? tool.server_label
          : "mcp";
      const own = allowedToolNames(tool.allowed_tools);
      const manifest = (input.manifestMcpTools?.[label] ?? [])
        .filter((name) => TOOL_NAME_RE.test(name))
        .slice(0, MAX_MCP_TOOLS);
      const host = urlHost(tool.server_url);
      mcp.push({ label, ...(host ? { host } : {}), tools: own.length ? own : [...manifest] });
      continue;
    }
    const known = FOUNDRY_TOOL_KINDS[type] ?? { kind: type, label: type };
    let detail: string | undefined;
    if (known.kind === "web_search") {
      const domains = strings(record(tool.filters)?.allowed_domains)
        .map((domain) => domain.trim().toLowerCase())
        .filter((domain) => DOMAIN_RE.test(domain))
        .slice(0, MAX_DOMAINS);
      if (domains.length) detail = domains.join(", ");
    }
    tools.push({ kind: known.kind, label: known.label, ...(detail ? { detail } : {}) });
  }
  const ownName = record(agent)?.name;
  const name = [ownName, input.agentName].find(
    (value): value is string => typeof value === "string" && AGENT_NAME_RE.test(value),
  );
  return {
    ...(name ? { agent: name } : {}),
    ...(model ? { model } : {}),
    tools,
    mcp,
  };
}

/** Reads one agent object from a project. Throws on any failure. */
export type FoundryAgentGetter = (projectEndpoint: string, agentName: string) => Promise<unknown>;

export type AgentSurfaceTarget = Omit<SummarizeInput, "agentName"> & {
  projectEndpoint: string;
  agentName: string;
};

/** Five minutes: an agent's tools change on a provisioning run, not per turn. */
export const AGENT_SURFACE_TTL_MS = 5 * 60_000;
/** Distinct agents held at once. A shared trial container serves many. */
const MAX_CACHED_AGENTS = 512;

/**
 * Cached, fail-soft reader. A success is kept per agent for `ttlMs`; any
 * failure (not found, no credential, an outage, a body without a
 * definition) answers null and is not cached, so the toolbar shows the
 * agent, provider and language only and the next mount tries again.
 */
export function createAgentSurfaceReader({
  getAgent,
  now = Date.now,
  ttlMs = AGENT_SURFACE_TTL_MS,
}: {
  getAgent: FoundryAgentGetter;
  now?: () => number;
  ttlMs?: number;
}): (target: AgentSurfaceTarget) => Promise<AgentSurface | null> {
  const cache = new Map<string, { at: number; value: AgentSurface }>();
  return async function readAgentSurface(target) {
    const key = `${target.projectEndpoint}\n${target.agentName}`;
    const hit = cache.get(key);
    if (hit && now() - hit.at < ttlMs) return hit.value;
    let value: AgentSurface | null;
    try {
      value = summarizeFoundryAgent(await getAgent(target.projectEndpoint, target.agentName), target);
    } catch {
      return null;
    }
    if (!value) return null;
    cache.delete(key);
    cache.set(key, { at: now(), value });
    if (cache.size > MAX_CACHED_AGENTS) {
      const oldest = cache.keys().next().value;
      if (oldest !== undefined) cache.delete(oldest);
    }
    return value;
  };
}

/**
 * Dev-only fixture switch: `DIGICHAT_DEV_AGENT_FIXTURES` names a JSON file
 * mapping agent names to agent bodies (the REST shape of `GET agents/{name}`).
 * A listed agent is served from the file instead of Foundry, which is how a
 * local stack shows an agent that does not exist yet (the Everything trial
 * before its MCP connection ships). Never read in a production build.
 */
export function devAgentFixture(agentName: string): unknown {
  if (process.env.NODE_ENV === "production") return undefined;
  const path = process.env.DIGICHAT_DEV_AGENT_FIXTURES?.trim();
  if (!path) return undefined;
  try {
    const fixtures = record(JSON.parse(readFileSync(path, "utf8")));
    return fixtures?.[agentName];
  } catch {
    return undefined;
  }
}

/** The process-wide reader: the dev fixture first, else the live agent. */
export const readAgentSurface = createAgentSurfaceReader({
  getAgent: async (projectEndpoint, agentName) =>
    devAgentFixture(agentName) ??
    (await defaultFoundryAgentClient(projectEndpoint).agents.get(agentName)),
});
