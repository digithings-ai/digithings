import { describe, expect, it, vi } from "vitest";
import type { UIMessage } from "ai";
import { MAX_DOCUMENTS, type ActivitySpan } from "@/lib/chat-activity";
import {
  CONVERSATION_PART_TYPE,
  conversationIdFromParts,
  createActivityWriteContext,
  finishStandardActivity,
  uiMessagesForUpstream,
  writeStandardActivity,
} from "./ui-stream-parts";
import { mapDigigraphTraceToSpans } from "@/lib/adapters/digithings/activity";

function collect(span: ActivitySpan | ActivitySpan[], finish = true): Record<string, unknown>[] {
  const chunks: Record<string, unknown>[] = [];
  const writer = {
    write: (c: Record<string, unknown>) => chunks.push(c),
  };
  const ctx = createActivityWriteContext();
  for (const s of Array.isArray(span) ? span : [span]) {
    writeStandardActivity(writer as Parameters<typeof writeStandardActivity>[0], s, ctx);
  }
  if (finish) finishStandardActivity(writer as Parameters<typeof finishStandardActivity>[0], ctx);
  return chunks;
}

describe("writeStandardActivity", () => {
  it("never emits branded activity part types", () => {
    const chunks = collect({
      operation: "execute_tool",
      status: "started",
      label: "Searching…",
      toolName: "file_search",
      query: "auth",
    });
    const types = chunks.map((c) => c.type);
    expect(types).not.toContain("data-digichatActivity");
    expect(types).not.toContain("data-digigraphTrace");
    expect(types).toContain("tool-input-start");
  });

  it("maps execute_tool started/completed onto tool input/output chunks", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "file_search",
        toolName: "file_search",
        query: "auth",
      },
      {
        operation: "execute_tool",
        status: "completed",
        label: "file_search",
        toolName: "file_search",
        query: "auth",
      },
    ]);
    expect(chunks[0]).toMatchObject({
      type: "tool-input-start",
      toolName: "file_search",
      title: "file_search",
    });
    expect(chunks.some((c) => c.type === "tool-input-available")).toBe(true);
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(true);
    const start = chunks.find((c) => c.type === "tool-input-start");
    const out = chunks.find((c) => c.type === "tool-output-available");
    expect(out?.toolCallId).toBe(start?.toolCallId);
    const delta = chunks.find((c) => c.type === "tool-input-delta");
    expect(delta?.inputTextDelta).toBe(JSON.stringify({ query: "auth" }, null, 2));
    const input = chunks.find((c) => c.type === "tool-input-available");
    expect(input?.input).toEqual({ query: "auth" });
    expect(out?.output).toMatchObject({ query: "auth" });
    expect(out?.output).toHaveProperty("durationMs");
  });

  it("mints a new toolCallId per invocation of the same tool name", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "digisearch",
        toolName: "digisearch",
        query: "first",
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "digisearch",
        query: "first",
        documents: [{ title: "A", path: "a.md", snippet: "alpha" }],
      },
      {
        operation: "execute_tool",
        status: "started",
        label: "digisearch",
        toolName: "digisearch",
        query: "second",
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "digisearch",
        query: "second",
        documents: [{ title: "B", path: "b.md", snippet: "beta" }],
      },
    ]);
    const starts = chunks.filter((c) => c.type === "tool-input-start");
    expect(starts).toHaveLength(2);
    expect(starts[0]?.toolCallId).not.toBe(starts[1]?.toolCallId);
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    expect(outputs).toHaveLength(2);
    expect(outputs[0]?.toolCallId).toBe(starts[0]?.toolCallId);
    expect(outputs[1]?.toolCallId).toBe(starts[1]?.toolCallId);
    expect(outputs[0]?.output).toMatchObject({
      query: "first",
      hitCount: 1,
      documents: [{ title: "A", path: "a.md", snippet: "alpha" }],
    });
    expect(outputs[0]?.output).not.toHaveProperty("status");
    expect(outputs[0]?.output).not.toHaveProperty("label");
  });

  it("collapses a streamed call and its later output item into one row", () => {
    // Live Foundry sequence: `.added` opens the search row, the call's `.done`
    // settles it with the query, and the `azure_ai_search_call_output` item —
    // same call_id — arrives afterwards. That output must land on the SAME row
    // (AI SDK replaces tool-output-available in place), not mint a second one.
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "Searching the knowledge base…",
        toolName: "azure_ai_search",
        callId: "call_1",
      },
      {
        operation: "execute_tool",
        status: "completed",
        label: 'Searched for: "auth"',
        toolName: "azure_ai_search",
        query: "auth",
        callId: "call_1",
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "azure_ai_search",
        callId: "call_1",
        documents: [{ title: "Auth doc", path: "https://example.com/auth" }],
      },
    ]);
    const starts = chunks.filter((c) => c.type === "tool-input-start");
    expect(starts).toHaveLength(1);
    const inputs = chunks.filter((c) => c.type === "tool-input-available");
    expect(inputs).toHaveLength(1);
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    expect(outputs).toHaveLength(2);
    expect(outputs.every((c) => c.toolCallId === starts[0]?.toolCallId)).toBe(true);
    expect(outputs.at(-1)?.output).toMatchObject({
      query: "auth",
      documents: [{ title: "Auth doc", path: "https://example.com/auth" }],
    });
  });

  it("does not emit tool-input-available on a started call until finish (avoids Approve)", () => {
    const chunks = collect(
      {
        operation: "execute_tool",
        status: "started",
        label: "digivault_search_notes",
        toolName: "digivault_search_notes",
        query: "digigraph",
      },
      false,
    );
    expect(chunks.some((c) => c.type === "tool-input-start")).toBe(true);
    expect(chunks.some((c) => c.type === "tool-input-available")).toBe(false);
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(false);
  });

  it("settles leftover started tools as failed on finish so Allow/Deny never sticks", () => {
    const chunks = collect({
      operation: "execute_tool",
      status: "started",
      label: "digivault_get_note",
      toolName: "digivault_get_note",
      toolInput: { vault_paths: ["clients/digithings/architecture.md"] },
    });
    // The row still settles (so an Approve/Deny affordance cannot stick)...
    expect(chunks.some((c) => c.type === "tool-input-available")).toBe(true);
    const err = chunks.find((c) => c.type === "tool-output-error");
    expect(err).toBeDefined();
    expect(typeof err?.errorText).toBe("string");
    // ...but a tool that never returned is never reported as a success.
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(false);
    const start = chunks.find((c) => c.type === "tool-input-start");
    expect(err?.toolCallId).toBe(start?.toolCallId);
  });

  it("keeps a real result as the only path to a completed row", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "tenanta__list_connections",
        toolName: "tenanta__list_connections",
      },
      {
        operation: "execute_tool",
        status: "completed",
        label: "tenanta__list_connections",
        toolName: "tenanta__list_connections",
        toolResult: { connections: [{ name: "a" }] },
      },
    ]);
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    expect(outputs).toHaveLength(1);
    expect(outputs[0]?.output).toMatchObject({ result: { connections: [{ name: "a" }] } });
    expect(chunks.some((c) => c.type === "tool-output-error")).toBe(false);
  });

  it("maps a failed tool span to tool-output-error, not a successful result", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "tenanta__get_item",
        toolName: "tenanta__get_item",
        callId: "c1",
      },
      {
        operation: "execute_tool",
        status: "failed",
        label: "tenanta__get_item",
        toolName: "tenanta__get_item",
        callId: "c1",
        toolResult: "not found",
      },
    ]);
    const err = chunks.find((c) => c.type === "tool-output-error");
    expect(err?.errorText).toBe("not found");
    expect(err?.toolCallId).toBe(
      chunks.find((c) => c.type === "tool-input-start")?.toolCallId,
    );
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(false);
  });

  it("uses object error text, then a fallback, for a failed tool with no string result", () => {
    const fromContent = collect({
      operation: "execute_tool",
      status: "failed",
      label: "search",
      toolName: "search",
      toolResult: { content: "upstream said no" },
    });
    expect(fromContent.find((c) => c.type === "tool-output-error")?.errorText).toBe(
      "upstream said no",
    );

    const fromError = collect({
      operation: "execute_tool",
      status: "failed",
      label: "search",
      toolName: "search",
      toolResult: { error: "boom" },
    });
    expect(fromError.find((c) => c.type === "tool-output-error")?.errorText).toBe("boom");

    const fallback = collect({
      operation: "execute_tool",
      status: "failed",
      label: "search",
      toolName: "search",
    });
    expect(fallback.find((c) => c.type === "tool-output-error")?.errorText).toBe("Tool failed.");
    expect(fallback.some((c) => c.type === "tool-output-available")).toBe(false);
  });

  it("keeps started MCP args on the retrieve result row", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "digivault_get_note",
        toolName: "digivault_get_note",
        toolInput: { vault_paths: ["clients/digithings/architecture.md"] },
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Loaded full note",
        toolName: "digivault_get_note",
        documents: [
          {
            title: "architecture",
            path: "clients/digithings/architecture.md",
            body: "# digigraph\norchestration hub",
          },
        ],
      },
    ]);
    const out = chunks.find((c) => c.type === "tool-output-available");
    expect(out?.output).toMatchObject({
      vault_paths: ["clients/digithings/architecture.md"],
      hitCount: 1,
      documents: [
        expect.objectContaining({
          path: "clients/digithings/architecture.md",
          body: "# digigraph\norchestration hub",
        }),
      ],
    });
    expect(chunks.filter((c) => c.type === "tool-output-available")).toHaveLength(1);
  });

  it("maps retrieve documents to source-url or source-document plus tool output", () => {
    const chunks = collect({
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      toolName: "rag_sources",
      query: "auth",
      documents: [
        { title: "Auth", path: "https://x/auth", snippet: "JWT" },
        { title: "Note", path: "vault/note.md", body: "# hi" },
      ],
    });
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(true);
    expect(chunks).toContainEqual(
      expect.objectContaining({
        type: "source-url",
        url: "https://x/auth",
        title: "Auth",
      }),
    );
    expect(chunks).toContainEqual(
      expect.objectContaining({
        type: "source-document",
        title: "Note",
        filename: "vault/note.md",
        mediaType: "text/markdown",
      }),
    );
  });

  it("does not emit source parts when documents were withheld", () => {
    const chunks = collect({
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      toolName: "file_search",
      query: "auth",
      documentsWithheld: true,
    });
    expect(chunks.some((c) => String(c.type).startsWith("source-"))).toBe(false);
    const out = chunks.find((c) => c.type === "tool-output-available");
    expect(out?.output).toMatchObject({ documentsWithheld: true, query: "auth", hitCount: 0 });
    expect(out?.output).not.toHaveProperty("documents");
  });

  it("keeps hitCount when labels withheld documents", () => {
    const chunks = collect({
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      toolName: "digisearch",
      query: "digigraph",
      documentsWithheld: true,
      hitCount: 7,
    });
    const out = chunks.find((c) => c.type === "tool-output-available");
    expect(out?.output).toMatchObject({
      query: "digigraph",
      hitCount: 7,
      documentsWithheld: true,
    });
  });

  it("maps reasoningDelta onto reasoning chunks and closes on finish", () => {
    const chunks = collect({
      operation: "chat",
      status: "started",
      label: "Thinking",
      reasoningDelta: "step 1",
    });
    expect(chunks.map((c) => c.type)).toEqual([
      "reasoning-start",
      "reasoning-delta",
      "reasoning-end",
    ]);
    expect(chunks[1]).toMatchObject({ delta: "step 1" });
  });

  it("mints a new reasoning id after tools so later thinking is its own part", () => {
    const chunks = collect([
      {
        operation: "chat",
        status: "started",
        label: "Thinking",
        reasoningDelta: "first burst",
      },
      {
        operation: "execute_tool",
        status: "started",
        label: "digisearch",
        toolName: "digisearch",
        query: "jwt",
        toolInput: { query: "jwt", mode: "keyword" },
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "digisearch",
        query: "jwt",
        documents: [{ title: "A", path: "a.md", snippet: "alpha" }],
      },
      {
        operation: "chat",
        status: "started",
        label: "Thinking",
        reasoningDelta: "second burst",
      },
      {
        operation: "execute_tool",
        status: "started",
        label: "digivault_get_note",
        toolName: "digivault_get_note",
        toolInput: { vault_paths: ["clients/digithings/a.md"] },
      },
    ]);
    const starts = chunks.filter((c) => c.type === "reasoning-start");
    const deltas = chunks.filter((c) => c.type === "reasoning-delta");
    expect(starts).toHaveLength(2);
    expect(starts[0]?.id).not.toBe(starts[1]?.id);
    expect(deltas[0]).toMatchObject({ id: starts[0]?.id, delta: "first burst" });
    expect(deltas[1]).toMatchObject({ id: starts[1]?.id, delta: "second burst" });
    const types = chunks.map((c) => c.type);
    expect(types.indexOf("reasoning-end")).toBeLessThan(types.indexOf("tool-input-start"));
    expect(types.lastIndexOf("reasoning-start")).toBeGreaterThan(types.indexOf("tool-output-available"));
    expect(chunks.find((c) => c.type === "tool-input-start")).toMatchObject({
      toolName: "digisearch",
      title: "digisearch",
    });
    expect(
      chunks.filter((c) => c.type === "tool-input-start").map((c) => c.title),
    ).toEqual(["digisearch", "digivault_get_note"]);
  });

  it("joins a tenant digisearch tool's rag_sources result onto its call row (REF-3269)", () => {
    for (const tool of ["digisearch_zammad_tickets", "digisearch_tenantb_help"]) {
      const spans = [
        ...mapDigigraphTraceToSpans(
          {
            type: "tool_call",
            payload: { tool, status: "started", query: "Postfach", arguments: { query: "Postfach" } },
          },
          "full",
        ),
        ...mapDigigraphTraceToSpans(
          {
            type: "rag_sources",
            payload: {
              tool,
              query: "Postfach",
              arguments: { query: "Postfach" },
              hit_count: 1,
              sources: [{ doc_id: "t1", snippet: "mailbox", metadata: { url: "https://example.com/t/1", title: "Ticket 1" } }],
            },
          },
          "full",
        ),
      ];
      const chunks = collect(spans);
      const starts = chunks.filter((c) => c.type === "tool-input-start");
      expect(starts).toHaveLength(1);
      expect(starts[0]).toMatchObject({ toolName: tool });
      expect(String(starts[0].title)).toBe(tool);
      const outs = chunks.filter((c) => c.type === "tool-output-available");
      expect(outs).toHaveLength(1);
      expect(outs[0].toolCallId).toBe(starts[0].toolCallId);
    }
  });

  it("titles digisearch_fetch_all with the exact backend id", () => {
    const chunks = collect({
      operation: "execute_tool",
      status: "started",
      label: "digisearch_fetch_all",
      toolName: "digisearch_fetch_all",
      toolInput: { mode: "keyword" },
    });
    expect(chunks.find((c) => c.type === "tool-input-start")).toMatchObject({
      toolName: "digisearch_fetch_all",
      title: "digisearch_fetch_all",
    });
  });

  it("keeps consecutive reasoning deltas on one id until a tool round", () => {
    const chunks = collect(
      [
        {
          operation: "chat",
          status: "started",
          label: "Thinking",
          reasoningDelta: "one ",
        },
        {
          operation: "chat",
          status: "started",
          label: "Thinking",
          reasoningDelta: "two",
        },
      ],
      false,
    );
    const starts = chunks.filter((c) => c.type === "reasoning-start");
    expect(starts).toHaveLength(1);
    expect(chunks.filter((c) => c.type === "reasoning-delta")).toEqual([
      expect.objectContaining({ id: starts[0]?.id, delta: "one " }),
      expect.objectContaining({ id: starts[0]?.id, delta: "two" }),
    ]);
    expect(chunks.some((c) => c.type === "reasoning-end")).toBe(false);
  });

  it("maps opaque chat progress to unbranded data-status", () => {
    const chunks = collect({
      operation: "chat",
      status: "started",
      label: "Searching…",
    });
    expect(chunks[0]).toMatchObject({
      type: "data-status",
      transient: true,
      data: { status: "started", label: "Searching…" },
    });
  });

  it("maps a research brief onto data-status.brief", () => {
    const chunks = collect({
      operation: "chat",
      status: "completed",
      label: "Research brief",
      brief: { themes: [{ label: "Auth", summary: "RS256" }] },
    });
    expect(chunks[0]).toMatchObject({
      type: "data-status",
      data: {
        label: "Research brief",
        brief: { themes: [{ label: "Auth", summary: "RS256" }] },
      },
    });
  });
});

