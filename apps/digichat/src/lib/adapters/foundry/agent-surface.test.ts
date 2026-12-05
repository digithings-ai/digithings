import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  AGENT_SURFACE_TTL_MS,
  createAgentSurfaceReader,
  devAgentFixture,
  readAgentSurface,
  rememberFoundryMcpListing,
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
  id: "agent-internal-id",
  name: "digichat-dev",
  versions: {
    latest: {
      id: "agent-internal-id:5",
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
    server_label: "synthetic-oem",
    server_url: "https://synthetic-oem-dev-mcp.azurewebsites.net/",
    require_approval: "never",
    project_connection_id: "trial-b8a589749b7d462fac20d17242be2db7-mcp",
    headers: { "x-api-key": "SECRET-KEY" },
    authorization: "Bearer SECRET-TOKEN",
  },
  { type: "web_search", filters: { allowed_domains: ["synthetic-oem.stream"] } },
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
  "agent-internal-id",
  "require_approval",
];

const expectNoLeak = (value: unknown) => {
  const wire = JSON.stringify(value);
  for (const secret of NEVER) expect(wire).not.toContain(secret);
};

describe("verbatim backend names", () => {
  it("copies each name through unchanged, on every field the UI prints", () => {
    const body = agent(
      [
        { type: "azure_ai_search" },
        { type: "web_search", filters: { allowed_domains: ["synthetic-oem.stream"] } },
        { type: "web_search_preview" },
        { type: "code_interpreter" },
        { type: "file_search" },
        { type: "mcp", server_label: "synthetic-oem", allowed_tools: ["list_connections", "search_content"] },
      ],
    );
    const surface = summarizeFoundryAgent(body);
    const names = [
      surface?.agent,
      surface?.model,
      ...(surface?.tools ?? []).flatMap((tool) => [tool.kind, tool.label]),
      surface?.tools.find((tool) => tool.kind === "web_search")?.detail,
      surface?.mcp[0]?.label,
      ...(surface?.mcp[0]?.tools ?? []),
    ];
    expect(names).toEqual([
      "digichat-dev",
      "gpt-5-mini",
      "azure_ai_search",
      "azure_ai_search",
      "web_search",
      "web_search",
      "web_search_preview",
      "web_search_preview",
      "code_interpreter",
      "code_interpreter",
      "file_search",
      "file_search",
      "synthetic-oem.stream",
      "synthetic-oem",
      "list_connections",
      "search_content",
    ]);
  });
});

