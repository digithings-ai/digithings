/** Read display metadata over MCP Streamable HTTP. Never forwards credentials. */
export async function listMcpMetadata(url: string) {
  const signal = AbortSignal.timeout(3_000);
  const headers = new Headers({
    accept: "application/json, text/event-stream",
    "content-type": "application/json",
  });
  const post = (body: object) => fetch(url, {
    method: "POST",
    headers,
    body: JSON.stringify({ jsonrpc: "2.0", ...body }),
    signal,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
  });
  const initialized = await post({
    id: 1,
    method: "initialize",
    params: {
      protocolVersion: "2025-03-26",
      capabilities: {},
      clientInfo: { name: "digichat", version: "1" },
    },
  });
  const hello = await rpcResult(initialized, 1);
  if (!hello) return null;
  const version = hello.protocolVersion;
  if (typeof version !== "string" || !/^20\d\d-\d\d-\d\d$/.test(version)) return null;
  const sessionId = initialized.headers.get("Mcp-Session-Id");
  if (sessionId) headers.set("Mcp-Session-Id", sessionId);
  try {
    const notified = await post({ method: "notifications/initialized" });
    await notified.body?.cancel();
    if (!notified.ok) return null;
    const functions = new Map<string, { name: string; description?: string }>();
    const seenCursors = new Set<string>();
    let cursor: string | undefined;
    // Bound requests and payloads while supporting paginated tool catalogs.
    for (let page = 0; page < 8; page++) {
      const id = page + 2;
      const response = await post({ id, method: "tools/list", params: cursor ? { cursor } : {} });
      const result = await rpcResult(response, id);
      if (!result || !Array.isArray(result.tools)) return null;
      for (const entry of result.tools) {
        const tool = object(entry);
        const name = label(tool?.name, 256);
        const description = detail(tool?.description);
        if (!name || functions.has(name)) continue;
        functions.set(name, { name, ...(description ? { description } : {}) });
        if (functions.size > 256) return null;
      }
      if (result.nextCursor === undefined) {
        const description = detail(object(hello.serverInfo)?.description);
        return {
          ...(description ? { description } : {}),
          functions: [...functions.values()],
        };
      }
      cursor = label(result.nextCursor, 1024);
      if (!cursor || seenCursors.has(cursor)) return null;
      seenCursors.add(cursor);
    }
    return null;
  } finally {
    if (sessionId && !signal.aborted) {
      try {
        const ended = await fetch(url, {
          method: "DELETE", headers, signal, redirect: "error", credentials: "omit",
        });
        await ended.body?.cancel();
      } catch {
        // Read-only metadata remains valid if the server does not support DELETE.
      }
    }
  }
}

const object = (value: unknown): Record<string, unknown> | undefined =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown>
    : undefined;

function label(value: unknown, limit: number): string | undefined {
  return typeof value === "string" && value.trim() && value.length <= limit &&
    !/[\p{Cc}]/u.test(value) ? value : undefined;
}

function detail(value: unknown): string | undefined {
  return typeof value === "string" ? label(value.replace(/\s+/g, " ").trim(), 1200) : undefined;
}

function parseResult(raw: string, id: number) {
  try {
    const message = object(JSON.parse(raw));
    return message?.jsonrpc === "2.0" && message.id === id ? object(message.result) : undefined;
  } catch {
    return undefined;
  }
}

/** Parse the matching SSE event without waiting for the server to close. */
async function rpcResult(response: Response, id: number) {
  const reader = response.body?.getReader();
  if (!reader) return undefined;
  try {
    if (!response.ok) return undefined;
    const sse = response.headers.get("content-type")?.includes("text/event-stream");
    const decoder = new TextDecoder();
    let text = "";
    let bytes = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return sse ? undefined : parseResult(text + decoder.decode(), id);
      bytes += value.byteLength;
      if (bytes > 256_000) return undefined;
      text += decoder.decode(value, { stream: true });
      if (!sse) continue;
      const frames = text.split(/\r?\n\r?\n/);
      text = frames.pop() ?? "";
      for (const frame of frames) {
        const raw = frame.split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart()).join("\n");
        const result = parseResult(raw, id);
        if (result) return result;
      }
    }
  } finally {
    void reader.cancel().catch(() => {});
  }
}