describe("uiMessagesForUpstream", () => {
  it("keeps only text parts so digigraph never sees UI tool/source/data", () => {
    const messages = [
      {
        id: "u1",
        role: "user",
        parts: [{ type: "text", text: "hi" }],
      },
      {
        id: "a1",
        role: "assistant",
        parts: [
          { type: "text", text: "hello" },
          { type: "data-status", data: { label: "Searching…" } },
          { type: "source-url", sourceId: "s1", url: "https://x", title: "X" },
        ],
      },
    ] as unknown as UIMessage[];
    const out = uiMessagesForUpstream(messages);
    expect(out).toHaveLength(2);
    expect(out[1]?.parts).toEqual([{ type: "text", text: "hello" }]);
  });

  it("folds page-context.html into the user text for digigraph", () => {
    const html = "<main><h1>Brief</h1></main>";
    const messages = [
      {
        id: "u1",
        role: "user",
        parts: [
          { type: "text", text: "What changed?" },
          {
            type: "file",
            filename: "page-context.html",
            mediaType: "text/html",
            url: `data:text/html;charset=utf-8,${encodeURIComponent(html)}`,
          },
        ],
      },
    ] as unknown as UIMessage[];
    const out = uiMessagesForUpstream(messages);
    expect(out[0]?.parts).toHaveLength(1);
    expect(out[0]?.parts[0]).toMatchObject({ type: "text" });
    const text = out[0]?.parts[0]?.type === "text" ? out[0].parts[0].text : "";
    expect(text).toContain("What changed?");
    expect(text).toContain("Page HTML snapshot");
    expect(text).toContain("<h1>Brief</h1>");
  });
});

