import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AGENT_SURFACE_TTL_MS,
  FOUNDRY_TOOL_KINDS,
  createAgentSurfaceReader,
  devAgentFixture,
  summarizeFoundryAgent,
} from "./agent-surface";

// Agent bodies in the shape `GET agents/{name}?api-version=v1` returns. The
// first two mirror the live dev agents (2026-11-19); the third is the
// definition Apollo provisions for an Everything trial.
const CONNECTION =
  "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg/providers/" +
  "Microsoft.CognitiveServices/accounts/acct/projects/proj/connections/acct-aisearch";
const INDEX = "document_chunks_hnsw_tnt_example";

const agent = (tools: unknown[], extra: Record<string, unknown> = {}) => ({
  object: "agent",
  id: "agent-id",
  name: "agent-id",
  versions: {
    latest: {
      id: "agent-id:5",
      definition: {
        kind: "prompt",
        model: "gpt-5-mini",
        instructions: "SECRET-INSTRUCTIONS do not leak",
        tools,
        ...extra,
      },
      instance_identity: { principal_id: "principal-guid", client_id: "client-guid" },
    },
  },
});

const WEBSITE = agent([
  {
    type: "azure_ai_search",
    azure_ai_search: {
      indexes: [{ project_connection_id: CONNECTION, index_name: INDEX, query_type: "simple" }],
    },
  },
]);
const CHAT_ONLY = agent([{ type: "web_search", filters: { allowed_domains: ["digithings.ai"] } }]);
const EVERYTHING = agent([
  {
    type: "mcp",
    server_label: "datatap",
    server_url: "https://datatap-dev-mcp.azurewebsites.net/",
    require_approval: "never",
    project_connection_id: "trial-b8a589749b7d462fac20d17242be2db7-mcp",
    headers: { "x-api-key": "SECRET-KEY" },
    authorization: "Bearer SECRET-TOKEN",
  },
  { type: "web_search", filters: { allowed_domains: ["datatap.stream"] } },
]);

/** Every value an agent body carries that the browser must never see. */
const NEVER = [
  "subscriptions",
  "connections",
  CONNECTION,
  INDEX,
  "project_connection_id",
  "trial-b8a589749b7d462fac20d17242be2db7-mcp",
  "SECRET",
  "https://",
  "principal-guid",
  "client-guid",
  "agent-id",
  "require_approval",
];

const expectNoLeak = (value: unknown) => {
  const wire = JSON.stringify(value);
  for (const secret of NEVER) expect(wire).not.toContain(secret);
};

describe("FOUNDRY_TOOL_KINDS", () => {
  it("maps each Foundry tool type to the kind and label the toolbar shows", () => {
    expect(FOUNDRY_TOOL_KINDS.azure_ai_search).toEqual({
      kind: "docs_search",
      label: "Documentation search",
    });
    expect(FOUNDRY_TOOL_KINDS.web_search).toEqual({ kind: "web_search", label: "Web search" });
    expect(FOUNDRY_TOOL_KINDS.web_search_preview).toEqual({
      kind: "web_search",
      label: "Web search",
    });
    expect(FOUNDRY_TOOL_KINDS.code_interpreter).toEqual({ kind: "code", label: "Code" });
    expect(FOUNDRY_TOOL_KINDS.file_search).toEqual({ kind: "file_search", label: "File search" });
  });
});

