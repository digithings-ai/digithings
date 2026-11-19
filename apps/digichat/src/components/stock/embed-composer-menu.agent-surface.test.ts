import { describe, expect, it } from "vitest";
import type { AgentSurface } from "@digithings-ai/ui/chat/stock";
import { parseAgentSurface } from "@/hooks/use-agent-surface";
import { agentSurfaceMcpRows, agentSurfaceToolRows } from "./embed-composer-menu";

const WEBSITE: AgentSurface = {
  agent: "Foundry agent",
  model: "gpt-5-mini",
  tools: [{ kind: "docs_search", label: "Documentation search" }],
  mcp: [],
};

const EVERYTHING: AgentSurface = {
  model: "gpt-5-mini",
  tools: [{ kind: "web_search", label: "Web search", detail: "datatap.stream" }],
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
      { label: "Documentation search", value: "The documentation index" },
    ]);
    expect(agentSurfaceMcpRows(WEBSITE)).toEqual([]);
  });

  it("lists an Everything trial's tools, then each MCP server with its tool tree", () => {
    expect(shape(agentSurfaceToolRows(EVERYTHING))).toEqual([
      { label: "Web search", value: "Limited to datatap.stream" },
      { label: "/datatap", value: "2 tools" },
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
    expect(shape(rows)).toEqual([{ label: "/datatap", value: "MCP" }]);
  });

  it("is display only: no row toggles, so none renders as a checkbox", () => {
    for (const row of [...agentSurfaceToolRows(EVERYTHING), ...agentSurfaceMcpRows(EVERYTHING)]) {
      expect(row.checked).toBeUndefined();
      expect(() => row.activate()).not.toThrow();
    }
  });
});

describe("parseAgentSurface", () => {
  it("keeps the rendered fields of a route body", () => {
    expect(parseAgentSurface(EVERYTHING)).toEqual(EVERYTHING);
  });

  it("drops anything the toolbar does not render", () => {
    expect(
      parseAgentSurface({
        agent: "Foundry agent",
        endpoint: "https://x.services.ai.azure.com",
        tools: [{ kind: "docs_search", label: "Documentation search", connection: "c" }, { kind: 1 }],
        mcp: [{ label: "datatap", url: "https://mcp", tools: ["a", 2] }, { host: "h" }],
      }),
    ).toEqual({
      agent: "Foundry agent",
      tools: [{ kind: "docs_search", label: "Documentation search" }],
      mcp: [{ label: "datatap", tools: ["a"] }],
    });
  });

  it("answers null for a body that is not a surface", () => {
    expect(parseAgentSurface(null)).toBeNull();
    expect(parseAgentSurface({ tools: [] })).toBeNull();
    expect(parseAgentSurface("503")).toBeNull();
  });
});