describe("conversationIdFromParts", () => {
  it("reads unbranded data-conversation and the 1.4 alias", () => {
    expect(
      conversationIdFromParts([
        { type: CONVERSATION_PART_TYPE, data: { conversationId: "conv_1" } },
      ]),
    ).toBe("conv_1");
    expect(
      conversationIdFromParts([
        { type: "data-externalConversation", data: { conversationId: "legacy" } },
      ]),
    ).toBe("legacy");
  });
});

describe("writeStandardActivity toolResult", () => {
  it("emits output.result so the row completes with a JSON Result pane", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "tenanta__list_connections",
        toolName: "tenanta__list_connections",
      },
      {
        operation: "execute_tool",
        status: "completed",
        label: "tenanta__list_connections",
        toolName: "tenanta__list_connections",
        toolResult: { connections: [{ name: "a", id: "1" }] },
      },
    ]);
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    // Completion arrives with the result mid-stream — exactly one output,
    // carrying the result (the finish backstop must not emit a second).
    expect(outputs).toHaveLength(1);
    expect(outputs[0]?.output).toMatchObject({
      result: { connections: [{ name: "a", id: "1" }] },
    });
  });
});

describe("finishStandardActivity", () => {
  it("settles orphaned started rows as failed, not completed, on a clean end", () => {
    const chunks: Record<string, unknown>[] = [];
    const writer = {
      write: (c: Record<string, unknown>) => chunks.push(c),
    };
    const ctx = createActivityWriteContext();
    writeStandardActivity(
      writer as Parameters<typeof writeStandardActivity>[0],
      {
        operation: "execute_tool",
        status: "started",
        label: "azure_ai_search",
        toolName: "azure_ai_search",
        query: "Bob",
      },
      ctx,
    );
    finishStandardActivity(writer as Parameters<typeof finishStandardActivity>[0], ctx);
    const start = chunks.find((c) => c.type === "tool-input-start");
    const err = chunks.find((c) => c.type === "tool-output-error");
    expect(err).toBeDefined();
    expect(err?.toolCallId).toBe(start?.toolCallId);
    expect(typeof err?.errorText).toBe("string");
    // The fake success — an orphan reported as completed — must be gone.
    expect(chunks.some((c) => c.type === "tool-output-available")).toBe(false);
  });
});

