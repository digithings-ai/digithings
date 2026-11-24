import { describe, expect, it } from "vitest";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { parseAgentSurface } from "@/hooks/use-agent-surface";
import { agentSurfaceMcpRows, agentSurfaceToolRows } from "./embed-composer-menu";

const WEBSITE: AgentSurface = {
  agent: "digichat-dev",
  model: "gpt-5-mini",
  tools: [{ kind: "azure_ai_search", label: "azure_ai_search" }],
  mcp: [],
};

const EVERYTHING: AgentSurface = {
  model: "gpt-5-mini",
  tools: [{ kind: "web_search", label: "web_search", detail: "datatap.stream" }],
  mcp: [
    {
      label: "datatap",
      host: "datatap-dev-mcp.azurewebsites.net",
      tools: ["list_connections", "search_content"],
    },
  ],
};

const shape = (rows: ReturnType<typeof agentSurfaceToolRows>) =>
  rows.map(({ label, value, branch }) => ({ label, value, ...(branch ? { branch } : {}) }));

describe("agent surface menu rows", () => {
  it("lists the website agent's one tool with its one line", () => {
    expect(shape(agentSurfaceToolRows(WEBSITE))).toEqual([
      { label: "azure_ai_search", value: "" },
    ]);
    expect(agentSurfaceMcpRows(WEBSITE)).toEqual([]);
  });

  it("shows one description placeholder when disclosing a built-in without a description", () => {
    const rows = agentSurfaceToolRows(WEBSITE, {
      expanded: new Set(["agent-tools::azure_ai_search::0"]),
      toggle: () => {},
    });
    expect(rows.map(({ label, heading }) => ({ label, heading }))).toEqual([
      { label: "azure_ai_search", heading: undefined },
      { label: "No description reported", heading: true },
    ]);
  });

  it("lists an Everything trial's tools, then each MCP server with its tool tree", () => {
    expect(shape(agentSurfaceToolRows(EVERYTHING))).toEqual([
      { label: "web_search", value: "datatap.stream" },
      { label: "datatap", value: "2 tools" },
      { label: "list_connections", value: "", branch: "mid" },
      { label: "search_content", value: "", branch: "last" },
    ]);
    expect(shape(agentSurfaceMcpRows(EVERYTHING))).toEqual([
      { label: "datatap", value: "datatap-dev-mcp.azurewebsites.net" },
      { label: "list_connections", value: "", branch: "mid" },
      { label: "search_content", value: "", branch: "last" },
    ]);
  });

  it("reads an MCP server with no named tools as just MCP", () => {
    const rows = agentSurfaceToolRows({
      tools: [],
      mcp: [{ label: "datatap", tools: [] }],
    });
    expect(shape(rows)).toEqual([{ label: "datatap", value: "" }]);
  });

  it("is display only: no row toggles, so none renders as a checkbox", () => {
    for (const row of [...agentSurfaceToolRows(EVERYTHING), ...agentSurfaceMcpRows(EVERYTHING)]) {
      expect(row.checked).toBeUndefined();
      expect(() => row.activate()).not.toThrow();
    }
  });
});

describe("parseAgentSurface", () => {
  it("projects only the display fields of discovered MCP functions", () => {
    const surface = parseAgentSurface({
      tools: [],
      mcp: [{
        label: "datatap", tools: [],
        functions: [{ name: "List.Items", description: "List items", inputSchema: { type: "object" } }],
      }],
    });
    expect(surface?.mcp).toEqual([{
      label: "datatap", tools: [],
      functions: [{ name: "List.Items", description: "List items" }],
    }]);
  });

  it("keeps the rendered fields of a route body", () => {
    expect(parseAgentSurface(EVERYTHING)).toEqual(EVERYTHING);
  });

  it("drops anything the toolbar does not render", () => {
    expect(
      parseAgentSurface({
        agent: "digichat-dev",
        endpoint: "https://x.services.ai.azure.com",
        tools: [{ kind: "azure_ai_search", label: "azure_ai_search", connection: "c" }, { kind: 1 }],
        mcp: [{ label: "datatap", url: "https://mcp", tools: ["a", 2] }, { host: "h" }],
      }),
    ).toEqual({
      agent: "digichat-dev",
      tools: [{ kind: "azure_ai_search", label: "azure_ai_search" }],
      mcp: [{ label: "datatap", tools: ["a"] }],
    });
  });

  it("answers null for a body that is not a surface", () => {
    expect(parseAgentSurface(null)).toBeNull();
    expect(parseAgentSurface({ tools: [] })).toBeNull();
    expect(parseAgentSurface("503")).toBeNull();
  });
});
