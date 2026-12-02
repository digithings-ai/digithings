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
 * The summary is an allowlist, built field by field. Every name is the
 * backend string unchanged: the agent's own name, its model, a tool's
 * `type`, an MCP server's `server_label` and its tool names, and a
 * web-search domain as the definition spells it. Nothing here capitalises,
 * maps, trims or rewrites a name. A space, a capital or a non-ascii
 * character stays. Connection ids, index names, headers and instructions
 * have no branch here, so none of them reach the response. An MCP server
 * URL is reduced to its host.
 */
import { readFileSync } from "node:fs";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { isAllowedMcpServerUrl } from "@/lib/deploy-config/mcp-servers";
import { listMcpMetadata } from "./mcp-metadata";
import { defaultFoundryAgentClient } from "./agent-lookup";

const DOMAIN_RE = /^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)*$/;
/** Bounds on what one definition can put on the wire. */
const MAX_TOOLS = 64;
const MAX_MCP_TOOLS = 256;
const MAX_DOMAINS = 16;
/** A name longer than this is not a label. It is dropped whole, never cut. */
const MAX_NAME = 256;

/**
 * A backend name, or undefined when there is nothing to print. The returned
 * string is the input, character for character. Control characters are not
 * a name. Length is a cap, not a rewrite.
 */
function displayName(value: unknown, max = MAX_NAME): string | undefined {
  if (typeof value !== "string") return undefined;
  if (value.length === 0 || value.length > max || value.trim() === "") return undefined;
  for (let i = 0; i < value.length; i++) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return undefined;
  }
  return value;
}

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
  return names
    .map((name) => displayName(name))
    .filter((name): name is string => name !== undefined)
    .slice(0, MAX_MCP_TOOLS);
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
  const model = displayName(definition.model);
  const tools: AgentSurface["tools"][number][] = [];
  const mcp: Array<{ label: string; host?: string; tools: string[] }> = [];
  const rawTools = Array.isArray(definition.tools) ? definition.tools.slice(0, MAX_TOOLS) : [];
  for (const entry of rawTools) {
    const tool = record(entry);
    const type = displayName(tool?.type);
    if (!tool || !type) continue;
    if (type === "mcp") {
      // No name from the backend means no row: a stand-in label would be a name we invented.
      const label = displayName(tool.server_label);
      if (!label) continue;
      const own = allowedToolNames(tool.allowed_tools);
      const manifest = (input.manifestMcpTools?.[label] ?? [])
        .map((name) => displayName(name))
        .filter((name): name is string => name !== undefined)
        .slice(0, MAX_MCP_TOOLS);
      const host = urlHost(tool.server_url);
      mcp.push({ label, ...(host ? { host } : {}), tools: own.length ? own : [...manifest] });
      continue;
    }
    let detail: string | undefined;
    const domains = strings(record(tool.filters)?.allowed_domains)
      .map((domain) => domain.trim())
      .filter((domain) => DOMAIN_RE.test(domain))
      .slice(0, MAX_DOMAINS);
    if (domains.length) detail = domains.join(", ");
    const fn = type === "function" ? record(tool.function) ?? tool : undefined;
    const functionName = displayName(fn?.name);
    const description = displayName(fn?.description ?? tool.description, 1200);
    tools.push({
      kind: type,
      label: type,
      ...(detail ? { detail } : {}),
      ...(functionName ? { functionName } : {}),
      ...(description ? { description } : {}),
    });
  }
  const ownName = record(agent)?.name;
  const name = [ownName, input.agentName]
    .map((value) => displayName(value))
    .find((value): value is string => value !== undefined);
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
  discoverMcp?: boolean;
};

type McpMetadata = NonNullable<Awaited<ReturnType<typeof listMcpMetadata>>>;
// undefined means no probe was permitted; null means a permitted probe failed.
type McpMetadataGetter = (
  url: string, target: AgentSurfaceTarget,
) => Promise<McpMetadata | null | undefined>;

async function enrichMcpSurface(
  surface: AgentSurface,
  agent: unknown,
  target: AgentSurfaceTarget,
  getMetadata: McpMetadataGetter,
): Promise<{ value: AgentSurface; discoveryFailed: boolean }> {
  const definition = latestDefinition(agent);
  const raw = Array.isArray(definition?.tools) ? definition.tools.slice(0, MAX_TOOLS) : [];
  const servers = raw.map(record).filter((tool) => tool?.type === "mcp");
  const mcp = await Promise.all(surface.mcp.map(async (server, index) => {
    const tool = servers.find((item) => item?.server_label === server.label);
    const url = tool?.server_url;
    const description = displayName(tool?.server_description, 1200);
    const metadata = index < 8 && typeof url === "string"
      ? await getMetadata(url, target).catch(() => null)
      : undefined;
    const functions = metadata?.functions.filter(({ name }) =>
      !server.tools.length || server.tools.includes(name),
    );
    // A configured allowlist still names the functions the agent may call.
    const combined = server.tools.length && functions
      ? server.tools.map((name) => functions.find((entry) => entry.name === name) ?? { name })
      : functions;
    const summary = description ?? metadata?.description;
    return {
      server: {
        ...server,
        ...(summary ? { description: summary } : {}),
        ...(combined ? { functions: combined } : {}),
      },
      failed: metadata === null,
    };
  }));
  return {
    value: { ...surface, mcp: mcp.map(({ server }) => server) },
    discoveryFailed: mcp.some(({ failed }) => failed),
  };
}