describe("summarizeFoundryAgent", () => {
  it("reads the website agent as one documentation search, and nothing it is wired to", () => {
    const surface = summarizeFoundryAgent(WEBSITE);
    expect(surface).toEqual({
      agent: "digichat-dev",
      model: "gpt-5-mini",
      tools: [{ kind: "azure_ai_search", label: "azure_ai_search" }],
      mcp: [],
    });
    expectNoLeak(surface);
  });

  it("reads the ChatOnly trial as one web search, with its allowed domains", () => {
    expect(summarizeFoundryAgent(CHAT_ONLY)).toEqual({
      agent: "digichat-dev",
      model: "gpt-5-mini",
      tools: [{ kind: "web_search", label: "web_search", detail: "digithings.ai" }],
      mcp: [],
    });
  });

  it("reads an Everything trial's MCP as its label and host, never its URL or connection", () => {
    const surface = summarizeFoundryAgent(EVERYTHING);
    expect(surface?.mcp).toEqual([
      { label: "synthetic-oem", host: "synthetic-oem-dev-mcp.azurewebsites.net", tools: [] },
    ]);
    expect(surface?.tools).toEqual([
      { kind: "web_search", label: "web_search", detail: "synthetic-oem.stream" },
    ]);
    expectNoLeak(surface);
  });

  it("names MCP tools from the agent's allowed_tools, in either shape", () => {
    const listed = agent([
      { type: "mcp", server_label: "synthetic-oem", allowed_tools: ["list_connections", "get_item"] },
    ]);
    expect(summarizeFoundryAgent(listed)?.mcp[0]?.tools).toEqual(["list_connections", "get_item"]);
    const filtered = agent([
      { type: "mcp", server_label: "synthetic-oem", allowed_tools: { tool_names: ["search_content"] } },
    ]);
    expect(summarizeFoundryAgent(filtered)?.mcp[0]?.tools).toEqual(["search_content"]);
  });

  it("falls back to the manifest's tool names when the agent lists none", () => {
    const surface = summarizeFoundryAgent(EVERYTHING, {
      manifestMcpTools: { "synthetic-oem": ["list_connections", "search_content"] },
    });
    expect(surface?.mcp[0]?.tools).toEqual(["list_connections", "search_content"]);
    // The agent's own list wins over the manifest.
    const own = agent([{ type: "mcp", server_label: "synthetic-oem", allowed_tools: ["get_item"] }]);
    expect(
      summarizeFoundryAgent(own, { manifestMcpTools: { "synthetic-oem": ["list_connections"] } })?.mcp[0]
        ?.tools,
    ).toEqual(["get_item"]);
  });

  it("keeps an unknown tool type by its own text and drops non-object entries", () => {
    const surface = summarizeFoundryAgent(
      agent([
        { type: "bing_grounding", bing_grounding: { connection_id: CONNECTION } },
        { type: "Not A Type!" },
        { type: "Web Search" },
        "not an object",
        null,
        { type: "web_search", filters: { allowed_domains: ["ok.example", "https://bad", "x y"] } },
      ]),
    );
    expect(surface?.tools).toEqual([
      { kind: "bing_grounding", label: "bing_grounding" },
      { kind: "Not A Type!", label: "Not A Type!" },
      { kind: "Web Search", label: "Web Search" },
      { kind: "web_search", label: "web_search", detail: "ok.example" },
    ]);
    expectNoLeak(surface);
  });

  it("copies a backend name through unchanged, including a space, a capital and unicode", () => {
    const surface = summarizeFoundryAgent({
      object: "agent",
      name: "DigiChat Dev",
      versions: {
        latest: {
          definition: {
            model: "GPT 5 Mini",
            instructions: "SECRET-INSTRUCTIONS do not leak",
            tools: [
              {
                type: "Azure AI Search",
                azure_ai_search: {
                  indexes: [{ project_connection_id: CONNECTION, index_name: INDEX }],
                },
              },
              {
                type: "mcp",
                server_label: "synthetic-oem MCP",
                server_url: "https://synthetic-oem-dev-mcp.azurewebsites.net/secret-path",
                headers: { "x-api-key": "SECRET-KEY" },
                project_connection_id: CONNECTION,
                allowed_tools: ["list jobs", "导出"],
              },
            ],
          },
        },
      },
    });
    expect(surface).toEqual({
      agent: "DigiChat Dev",
      model: "GPT 5 Mini",
      tools: [{ kind: "Azure AI Search", label: "Azure AI Search" }],
      mcp: [
        {
          label: "synthetic-oem MCP",
          host: "synthetic-oem-dev-mcp.azurewebsites.net",
          tools: ["list jobs", "导出"],
        },
      ],
    });
    const wire = JSON.stringify(surface);
    for (const secret of [CONNECTION, INDEX, "SECRET", "secret-path", "https://", "x-api-key"]) {
      expect(wire).not.toContain(secret);
    }
  });

  it("keeps a name that is not a plain id, and still drops the server URL", () => {
    const surface = summarizeFoundryAgent(
      agent(
        [
          {
            type: "mcp",
            server_label: "synthetic-oem MCP",
            server_url: "https://synthetic-oem-dev-mcp.azurewebsites.net/",
            allowed_tools: ["ok_tool", "a b", "recherché", "https://evil.example/tool"],
          },
          {
            type: "mcp",
            server_label: "<script>",
            server_url: "javascript:alert(1)",
            allowed_tools: ["x"],
          },
        ],
        { model: "gpt 5 <b>" },
      ),
    );
    expect(surface?.model).toBe("gpt 5 <b>");
    expect(surface?.mcp).toEqual([
      {
        label: "synthetic-oem MCP",
        host: "synthetic-oem-dev-mcp.azurewebsites.net",
        tools: ["ok_tool", "a b", "recherché", "https://evil.example/tool"],
      },
      { label: "<script>", tools: ["x"] },
    ]);
    const wire = JSON.stringify(surface);
    expect(wire).not.toContain("javascript:");
    expect(wire).not.toContain(CONNECTION);
    expect(wire).not.toContain("SECRET");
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
  };

  it("caches discovery while keeping functions separate from the agent allowlist", async () => {
    const getAgent = vi.fn(async () => EVERYTHING);
    const getMcpMetadata = vi.fn(async () => ({
      description: "Search backup sources",
      functions: [{ name: "Search.Content", description: "Find a matching item" }],
    }));
    const read = createAgentSurfaceReader({ getAgent, getMcpMetadata });
    const trial = { ...target, discoverMcp: true };
    const value = await read(trial);
    expect(value?.mcp[0]).toMatchObject({
      label: "synthetic-oem",
      description: "Search backup sources",
      tools: [],
      functions: [{ name: "Search.Content", description: "Find a matching item" }],
    });
    expectNoLeak(value);
    expect(await read(trial)).toEqual(value);
    expect(getMcpMetadata).toHaveBeenCalledOnce();
    expect(getMcpMetadata).toHaveBeenCalledWith("https://synthetic-oem-dev-mcp.azurewebsites.net/", trial);
  });

  it("retries failed MCP discovery after 20 seconds while caching the fallback briefly", async () => {
    let clock = 0;
    const getMcpMetadata = vi.fn()
      .mockRejectedValueOnce(new Error("MCP unavailable"))
      .mockResolvedValue({ functions: [{ name: "search_content" }] });
    const read = createAgentSurfaceReader({
      getAgent: async () => EVERYTHING,
      getMcpMetadata,
      now: () => clock,
    });
    const trial = { ...target, discoverMcp: true };
    expect((await read(trial))?.mcp[0]?.functions).toBeUndefined();
    clock = 19_999;
    expect((await read(trial))?.mcp[0]?.functions).toBeUndefined();
    expect(getMcpMetadata).toHaveBeenCalledTimes(1);
    clock = 20_000;
    expect((await read(trial))?.mcp[0]?.functions).toEqual([{ name: "search_content" }]);
    clock += AGENT_SURFACE_TTL_MS - 1;
    await read(trial);
    expect(getMcpMetadata).toHaveBeenCalledTimes(2);
  });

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
    expect((await read(target))?.tools[0]?.kind).toBe("azure_ai_search");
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

describe("MCP discovery URL pinning", () => {
  const dirs: string[] = [];
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    for (const dir of dirs.splice(0)) rmSync(dir, { recursive: true, force: true });
  });

  it.each([
    { name: "an unpinned HTTPS path", url: "https://mcp.example.test/other",
      pin: "https://mcp.example.test/mcp", probe: false },
    { name: "a pinned HTTP host", url: "http://mcp.example.test/mcp",
      pin: "http://mcp.example.test/mcp", probe: false },
    { name: "the dev fixture loopback", url: "http://127.0.0.1:18748/mcp",
      pin: "", probe: true },
  ])("probes only permitted URLs ($name)", async ({ name, url, pin, probe }) => {
    const dir = mkdtempSync(join(tmpdir(), "mcp-pinning-"));
    dirs.push(dir);
    const file = join(dir, "agents.json");
    writeFileSync(file, JSON.stringify({
      [name]: agent([{ type: "mcp", server_label: "example", server_url: url }]),
    }));
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("DIGICHAT_DEV_AGENT_FIXTURES", file);
    vi.stubEnv("DIGICHAT_FOUNDRY_MCP_METADATA_URLS", pin);
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 503 }));
    vi.stubGlobal("fetch", fetchImpl);
    const result = await readAgentSurface({
      projectEndpoint: "https://project.example.test",
      agentName: name,
      discoverMcp: true,
    });
    expect(result?.mcp).toEqual([{ label: "example", host: new URL(url).hostname, tools: [] }]);
    expect(fetchImpl).toHaveBeenCalledTimes(probe ? 1 : 0);
    if (probe) expect(fetchImpl.mock.calls[0]?.[0]).toBe(url);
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

  it("uses Foundry's observed functions for a server that needs Foundry-managed auth", async () => {
    const target = {
      projectEndpoint: "https://example.test",
      agentName: "trial-fixture",
      discoverMcp: true,
    };
    vi.stubEnv("NODE_ENV", "development");
    vi.stubEnv("DIGICHAT_DEV_AGENT_FIXTURES", fixtureFile());
    vi.stubEnv("DIGICHAT_FOUNDRY_MCP_METADATA_URLS", "");
    expect((await readAgentSurface(target))?.mcp[0]?.functions).toBeUndefined();
    expect(rememberFoundryMcpListing(target, {
      type: "mcp_list_tools", server_label: "synthetic-oem",
      tools: [{ name: "List.Items", description: "List items", input_schema: { private: "SECRET" } }],
    })).toBe(true);
    const value = await readAgentSurface(target);
    expect(value?.mcp[0]?.functions).toEqual([{ name: "List.Items", description: "List items" }]);
    expectNoLeak(value);
  });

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