describe("callId row correlation", () => {
  it("settles an output span into the row its call opened, by call id", () => {
    const chunks = collect([
      {
        operation: "execute_tool",
        status: "started",
        label: "azure_ai_search",
        toolName: "azure_ai_search",
        callId: "call_abc",
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "azure_ai_search",
        callId: "call_abc",
        documents: [{ title: "A", path: "a.md" }],
      },
    ]);
    const starts = chunks.filter((c) => c.type === "tool-input-start");
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    // One row total: the output lands on the started row, no second row.
    expect(starts).toHaveLength(1);
    expect(outputs).toHaveLength(1);
    expect(outputs[0]?.toolCallId).toBe(starts[0]?.toolCallId);
    expect(outputs[0]?.output).toMatchObject({
      documents: [{ title: "A", path: "a.md" }],
    });
  });
});

describe("a settled row stays addressable by call id", () => {
  const started: ActivitySpan = {
    operation: "execute_tool",
    status: "started",
    label: "file_search",
    toolName: "file_search",
  };
  const completed: ActivitySpan = { ...started, status: "completed", callId: "fs_1" };
  const lateSources: ActivitySpan = {
    operation: "retrieve",
    status: "completed",
    label: "Sources",
    toolName: "file_search",
    callId: "fs_1",
    documents: [{ title: "A", path: "a.md" }],
  };

  it("lets a later span update a row the id first arrived on at completion", () => {
    // The start carried no id; the completion did. Without remembering that,
    // a citation arriving after the answer opened a second row.
    const chunks = collect([started, completed, lateSources]);
    const starts = chunks.filter((c) => c.type === "tool-input-start");
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    expect(starts).toHaveLength(1);
    expect(outputs.map((c) => c.toolCallId)).toEqual([starts[0]?.toolCallId, starts[0]?.toolCallId]);
    expect(outputs[1]?.output).toMatchObject({ documents: [{ title: "A", path: "a.md" }] });
  });

  it("keeps the duration measured at completion when a late update lands", () => {
    const now = vi.spyOn(Date, "now");
    try {
      now.mockReturnValueOnce(1_000); // row start
      now.mockReturnValueOnce(1_250); // completion
      now.mockReturnValue(9_000); // late citation, after the answer streamed
      const chunks = collect([started, completed, lateSources]);
      const durations = chunks
        .filter((c) => c.type === "tool-output-available")
        .map((c) => (c.output as { durationMs?: number }).durationMs);
      expect(durations).toEqual([250, 250]);
    } finally {
      now.mockRestore();
    }
  });
});