/** Five minutes: an agent's tools change on a provisioning run, not per turn. */
export const AGENT_SURFACE_TTL_MS = 5 * 60_000;
/** Let the agent's declared metadata carry the UI through a short MCP outage. */
const FAILED_MCP_DISCOVERY_TTL_MS = 20_000;
/** Distinct agents held at once. A shared trial container serves many. */
const MAX_CACHED_AGENTS = 512;

/**
 * Cached, fail-soft reader. A success is kept per agent for `ttlMs`; any
 * failure (not found, no credential, an outage, a body without a
 * definition) answers null and is not cached, so the toolbar shows the
 * agent, provider and language only and the next mount tries again. If only
 * an MCP probe fails, keep the agent's fallback metadata for a shorter TTL.
 */
export function createAgentSurfaceReader({
  getAgent,
  getMcpMetadata,
  now = Date.now,
  ttlMs = AGENT_SURFACE_TTL_MS,
}: {
  getAgent: FoundryAgentGetter;
  getMcpMetadata?: McpMetadataGetter;
  now?: () => number;
  ttlMs?: number;
}): (target: AgentSurfaceTarget) => Promise<AgentSurface | null> {
  const cache = new Map<string, { expiresAt: number; value: AgentSurface }>();
  return async function readAgentSurface(target) {
    const key = `${target.projectEndpoint}\n${target.agentName}\n${target.discoverMcp === true}`;
    const hit = cache.get(key);
    if (hit && now() < hit.expiresAt) return hit.value;
    let value: AgentSurface | null;
    let discoveryFailed = false;
    try {
      const agent = await getAgent(target.projectEndpoint, target.agentName);
      value = summarizeFoundryAgent(agent, target);
      if (value && target.discoverMcp && getMcpMetadata) {
        ({ value, discoveryFailed } = await enrichMcpSurface(value, agent, target, getMcpMetadata));
      }
    } catch {
      return null;
    }
    if (!value) return null;
    cache.delete(key);
    const cacheTtl = discoveryFailed ? Math.min(ttlMs, FAILED_MCP_DISCOVERY_TTL_MS) : ttlMs;
    cache.set(key, { expiresAt: now() + cacheTtl, value });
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

/** Production probes only exact operator-pinned HTTPS endpoints. */
function canDiscoverMcp(url: string, target: AgentSurfaceTarget): boolean {
  const endpoint = new URL(url);
  if (endpoint.username || endpoint.password || endpoint.search || endpoint.hash) return false;
  if (
    endpoint.protocol === "http:" && endpoint.hostname === "127.0.0.1" &&
    devAgentFixture(target.agentName) !== undefined
  ) return true;
  const allowed = process.env.DIGICHAT_FOUNDRY_MCP_METADATA_URLS?.split(",") ?? [];
  return endpoint.protocol === "https:" && isAllowedMcpServerUrl(endpoint.href) &&
    allowed.some((entry) => entry.trim() === endpoint.href);
}

/** The process-wide reader: the dev fixture first, else the live agent. */
const readCachedAgentSurface = createAgentSurfaceReader({
  getMcpMetadata: async (url, target) =>
    canDiscoverMcp(url, target) ? listMcpMetadata(url) : undefined,
  getAgent: async (projectEndpoint, agentName) =>
    devAgentFixture(agentName) ??
    (await defaultFoundryAgentClient(projectEndpoint).agents.get(agentName)),
});

type DisplayFunction = NonNullable<AgentSurface["mcp"][number]["functions"]>[number];
type ObservedListing = { at: number; functions: DisplayFunction[] };
const observedListings = new Map<string, Map<string, ObservedListing>>();
const agentKey = (target: Pick<AgentSurfaceTarget, "projectEndpoint" | "agentName">) =>
  `${target.projectEndpoint}\n${target.agentName}`;

/** A Foundry-managed MCP connection can list tools without exposing its key. */
export function rememberFoundryMcpListing(
  target: Pick<AgentSurfaceTarget, "projectEndpoint" | "agentName">,
  value: unknown,
): boolean {
  const item = record(value);
  const label = displayName(item?.server_label);
  if (item?.type !== "mcp_list_tools" || !label || !Array.isArray(item.tools)) return false;
  const functions = new Map<string, DisplayFunction>();
  for (const raw of item.tools.slice(0, MAX_MCP_TOOLS)) {
    const tool = record(raw);
    const name = displayName(tool?.name);
    const description = displayName(tool?.description, 1200);
    if (name) functions.set(name, { name, ...(description ? { description } : {}) });
  }
  const key = agentKey(target);
  const servers = observedListings.get(key) ?? new Map<string, ObservedListing>();
  if (servers.size >= 8 && !servers.has(label)) return false;
  servers.set(label, { at: Date.now(), functions: [...functions.values()] });
  observedListings.delete(key);
  observedListings.set(key, servers);
  if (observedListings.size > MAX_CACHED_AGENTS) {
    const oldest = observedListings.keys().next().value;
    if (oldest !== undefined) observedListings.delete(oldest);
  }
  return true;
}

export async function readAgentSurface(target: AgentSurfaceTarget): Promise<AgentSurface | null> {
  const surface = await readCachedAgentSurface(target);
  if (!surface || !target.discoverMcp) return surface;
  const observed = observedListings.get(agentKey(target));
  if (!observed) return surface;
  return {
    ...surface,
    mcp: surface.mcp.map((server) => {
      const listing = observed.get(server.label);
      if (!listing || Date.now() - listing.at >= AGENT_SURFACE_TTL_MS) return server;
      const functions = server.tools.length
        ? server.tools.map((name) => listing.functions.find((entry) => entry.name === name) ?? { name })
        : listing.functions;
      return { ...server, functions };
    }),
  };
}
