import { afterEach, describe, expect, it, vi } from "vitest";
import { listMcpMetadata } from "./mcp-metadata";

const response = (id: number, result: object) => Response.json({ jsonrpc: "2.0", id, result });

describe("MCP display metadata", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("reads paginated names and descriptions through JSON and SSE without credentials", async () => {
    const fetchImpl = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(response(1, { protocolVersion: "2025-03-26", instructions: "Search sources" }))
      .mockResolvedValueOnce(new Response(null, { status: 202 }))
      .mockResolvedValueOnce(response(2, {
        nextCursor: "next",
        tools: [{ name: "List.Items", description: "List items", inputSchema: { private: "secret" } }],
      }))
      .mockResolvedValueOnce(new Response(
        'data: {"jsonrpc":"2.0","id":3,"result":{"tools":[{"name":"search_content"}]}}\n\n',
        { headers: { "content-type": "text/event-stream" } },
      ));
    vi.stubGlobal("fetch", fetchImpl);
    const endpoint = "https://mcp.example.test/mcp";
    expect(await listMcpMetadata(endpoint)).toEqual({
      description: "Search sources",
      functions: [{ name: "List.Items", description: "List items" }, { name: "search_content" }],
    });
    expect(fetchImpl).toHaveBeenCalledTimes(4);
    for (const [url, init] of fetchImpl.mock.calls) {
      expect(url).toBe(endpoint);
      expect(init?.redirect).toBe("error");
      expect(new Headers(init?.headers).has("authorization")).toBe(false);
    }
    expect(JSON.parse(String(fetchImpl.mock.calls[3]![1]?.body)).params).toEqual({ cursor: "next" });
  });
});