describe("later outputs for one row keep its documents", () => {
  const search = (toolName: string, callId: string): ActivitySpan[] => [
    { operation: "execute_tool", status: "started", label: toolName, toolName, callId },
  ];
  const sources = (toolName: string, callId: string, ...paths: string[]): ActivitySpan => ({
    operation: "retrieve",
    status: "completed",
    label: "Sources",
    toolName,
    callId,
    documents: paths.map((path) => ({ title: path, path })),
  });
  const lastOutput = (chunks: Record<string, unknown>[]) =>
    chunks.filter((c) => c.type === "tool-output-available").at(-1)?.output as {
      documents?: Array<{ path: string }>;
      hitCount?: number;
    };

  it("appends a second citation set to the row instead of replacing the first", () => {
    const chunks = collect([
      ...search("file_search", "fs_1"),
      sources("file_search", "fs_1", "a.md"),
      sources("file_search", "fs_1", "b.md"),
    ]);
    expect(lastOutput(chunks).documents?.map((d) => d.path)).toEqual(["a.md", "b.md"]);
    expect(lastOutput(chunks).hitCount).toBe(2);
  });

  it("keeps documents attached before the completion when the completion lands", () => {
    const chunks = collect([
      ...search("file_search", "fs_1"),
      sources("file_search", "fs_1", "a.md"),
      { operation: "execute_tool", status: "completed", label: "file_search", toolName: "file_search", callId: "fs_1" },
    ]);
    expect(chunks.filter((c) => c.type === "tool-input-start")).toHaveLength(1);
    expect(lastOutput(chunks).documents?.map((d) => d.path)).toEqual(["a.md"]);
  });

  const batch = (from: number) =>
    Array.from({ length: MAX_DOCUMENTS }, (_, i) => `doc-${from + i}.md`);

  it("bounds a native file_search row to the document cap across updates and keeps the total", () => {
    const chunks = collect([
      ...search("file_search", "c_1"),
      sources("file_search", "c_1", ...batch(0)),
      sources("file_search", "c_1", ...batch(MAX_DOCUMENTS)),
    ]);
    const out = lastOutput(chunks);
    expect(out.documents?.length).toBeLessThanOrEqual(MAX_DOCUMENTS);
    expect(out.hitCount).toBe(MAX_DOCUMENTS * 2);
  });

  it("counts distinct documents on a native row: replaying a batch adds nothing", () => {
    const chunks = collect([
      ...search("file_search", "c_1"),
      sources("file_search", "c_1", ...batch(0)),
      sources("file_search", "c_1", ...batch(MAX_DOCUMENTS)),
      sources("file_search", "c_1", ...batch(MAX_DOCUMENTS)),
      sources("file_search", "c_1", ...batch(0)),
    ]);
    expect(lastOutput(chunks).hitCount).toBe(MAX_DOCUMENTS * 2);
  });

  it("keeps a native row's labels-only hit count when an empty output follows", () => {
    const labelsOnly: ActivitySpan = {
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      toolName: "file_search",
      callId: "fs_1",
      documentsWithheld: true,
      hitCount: 20,
    };
    const empty: ActivitySpan = { ...labelsOnly, documentsWithheld: undefined, hitCount: undefined };
    const chunks = collect([...search("file_search", "fs_1"), labelsOnly, empty]);
    expect(lastOutput(chunks).hitCount).toBe(20);
  });

  describe("non-native rows keep the pre-existing replace semantics", () => {
    it("shows an azure_ai_search row's latest output only", () => {
      const chunks = collect([
        ...search("azure_ai_search", "az_1"),
        sources("azure_ai_search", "az_1", ...batch(0)),
        sources("azure_ai_search", "az_1", ...batch(MAX_DOCUMENTS)),
      ]);
      const out = lastOutput(chunks);
      expect(out.documents?.map((d) => d.path)).toEqual(batch(MAX_DOCUMENTS));
      expect(out.hitCount).toBe(MAX_DOCUMENTS);
    });

    it("lets an empty azure_ai_search output reset the count, as before", () => {
      const empty: ActivitySpan = {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "azure_ai_search",
        callId: "az_1",
      };
      const chunks = collect([
        ...search("azure_ai_search", "az_1"),
        { ...sources("azure_ai_search", "az_1", "a.md"), hitCount: 7 },
        empty,
      ]);
      expect(lastOutput(chunks).hitCount).toBe(0);
    });

    it("does not re-attach documents to an azure_ai_search completion", () => {
      const chunks = collect([
        ...search("azure_ai_search", "az_1"),
        sources("azure_ai_search", "az_1", "a.md"),
        { operation: "execute_tool", status: "completed", label: "x", toolName: "azure_ai_search", callId: "az_1" },
      ]);
      expect(lastOutput(chunks).documents).toBeUndefined();
    });
  });

  it("keeps the earlier hit count when a later output for the call has no documents", () => {
    const first: ActivitySpan = { ...sources("file_search", "fs_1", "a.md"), hitCount: 7 };
    const empty: ActivitySpan = {
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      toolName: "file_search",
      callId: "fs_1",
    };
    const chunks = collect([...search("file_search", "fs_1"), first, empty]);
    expect(lastOutput(chunks).hitCount).toBe(7);
    expect(lastOutput(chunks).documents?.map((d) => d.path)).toEqual(["a.md"]);
  });

  it("keeps azure_ai_search's duration measured at its output, not frozen at the call", () => {
    const now = vi.spyOn(Date, "now");
    try {
      now.mockReturnValueOnce(1_000); // row start
      now.mockReturnValueOnce(1_100); // call completion
      now.mockReturnValue(2_500); // output item
      const chunks = collect([
        ...search("azure_ai_search", "az_1"),
        { operation: "execute_tool", status: "completed", label: "azure_ai_search", toolName: "azure_ai_search", callId: "az_1" },
        sources("azure_ai_search", "az_1", "a.md"),
      ]);
      const durations = chunks
        .filter((c) => c.type === "tool-output-available")
        .map((c) => (c.output as { durationMs?: number }).durationMs);
      expect(durations).toEqual([100, 1500]);
    } finally {
      now.mockRestore();
    }
  });
});

