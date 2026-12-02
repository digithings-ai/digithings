import { afterEach, describe, expect, it, vi } from "vitest";
import { listMcpMetadata } from "./mcp-metadata";

const endpoint = "https://mcp.example.test/mcp";
const protocolVersion = "2025-03-26";
const response = (id: number, result: object, headers?: HeadersInit) =>
  Response.json({ jsonrpc: "2.0", id, result }, { headers });

describe("MCP display metadata", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("reads paginated JSON and SSE, sending only content negotiation and session headers", async () => {
    const replies = [
      response(1, {
        protocolVersion,
        serverInfo: { name: "search", version: "1", description: "Search sources" },
        instructions: "Private model guidance",
      }, { "Mcp-Session-Id": "probe-session" }),
      new Response(null, { status: 202 }),
      response(2, {
        nextCursor: "next",
        tools: [{ name: "List.Items", description: "List items", inputSchema: { private: "secret" } }],
      }),
      new Response(
        'data: {"jsonrpc":"2.0","id":3,"result":{"tools":[{"name":"search_content"}]}}\n\n',
        { headers: { "content-type": "text/event-stream" } },
      ),
      new Response(null, { status: 204 }),
    ];
    const outboundHeaders: Headers[] = [];
    const fetchImpl = vi.fn<typeof fetch>(async (_url, init) => {
      outboundHeaders.push(new Headers(init?.headers));
      return replies.shift()!;
    });
    vi.stubGlobal("fetch", fetchImpl);

    expect(await listMcpMetadata(endpoint)).toEqual({
      description: "Search sources",
      functions: [{ name: "List.Items", description: "List items" }, { name: "search_content" }],
    });

    expect(fetchImpl).toHaveBeenCalledTimes(5);
    const initialHeaders = {
      accept: "application/json, text/event-stream",
      "content-type": "application/json",
    };
    for (const [index, [url, init]] of fetchImpl.mock.calls.entries()) {
      expect(url).toBe(endpoint);
      expect(init?.redirect).toBe("error");
      expect(init?.credentials).toBe("omit");
      expect(Object.fromEntries(outboundHeaders[index]!)).toEqual(index === 0
        ? initialHeaders
        : { ...initialHeaders, "mcp-session-id": "probe-session" });
    }
    expect(JSON.parse(String(fetchImpl.mock.calls[3]![1]?.body)).params).toEqual({ cursor: "next" });
    expect(fetchImpl.mock.calls[4]![1]?.method).toBe("DELETE");
  });

  it("omits the server description when initialize only provides instructions", async () => {
    vi.stubGlobal("fetch", vi.fn<typeof fetch>()
      .mockResolvedValueOnce(response(1, { protocolVersion, instructions: "Private guidance" }))
      .mockResolvedValueOnce(new Response(null, { status: 202 }))
      .mockResolvedValueOnce(response(2, { tools: [] })));

    expect(await listMcpMetadata(endpoint)).toEqual({ functions: [] });
  });

  it("refuses a redirect without following its location", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(
      new Response(null, { status: 307, headers: { location: "https://other.example.test/" } }),
    );
    vi.stubGlobal("fetch", fetchImpl);

    expect(await listMcpMetadata(endpoint)).toBeNull();
    expect(fetchImpl).toHaveBeenCalledExactlyOnceWith(endpoint, expect.objectContaining({
      redirect: "error",
    }));
  });

  it("aborts an unresponsive metadata probe", async () => {
    const fetchImpl = vi.fn<typeof fetch>((_url, init) => new Promise((_resolve, reject) => {
      init?.signal?.addEventListener("abort", () => reject(init.signal?.reason), { once: true });
    }));
    vi.stubGlobal("fetch", fetchImpl);

    await expect(listMcpMetadata(endpoint)).rejects.toMatchObject({ name: "TimeoutError" });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it.each([
    ["a malformed reply", () => new Response("{", { headers: { "content-type": "application/json" } })],
    ["an oversized valid reply", () => response(1, { protocolVersion, padding: "x".repeat(256_001) })],
    ["an unavailable MCP", () => new Response(null, { status: 503 })],
  ])("returns no metadata for %s", async (_name, makeResponse) => {
    const fetchImpl = vi.fn<typeof fetch>().mockResolvedValue(makeResponse());
    vi.stubGlobal("fetch", fetchImpl);

    expect(await listMcpMetadata(endpoint)).toBeNull();
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  it("lets the caller handle an MCP connection failure", async () => {
    const fetchImpl = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("MCP connection failed"));
    vi.stubGlobal("fetch", fetchImpl);

    await expect(listMcpMetadata(endpoint)).rejects.toThrow("MCP connection failed");
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });
});