describe("summarizeFoundryAgent", () => {
  it("reads the website agent as one documentation search, and nothing it is wired to", () => {
    const surface = summarizeFoundryAgent(WEBSITE, { agentLabel: "Foundry agent" });
    expect(surface).toEqual({
      agent: "Foundry agent",
      model: "gpt-5-mini",
      tools: [{ kind: "docs_search", label: "Documentation search" }],
      mcp: [],
    });
    expectNoLeak(surface);
  });

  it("reads the ChatOnly trial as one web search, with its allowed domains", () => {
    expect(summarizeFoundryAgent(CHAT_ONLY)).toEqual({
      model: "gpt-5-mini",
      tools: [{ kind: "web_search", label: "Web search", detail: "digithings.ai" }],
      mcp: [],
    });
  });

  it("reads an Everything trial's MCP as its label and host, never its URL or connection", () => {
    const surface = summarizeFoundryAgent(EVERYTHING);
    expect(surface?.mcp).toEqual([
      { label: "datatap", host: "datatap-dev-mcp.azurewebsites.net", tools: [] },
    ]);
    expect(surface?.tools).toEqual([
      { kind: "web_search", label: "Web search", detail: "datatap.stream" },
    ]);
    expectNoLeak(surface);
  });

  it("names MCP tools from the agent's allowed_tools, in either shape", () => {
    const listed = agent([
      { type: "mcp", server_label: "datatap", allowed_tools: ["list_connections", "get_item"] },
    ]);
    expect(summarizeFoundryAgent(listed)?.mcp[0]?.tools).toEqual(["list_connections", "get_item"]);
    const filtered = agent([
      { type: "mcp", server_label: "datatap", allowed_tools: { tool_names: ["search_content"] } },
    ]);
    expect(summarizeFoundryAgent(filtered)?.mcp[0]?.tools).toEqual(["search_content"]);
  });

  it("falls back to the manifest's tool names when the agent lists none", () => {
    const surface = summarizeFoundryAgent(EVERYTHING, {
      manifestMcpTools: { datatap: ["list_connections", "search_content"] },
    });
    expect(surface?.mcp[0]?.tools).toEqual(["list_connections", "search_content"]);
    // The agent's own list wins over the manifest.
    const own = agent([{ type: "mcp", server_label: "datatap", allowed_tools: ["get_item"] }]);
    expect(
      summarizeFoundryAgent(own, { manifestMcpTools: { datatap: ["list_connections"] } })?.mcp[0]
        ?.tools,
    ).toEqual(["get_item"]);
  });

  it("keeps an unknown tool type by name and drops malformed entries", () => {
    const surface = summarizeFoundryAgent(
      agent([
        { type: "bing_grounding", bing_grounding: { connection_id: CONNECTION } },
        { type: "Not A Type!" },
        "not an object",
        null,
        { type: "web_search", filters: { allowed_domains: ["ok.example", "https://bad", "x y"] } },
      ]),
    );
    expect(surface?.tools).toEqual([
      { kind: "bing_grounding", label: "bing_grounding" },
      { kind: "web_search", label: "Web search", detail: "ok.example" },
    ]);
    expectNoLeak(surface);
  });

  it("drops a model, server label or tool name that is not a plain id", () => {
    const surface = summarizeFoundryAgent(
      agent(
        [
          {
            type: "mcp",
            server_label: "<script>",
            server_url: "javascript:alert(1)",
            allowed_tools: ["ok_tool", "../../etc", "a b"],
          },
        ],
        { model: "gpt 5 <b>" },
      ),
    );
    expect(surface?.model).toBeUndefined();
    expect(surface?.mcp).toEqual([{ label: "mcp", tools: ["ok_tool"] }]);
  });

  it("answers null for a body with no definition", () => {
    expect(summarizeFoundryAgent(null)).toBeNull();
    expect(summarizeFoundryAgent({ error: { code: "not_found" } })).toBeNull();
  });
});

describe("createAgentSurfaceReader", () => {
  const target = {
    projectEndpoint: "https://example.services.ai.azure.com/api/projects/p",
    agentName: "digichat-dev",
    agentLabel: "Foundry agent",
  };

  it("caches a read per agent for five minutes", async () => {
    let clock = 0;
    const getAgent = vi.fn(async () => WEBSITE);
    const read = createAgentSurfaceReader({ getAgent, now: () => clock });
    await read(target);
    clock += AGENT_SURFACE_TTL_MS - 1;
    await read(target);
    expect(getAgent).toHaveBeenCalledTimes(1);
    clock += 2;
    await read(target);
    expect(getAgent).toHaveBeenCalledTimes(2);
    expect(AGENT_SURFACE_TTL_MS).toBe(5 * 60_000);
  });

  it("keys the cache on the agent, so two agents never share a summary", async () => {
    const getAgent = vi.fn(async (_endpoint: string, name: string) =>
      name === "digichat-dev" ? WEBSITE : CHAT_ONLY,
    );
    const read = createAgentSurfaceReader({ getAgent });
    expect((await read(target))?.tools[0]?.kind).toBe("docs_search");
    expect((await read({ ...target, agentName: "trial-x" }))?.tools[0]?.kind).toBe("web_search");
  });

  it("fails soft on any error and does not cache the failure", async () => {
    const getAgent = vi
      .fn<(endpoint: string, name: string) => Promise<unknown>>()
      .mockRejectedValueOnce(Object.assign(new Error("agent not found"), { statusCode: 404 }))
      .mockResolvedValueOnce({ unexpected: true })
      .mockResolvedValueOnce(WEBSITE);
    const read = createAgentSurfaceReader({ getAgent });
    expect(await read(target)).toBeNull();
    expect(await read(target)).toBeNull();
    expect((await read(target))?.tools).toHaveLength(1);
    expect(getAgent).toHaveBeenCalledTimes(3);
  });
});

describe("devAgentFixture", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  const fixtureFile = () => {
    const path = join(mkdtempSync(join(tmpdir(), "agent-fixture-")), "agents.json");
    writeFileSync(path, JSON.stringify({ "trial-fixture": EVERYTHING }));
    return path;
  };

  it("serves a listed agent from the file outside production", () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("DIGICHAT_DEV_AGENT_FIXTURES", fixtureFile());
    expect(devAgentFixture("trial-fixture")).toEqual(EVERYTHING);
    expect(devAgentFixture("trial-other")).toBeUndefined();
  });

  it("is never read in a production build", () => {
    vi.stubEnv("NODE_ENV", "production");
    vi.stubEnv("DIGICHAT_DEV_AGENT_FIXTURES", fixtureFile());
    expect(devAgentFixture("trial-fixture")).toBeUndefined();
  });

  it("is off without the switch", () => {
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("DIGICHAT_DEV_AGENT_FIXTURES", "");
    expect(devAgentFixture("trial-fixture")).toBeUndefined();
  });
});