describe("writeStandardActivity sources (tenantb digisearch + digivault_get_note)", () => {
  it("writes each retrieved source once across repeated retrieve spans", () => {
    const docs = [
      { title: "Cloud Portal > 2.2 Activating a new account", path: "cloud-portal.md#2.2" },
      { title: "tenantb HelpCenter", path: "https://help.example.com/index.php" },
    ];
    const chunks = collect([
      { operation: "retrieve", status: "completed", label: "digisearch", toolName: "digisearch", documents: docs },
      { operation: "retrieve", status: "completed", label: "digivault_get_note", toolName: "digivault_get_note", documents: docs },
      { operation: "retrieve", status: "completed", label: "digisearch", toolName: "digisearch", documents: docs },
    ] as ActivitySpan[]);
    const sources = chunks.filter((c) => c.type === "source-url" || c.type === "source-document");
    expect(sources).toHaveLength(2);
    // The tool results still carry their documents for the tool block.
    const outputs = chunks.filter((c) => c.type === "tool-output-available");
    expect(outputs).toHaveLength(3);
  });
});

describe("writeStandardActivity source identity (REF-4591)", () => {
  it("writes two documents that only share a title", () => {
    // The source gave no usable path for either document, so the path is the
    // title — the shape in which the two documents used to collapse.
    const chunks = collect([
      {
        operation: "retrieve",
        status: "completed",
        label: "digisearch",
        toolName: "digisearch",
        documents: [
          { title: "Shared title", path: "Shared title", docId: "doc-0000000000000001" },
          { title: "Shared title", path: "Shared title", docId: "doc-0000000000000002" },
        ],
      },
    ] as ActivitySpan[]);
    const sources = chunks.filter(
      (c) => c.type === "source-url" || c.type === "source-document"
    );
    expect(sources).toHaveLength(2);
  });

  it("writes two documents that share a title and sit at different paths", () => {
    const chunks = collect([
      {
        operation: "retrieve",
        status: "completed",
        label: "digisearch",
        toolName: "digisearch",
        documents: [
          { title: "Shared title", path: "docs/one.md" },
          { title: "Shared title", path: "docs/two.md" },
        ],
      },
    ] as ActivitySpan[]);
    const sources = chunks.filter(
      (c) => c.type === "source-url" || c.type === "source-document"
    );
    expect(sources).toHaveLength(2);
    expect(sources.map((s) => (s as { filename?: string }).filename)).toEqual([
      "docs/one.md",
      "docs/two.md",
    ]);
  });

  it("writes one document that surfaces as a web URL and as a vault path once", () => {
    const chunks = collect([
      {
        operation: "retrieve",
        status: "completed",
        label: "digisearch",
        toolName: "digisearch",
        documents: [
          { title: "Auth doc", path: "https://example.com/auth", docId: "doc-0000000000000001" },
        ],
      },
      {
        operation: "retrieve",
        status: "completed",
        label: "digivault_get_note",
        toolName: "digivault_get_note",
        documents: [{ title: "Auth doc", path: "vault/auth.md", docId: "doc-0000000000000001" }],
      },
    ] as ActivitySpan[]);
    const sources = chunks.filter(
      (c) => c.type === "source-url" || c.type === "source-document"
    );
    expect(sources).toHaveLength(1);
    expect(sources[0]?.type).toBe("source-url");
  });
});
