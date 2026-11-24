import { describe, it, expect } from "vitest";
import type { UIMessage } from "ai";
import {
  sanitizeActivitySpan,
  applyActivityDetail,
  toDigiChatActivity,
  messageActivities,
  ACTIVITY_PART_TYPE,
  MAX_LABEL_CHARS,
  MAX_DOCUMENTS,
  MAX_SNIPPET_CHARS,
  MAX_BRIEF_THEMES,
  MAX_BRIEF_QUESTIONS,
  standardPartsToSpans,
  type ActivitySpan,
} from "./chat-activity";
import type { DigiChatActivity } from "@digithings-ai/ui/digichat-ui";

const span = (extra: Record<string, unknown> = {}): Record<string, unknown> => ({
  operation: "execute_tool",
  status: "started",
  label: "Searching knowledge base…",
  ...extra,
});

describe("sanitizeActivitySpan", () => {
  it("keeps every declared field", () => {
    expect(
      sanitizeActivitySpan(
        span({
          status: "completed",
          operation: "retrieve",
          toolName: "file_search",
          query: "auth",
          documents: [{ title: "Auth", path: "https://x/auth" }],
          reasoningDelta: "thinking",
        })
      )
    ).toEqual({
      operation: "retrieve",
      status: "completed",
      label: "Searching knowledge base…",
      toolName: "file_search",
      query: "auth",
      documents: [{ title: "Auth", path: "https://x/auth" }],
      reasoningDelta: "thinking",
    });
  });

  // The disclosure boundary: this type IS the allowlist, so anything a provider
  // did not mean to publish must not survive projection onto the public embed.
  it("drops undeclared keys rather than passing them through", () => {
    const out = sanitizeActivitySpan(
      span({
        projectEndpoint: "https://internal.foundry.azure.com",
        "gen_ai.request.model": "gpt-4o",
        prompt: "the user's private question",
        upstreamError: "Traceback (most recent call last)…",
      })
    );
    expect(out).not.toBeNull();
    expect(Object.keys(out!).sort()).toEqual(["label", "operation", "status"]);
  });

  it("rejects an unknown operation or status", () => {
    expect(sanitizeActivitySpan(span({ operation: "exfiltrate" }))).toBeNull();
    expect(sanitizeActivitySpan(span({ status: "maybe" }))).toBeNull();
  });

  it("rejects non-object input", () => {
    expect(sanitizeActivitySpan(null)).toBeNull();
    expect(sanitizeActivitySpan("started")).toBeNull();
    expect(sanitizeActivitySpan([span()])).toBeNull();
  });

  it("truncates an over-long label and caps the document list", () => {
    const out = sanitizeActivitySpan(
      span({
        label: "x".repeat(MAX_LABEL_CHARS + 50),
        documents: Array.from({ length: MAX_DOCUMENTS + 5 }, (_, i) => ({
          title: `t${i}`,
          path: `p${i}`,
        })),
      })
    );
    expect(out!.label).toHaveLength(MAX_LABEL_CHARS);
    expect(out!.documents).toHaveLength(MAX_DOCUMENTS);
  });

  it("drops malformed documents without dropping the span", () => {
    const out = sanitizeActivitySpan(
      span({ documents: [{ title: "ok", path: "p" }, { title: 42 }, null, "nope"] })
    );
    expect(out!.documents).toEqual([{ title: "ok", path: "p" }]);
  });

  it("omits documents entirely when none survive", () => {
    const out = sanitizeActivitySpan(span({ documents: [null, "nope"] }));
    expect(out).not.toBeNull();
    expect("documents" in out!).toBe(false);
  });

  // documentsWithheld is a derived boolean applyActivityDetail sets, not
  // upstream data — but it still has to round-trip once the client re-parses
  // the span off the wire, so the allowlist must carry it.
  it("keeps documentsWithheld when true but drops it when absent or false", () => {
    expect(sanitizeActivitySpan(span({ documentsWithheld: true }))?.documentsWithheld).toBe(true);
    expect(sanitizeActivitySpan(span({ documentsWithheld: false }))).not.toHaveProperty(
      "documentsWithheld"
    );
    expect(sanitizeActivitySpan(span({ documentsWithheld: "true" }))).not.toHaveProperty(
      "documentsWithheld"
    );
  });
});

describe("applyActivityDetail", () => {
  const full: ActivitySpan = {
    operation: "retrieve",
    status: "completed",
    label: "Sources",
    toolName: "file_search",
    query: "auth",
    documents: [{ title: "Auth", path: "https://x/auth" }],
    reasoningDelta: "thinking",
  };

  it("emits nothing at all when detail is off", () => {
    expect(applyActivityDetail(full, "off")).toBeNull();
  });

  // Server-side gate: "labels" tenants must never receive documents over the
  // wire. This is not CSS hiding.
  it("strips documents and reasoning at labels", () => {
    const out = applyActivityDetail(full, "labels")!;
    expect(out.documents).toBeUndefined();
    expect(out.reasoningDelta).toBeUndefined();
    expect(out.label).toBe("Sources");
    expect(out.query).toBe("auth");
    expect(out.hitCount).toBe(1);
  });

  // The signal the projector needs to tell "results withheld" apart from
  // "genuinely no results" (see toDigiChatActivity below).
  it("flags documentsWithheld at labels only when real documents were stripped", () => {
    expect(applyActivityDetail(full, "labels")!.documentsWithheld).toBe(true);
    const noDocs: ActivitySpan = { ...full, documents: undefined };
    expect(applyActivityDetail(noDocs, "labels")!.documentsWithheld).toBeUndefined();
    const emptyDocs: ActivitySpan = { ...full, documents: [] };
    expect(applyActivityDetail(emptyDocs, "labels")!.documentsWithheld).toBeUndefined();
  });

  it("passes everything through at full", () => {
    expect(applyActivityDetail(full, "full")).toEqual(full);
  });

  // Full detail must stay byte-for-byte unaffected by the new flag's plumbing.
  it("never sets documentsWithheld at full", () => {
    expect(applyActivityDetail(full, "full")!.documentsWithheld).toBeUndefined();
  });
});

const started = (toolName: string, query?: string): ActivitySpan => ({
  operation: "execute_tool",
  toolName,
  status: "started",
  label: "Searching knowledge base…",
  ...(query ? { query } : {}),
});

const finished = (toolName: string, query: string): ActivitySpan => ({
  operation: "execute_tool",
  toolName,
  query,
  status: "completed",
  label: `Searched for: "${query}"`,
});

const retrieved = (
  toolName: string,
  query: string,
  docs: { title: string; path: string }[]
): ActivitySpan => ({
  operation: "retrieve",
  toolName,
  query,
  status: "completed",
  label: "Sources",
  documents: docs,
});

describe("toDigiChatActivity", () => {
  it("returns no rows for no spans", () => {
    expect(toDigiChatActivity([])).toEqual([]);
  });

  // The Foundry shape: three spans across two events collapse to one result row.
  it("merges the search and its citations into a single tool_result", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      retrieved("file_search", "auth", [{ title: "Auth", path: "https://x/auth" }]),
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "file_search",
        query: "auth",
        hits: [{ title: "Auth", path: "https://x/auth" }],
        count: 1,
      },
    ]);
  });

  // CodeRabbit finding (#2327 review): merging two hitCount-only retrieve spans
  // (both with empty `hits`, e.g. digivault_get_note rounds whose citations
  // don't carry structured hits) unconditionally set count: mergedHits.length,
  // silently dropping a genuinely positive count to 0 — the exact "no hits"
  // misreport the surrounding documentsWithheld logic exists to prevent.
  it("keeps a positive hitCount-derived count when merging two hits-less retrieve spans", () => {
    const withHitCount = (toolName: string, query: string, hitCount: number): ActivitySpan => ({
      operation: "retrieve",
      toolName,
      query,
      status: "completed",
      label: "Sources",
      hitCount,
    });
    const rows = toDigiChatActivity([
      withHitCount("digivault_get_note", "clients/x/p001", 1),
      withHitCount("digivault_get_note", "clients/x/p001", 1),
    ]);
    expect(rows).toEqual([
      { kind: "tool_result", name: "digivault_get_note", query: "clients/x/p001", hits: [], count: 1 },
    ]);
  });

  it("still prefers mergedHits.length over hitCount once real hits are present", () => {
    const rows = toDigiChatActivity([
      retrieved("digivault_search_notes", "q", [{ title: "A", path: "a" }]),
      retrieved("digivault_search_notes", "q", [{ title: "B", path: "b" }]),
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "digivault_search_notes",
        query: "q",
        hits: [
          { title: "A", path: "a" },
          { title: "B", path: "b" },
        ],
        count: 2,
      },
    ]);
  });

  it("renders an in-flight search as a tool_call", () => {
    expect(toDigiChatActivity([started("file_search")])).toEqual([
      { kind: "tool_call", name: "file_search", query: "" },
    ]);
  });

  it("renders a completed search with no citations as a no-hits result", () => {
    expect(toDigiChatActivity([started("file_search"), finished("file_search", "auth")])).toEqual([
      { kind: "tool_result", name: "file_search", query: "auth", hits: [], count: 0 },
    ]);
  });

  // digisearch/digivault (via digigraph) never emit a preceding execute_tool
  // started/completed pair — a zero-hit search reaches here as a single
  // completed `retrieve` span with no `documents` field (see
  // mapDigisearchRagSources/mapDigivaultSearchNotes). It must render the same
  // honest "no hits" result as the settle-pass case above, distinct from both
  // a real hit (has documents) and the tool never running (no span at all).
  it("renders a lone zero-hit retrieve span (no preceding execute_tool) as a no-hits result", () => {
    expect(
      toDigiChatActivity([
        { operation: "retrieve", toolName: "digisearch", query: "jwt", status: "completed", label: "Sources" },
      ])
    ).toEqual([{ kind: "tool_result", name: "digisearch", query: "jwt", hits: [], count: 0 }]);
  });

  it("keeps a completed search as a running tool_call until the turn settles", () => {
    expect(
      toDigiChatActivity([started("file_search"), finished("file_search", "auth")], {
        settle: false,
      }),
    ).toEqual([{ kind: "tool_call", name: "file_search", query: "auth" }]);
  });

  it("still settles a failed search mid-stream", () => {
    expect(
      toDigiChatActivity(
        [
          started("file_search"),
          { ...finished("file_search", "auth"), status: "failed" },
        ],
        { settle: false },
      ),
    ).toEqual([
      {
        kind: "status",
        message: 'Search for "auth" failed.',
        outcome: { name: "file_search", query: "auth", state: "failed" },
      },
    ]);
  });

  it("keeps two different queries as separate rows", () => {
    const rows = toDigiChatActivity([
      finished("file_search", "auth"),
      retrieved("file_search", "auth", [{ title: "A", path: "a" }]),
      finished("file_search", "billing"),
      retrieved("file_search", "billing", [{ title: "B", path: "b" }]),
    ]);
    expect(rows).toHaveLength(2);
    expect(rows.map((r) => (r.kind === "tool_result" ? r.query : null))).toEqual([
      "auth",
      "billing",
    ]);
  });

  it("collapses repeated chat traces by label and ORs their done flag", () => {
    const trace = (label: string, status: ActivitySpan["status"]): ActivitySpan => ({
      operation: "chat",
      status,
      label,
    });
    expect(
      toDigiChatActivity([trace("Planning", "started"), trace("Planning", "completed")])
    ).toEqual([{ kind: "trace", label: "Planning", done: true }]);
  });

  it("accumulates consecutive reasoning deltas into one block", () => {
    const reason = (text: string): ActivitySpan => ({
      operation: "chat",
      status: "started",
      label: "reasoning",
      reasoningDelta: text,
    });
    expect(toDigiChatActivity([reason("one "), reason("two")])).toEqual([
      { kind: "reasoning", text: "one two" },
    ]);
  });

  it("keeps reasoning phases in order around tool rounds", () => {
    const reason = (text: string): ActivitySpan => ({
      operation: "chat",
      status: "started",
      label: "reasoning",
      reasoningDelta: text,
    });
    expect(
      toDigiChatActivity([
        reason("first "),
        reason("burst"),
        {
          operation: "execute_tool",
          status: "started",
          label: "digisearch",
          toolName: "digisearch",
          query: "jwt",
        },
        {
          operation: "retrieve",
          status: "completed",
          label: "Sources",
          toolName: "digisearch",
          query: "jwt",
          documents: [{ title: "A", path: "a.md" }],
        },
        reason("second burst"),
      ]),
    ).toEqual([
      { kind: "reasoning", text: "first burst" },
      {
        kind: "tool_result",
        name: "digisearch",
        query: "jwt",
        hits: [{ title: "A", path: "a.md" }],
        count: 1,
      },
      { kind: "reasoning", text: "second burst" },
    ]);
  });

  // "failed" is terminal: the row must settle, not spin forever.
  it("settles a failed step rather than leaving it pending", () => {
    expect(
      toDigiChatActivity([{ operation: "chat", status: "failed", label: "Planning" }])
    ).toEqual([{ kind: "trace", label: "Planning", done: true }]);
  });

  // A failed search is neither "still running" nor "ran and found nothing" —
  // rendering it as a zero-count tool_result (the no-hits case) would tell the
  // user the search completed successfully. Regression: this exact case used
  // to fall through to the no-hits branch because "completed" and "failed"
  // were tracked identically.
  it("renders a failed search as an honest failure, not a fabricated no-hits result", () => {
    expect(
      toDigiChatActivity([
        started("file_search"),
        { ...finished("file_search", "auth"), status: "failed" },
      ])
    ).toEqual([
      {
        kind: "status",
        message: 'Search for "auth" failed.',
        outcome: { name: "file_search", query: "auth", state: "failed" },
      },
    ]);
  });

  it("renders a failed search with no known query using a generic message", () => {
    expect(
      toDigiChatActivity([{ operation: "execute_tool", toolName: "file_search", status: "failed", label: "x" }])
    ).toEqual([
      { kind: "status", message: "Search failed.", outcome: { name: "file_search", state: "failed" } },
    ]);
  });

  // Regression (#2330): a failed retrieve with hitCount set (error count
  // mistakenly reused as hit_count) must not render as N successful hits.
  it("renders a failed retrieve span as a failure, never as hitCount successes", () => {
    expect(
      toDigiChatActivity([
        {
          operation: "retrieve",
          status: "failed",
          label: "digivault errors (2)",
          toolName: "digivault_search_notes",
          query: "batch",
          hitCount: 2,
        },
      ]),
    ).toEqual([
      {
        kind: "status",
        message: 'Search for "batch" failed.',
        outcome: { name: "digivault_search_notes", query: "batch", state: "failed" },
      },
    ]);
  });

  it("still uses positive hitCount on a completed retrieve when documents mapped empty", () => {
    expect(
      toDigiChatActivity([
        {
          operation: "retrieve",
          status: "completed",
          label: "Sources",
          toolName: "digisearch",
          query: "jwt",
          hitCount: 3,
        },
      ]),
    ).toEqual([{ kind: "tool_result", name: "digisearch", query: "jwt", hits: [], count: 3 }]);
  });

  it("renders citations with no preceding search step using an empty query", () => {
    expect(
      toDigiChatActivity([
        { operation: "retrieve", status: "completed", label: "Sources", documents: [{ title: "A", path: "a" }] },
      ])
    ).toEqual([{ kind: "tool_result", name: "search", query: "", hits: [{ title: "A", path: "a" }], count: 1 }]);
  });

  // Regression: a repeated search for the same (toolName, query) must collapse
  // onto its one existing row, not leave a second "started" placeholder behind
  // once the blank-key slot it opened in is later reused by a fresh call.
  it("does not leave a phantom tool_call row when the same search runs twice in a row", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      started("file_search"),
      finished("file_search", "auth"),
      retrieved("file_search", "auth", [{ title: "Auth", path: "https://x/auth" }]),
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "file_search",
        query: "auth",
        hits: [{ title: "Auth", path: "https://x/auth" }],
        count: 1,
      },
    ]);
  });

  // Guard against an over-eager fix: two genuinely different queries, each
  // announced by its own "started" span, must still stay two separate rows.
  it("keeps two different queries separate even when each is preceded by its own started span", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      retrieved("file_search", "auth", [{ title: "A", path: "a" }]),
      started("file_search"),
      finished("file_search", "billing"),
      retrieved("file_search", "billing", [{ title: "B", path: "b" }]),
    ]);
    expect(rows).toHaveLength(2);
    expect(rows.map((r) => (r.kind === "tool_result" ? r.query : null))).toEqual([
      "auth",
      "billing",
    ]);
  });

  // Regression: a `retrieve` span following a `started` span with no
  // intervening execute_tool completion — exactly the shape
  // adapters/foundry/stream.test.ts's own `searchEvents` fixture produces (Foundry
  // citations arrive straight off the message, with no file_search_call
  // output_item.done in between) — must resolve the pending placeholder
  // rather than leave it as an orphaned, never-settling tool_call row.
  it("resolves a still-open started row directly from retrieve when no execute_tool completion arrives", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      {
        operation: "retrieve",
        toolName: "file_search",
        status: "completed",
        label: "Sources",
        documents: [{ title: "Auth", path: "https://x/auth" }],
      },
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "file_search",
        query: "",
        hits: [{ title: "Auth", path: "https://x/auth" }],
        count: 1,
      },
    ]);
  });
});

// The REF-100 no-invent guard, BFF half (leaf 2a).
//
// The projector has exactly one lever for "a search ran and found nothing":
// a tool_result with count === 0, which the shared UI renders as the literal
// string `no hits` (packages/ui/.../activity-view.ts, outcomeMeta). That is
// an authoritative negative claim — it asserts that a retrieval happened and
// came back empty.
//
// It must therefore only ever be emitted when a retrieval actually ran. The
// trailing pass today reaches it from any completed execute_tool span whose
// result the projector cannot count, and that is not the same thing: an MCP
// call that returned a payload the BFF does not recognise is a completed tool
// call, not an empty search. Today such a row renders as "no hits", which is
// a fabricated negative claim in the client-visible transcript — the same
// failure class as the DCE-150 incident, one layer down.
describe("toDigiChatActivity — a negative claim requires a retrieval", () => {
  /** Every row that reads to the user as "searched, found nothing". */
  function zeroHitRows(rows: DigiChatActivity[]): DigiChatActivity[] {
    return rows.filter((r) => r.kind === "tool_result" && r.count === 0);
  }

  it("does not claim no hits for a completed tool whose result is not a counted retrieval", () => {
    // The MCP shape: a completed dynamic-tool part whose output carries no
    // `documents`, no `documentsWithheld` and no `hitCount`. standardPartsToSpans
    // projects it as a single completed execute_tool span, and the trailing
    // pass currently rewrites that into a zero-hit tool_result.
    const spans = standardPartsToSpans([
      {
        type: "dynamic-tool",
        toolCallId: "t1",
        toolName: "tenanta__list_connections",
        state: "output-available",
        input: {},
        output: { result: { connections: [] } },
      },
    ] as unknown as UIMessage["parts"]);

    expect(spans).toHaveLength(1);
    expect(zeroHitRows(toDigiChatActivity(spans))).toEqual([]);
  });

  it("does not claim no hits for a completed tool that returned an uncounted payload", () => {
    // Same shape with a query: the user asked something, a tool ran and
    // returned, and the result was not countable. "no hits" would assert the
    // retrieval came back empty, which nothing here establishes.
    const spans = standardPartsToSpans([
      {
        type: "dynamic-tool",
        toolCallId: "t1",
        toolName: "tenanta_search",
        state: "output-available",
        input: { query: "acme" },
        output: { result: { rows: 3 } },
      },
    ] as unknown as UIMessage["parts"]);

    expect(zeroHitRows(toDigiChatActivity(spans))).toEqual([]);
  });

  it("holds for a payload shape nobody has listed, not just the ones we probed", () => {
    // The property, pinned generally rather than as a shape list. The payloads
    // reach the projector as raw `toolResult` spans — standardPartsToSpans
    // projects a settled tool part without its output, so going through the
    // parts path here would test the projection, not the guard, and every
    // payload would collapse to the same span. `records` carries a real hit in
    // a shape we cannot read: the sharpest case, because "no hits" there
    // contradicts the payload in front of us.
    const payloads: unknown[] = [
      { connections: [] },
      { rows: 3 },
      { records: [{ id: "x" }] },
      { some_future_mcp_shape: { nested: true } },
    ];

    for (const toolResult of payloads) {
      const rows = toDigiChatActivity([
        {
          operation: "execute_tool",
          toolName: "some_mcp_tool",
          query: "acme",
          status: "completed",
          label: "Searched for: \"acme\"",
          toolResult,
        },
      ]);

      expect(zeroHitRows(rows), JSON.stringify(toolResult)).toEqual([]);
      expect(rows.some((r) => "count" in r), JSON.stringify(toolResult)).toBe(false);
      expect(
        rows.find((r) => r.kind === "status"),
        JSON.stringify(toolResult)
      ).toMatchObject({ outcome: { name: "some_mcp_tool", query: "acme", state: "unreadable" } });
    }
  });

  it("says an unreadable result is unreadable for any tool, not only MCP ones", () => {
    // One of our own search tools, but it came back with something we cannot
    // count. `count: 0` here would contradict the payload that exists, so the
    // payload — not the tool's name — is what makes this an unknown. Without
    // this, a name-only guard reads as: ours means empty, and the two halves of
    // the rule would be silently conflated.
    const rows = toDigiChatActivity([
      {
        operation: "execute_tool",
        toolName: "digisearch",
        query: "auth",
        status: "completed",
        label: 'Searched for: "auth"',
        toolResult: { chunks: [] },
      },
    ]);

    expect(zeroHitRows(rows)).toEqual([]);
    expect(rows.some((r) => "count" in r)).toBe(false);
    expect(rows.find((r) => r.kind === "status")).toMatchObject({
      outcome: { name: "digisearch", query: "auth", state: "unreadable" },
    });
  });

  it("still claims no hits for a settled search tool that produced no retrieve span", () => {
    // The one legitimate zero, on the path the embed actually uses:
    // standardPartsToSpans settles a completed tool part into a single
    // `completed` span with no retrieve span and no toolResult. An empty answer
    // from a tool we know searches is a real answer, so this must keep working —
    // a real empty result and a tool whose output we cannot read are different
    // cases, and collapsing them loses the honest negative the guard depends on.
    const spans = standardPartsToSpans([
      {
        type: "tool-digisearch",
        toolCallId: "t1",
        state: "output-available",
        input: { query: "auth" },
        output: { label: 'Searched for: "auth"' },
      },
    ] as unknown as UIMessage["parts"]);

    expect(spans).toHaveLength(1);
    expect(toDigiChatActivity(spans)).toEqual([
      { kind: "tool_result", name: "digisearch", query: "auth", hits: [], count: 0 },
    ]);
  });

  it("does not claim no hits for a settled search tool whose retrieve came back empty", () => {
    // The same path with the retrieve output present but no documents: the
    // retrieve span itself is the evidence a retrieval ran, and `hitCount: 0`
    // from upstream is a real zero.
    const spans = standardPartsToSpans([
      {
        type: "tool-digisearch",
        toolCallId: "t1",
        state: "output-available",
        input: { query: "auth" },
        output: { label: "Sources", documents: [] },
      },
    ] as unknown as UIMessage["parts"]);

    expect(toDigiChatActivity(spans)).toEqual([
      { kind: "tool_result", name: "digisearch", query: "auth", hits: [], count: 0 },
    ]);
  });

  it("does not claim no hits when a recognised tool's payload arrived on the parts path", () => {
    // A tenant MCP tool whose name collides with one of ours, on the path the
    // embed uses. The name alone would license the zero, but a payload came
    // back — "no hits" there contradicts it. Keyed per (name, query): the
    // unrecognised second query below still claims its own honest zero.
    const rows = toDigiChatActivity(
      standardPartsToSpans([
        {
          type: "dynamic-tool",
          toolCallId: "t1",
          toolName: "digisearch",
          state: "output-available",
          input: { query: "auth" },
          output: { result: { chunks: [{ text: "a real hit" }] } },
        },
        {
          type: "dynamic-tool",
          toolCallId: "t2",
          toolName: "digisearch",
          state: "output-available",
          input: { query: "billing" },
          output: { label: 'Searched for: "billing"' },
        },
      ] as unknown as UIMessage["parts"])
    );

    expect(zeroHitRows(rows)).toEqual([{ kind: "tool_result", name: "digisearch", query: "billing", hits: [], count: 0 }]);
    const status = rows.find((r) => r.kind === "status");
    expect(status).toMatchObject({
      outcome: { name: "digisearch", query: "auth", state: "unreadable" },
    });
    // The transcript renders `status` on `message` alone until 2b teaches it to
    // read `outcome`, so two unreadable searches for one tool must not read
    // identically. Pin the query and the tool into the sentence itself.
    expect(status && status.message).toContain("auth");
    expect(status && status.message).toContain("digisearch");
    expect(status && status.message.toLowerCase()).not.toContain("no result");
    expect(status && status.message.toLowerCase()).not.toContain("failed");
  });

  it("leaves a results-withheld note with no outcome key on it at all", () => {
    // The exact-shape assertion above passes even if the withheld branch sets
    // `outcome: undefined`, because toEqual ignores undefined properties — so
    // "there is a test that fails if anything is added there" needs a property
    // check to be true. Absent must mean absent, not present-and-empty: 2b
    // will branch on the key, and a key that exists with no value is a fourth
    // reading of a quiet note.
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      {
        operation: "retrieve",
        toolName: "file_search",
        query: "auth",
        status: "completed",
        label: "Sources",
        documentsWithheld: true,
      },
    ]);

    expect(rows).toHaveLength(1);
    expect(Object.hasOwn(rows[0], "outcome")).toBe(false);
  });

  it("still claims no hits when a search completed and produced no retrieve span", () => {
    // The one legitimate zero: the search provably ran (started + completed)
    // and no retrieve span followed. This must keep working — a real empty
    // result and a tool whose output we cannot read are different cases, and
    // collapsing them would lose the honest negative the guard depends on.
    expect(toDigiChatActivity([started("file_search"), finished("file_search", "auth")])).toEqual([
      { kind: "tool_result", name: "file_search", query: "auth", hits: [], count: 0 },
    ]);
  });

  it("still settles a failed search as a failure, never as a zero-hit row", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      { ...finished("file_search", "auth"), status: "failed" },
    ]);
    expect(zeroHitRows(rows)).toEqual([]);
    expect(rows).toEqual([
      {
        kind: "status",
        message: 'Search for "auth" failed.',
        outcome: { name: "file_search", query: "auth", state: "failed" },
      },
    ]);
  });

  it("says an uncounted result is unreadable rather than empty, and names the tool", () => {
    // The honest unknown. `outcome` is the contract with leaf 2b: it is what
    // lets the transcript render this as a first-class row that claims no
    // count, instead of the renderer having to parse the message prose. The
    // row still carries no `count` anywhere — a count of zero here is the lie.
    const spans = standardPartsToSpans([
      {
        type: "dynamic-tool",
        toolCallId: "t1",
        toolName: "tenanta_search",
        state: "output-available",
        input: { query: "acme" },
        output: { result: { rows: 3 } },
      },
    ] as unknown as UIMessage["parts"]);

    const rows = toDigiChatActivity(spans);
    const status = rows.find((r) => r.kind === "status");
    expect(status).toBeDefined();
    expect(status).toMatchObject({
      outcome: { name: "tenanta_search", query: "acme", state: "unreadable" },
    });
    // Never the words a reader would take as an empty or a failed search.
    expect(status && status.message.toLowerCase()).not.toContain("no results");
    expect(rows.some((r) => "count" in r)).toBe(false);
  });

  it("leaves a results-withheld note carrying no outcome, so it stays a quiet aside", () => {
    // GUARD, and the one the CTO named. "Found results for …" means results
    // EXIST and this tenant's detail level withholds them — the opposite of a
    // negative. If it grew an `outcome`, leaf 2b would promote it into a result
    // row and turn it into "found 0 results", which is the exact misrender the
    // guard exists to remove. A quiet note carries no outcome.
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      {
        operation: "retrieve",
        toolName: "file_search",
        query: "auth",
        status: "completed",
        label: "Sources",
        documentsWithheld: true,
      },
    ]);
    expect(rows).toEqual([{ kind: "status", message: 'Found results for "auth".' }]);
  });

  it("does not produce a zero-hit row while the turn is still open", () => {
    // settle: false means the turn has not settled. A completed call with no
    // retrieve span yet is not yet evidence of an empty result — the retrieve
    // may still arrive — so it must stay a running tool_call.
    expect(
      toDigiChatActivity([started("file_search"), finished("file_search", "auth")], {
        settle: false,
      }),
    ).toEqual([{ kind: "tool_call", name: "file_search", query: "auth" }]);
  });
});

describe("toDigiChatActivity — documentsWithheld (labels detail)", () => {
  // The bug: a `labels` tenant stripped of documents by applyActivityDetail
  // must not have a real search result rendered as the literal "no hits"
  // string the shared UI produces for count === 0.
  it("renders an honest status row instead of a fabricated no-hits result when documents were withheld", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      {
        operation: "retrieve",
        toolName: "file_search",
        query: "auth",
        status: "completed",
        label: "Sources",
        documentsWithheld: true,
      },
    ]);
    expect(rows).toEqual([{ kind: "status", message: 'Found results for "auth".' }]);
    expect(rows).not.toContainEqual(expect.objectContaining({ kind: "tool_result", count: 0 }));
  });

  // A genuinely empty search never produces a retrieve span at all (no
  // provider emits one with zero documents), so it must still fall through
  // to the existing trailing no-hits pass and read sensibly.
  it("still renders a sensible no-hits result for a genuinely empty search", () => {
    const rows = toDigiChatActivity([started("file_search"), finished("file_search", "auth")]);
    expect(rows).toEqual([
      { kind: "tool_result", name: "file_search", query: "auth", hits: [], count: 0 },
    ]);
  });

  it("leaves full detail unchanged: a retrieve span without documentsWithheld renders the real hits and count", () => {
    const rows = toDigiChatActivity([
      started("file_search"),
      finished("file_search", "auth"),
      retrieved("file_search", "auth", [{ title: "Auth", path: "https://x/auth" }]),
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "file_search",
        query: "auth",
        hits: [{ title: "Auth", path: "https://x/auth" }],
        count: 1,
      },
    ]);
  });
});

describe("Phase 2 document fields + brief allowlist", () => {
  it("keeps tier, year, snippet on documents and drops undeclared doc keys", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [
          {
            title: "Auth",
            path: "https://x/auth",
            tier: "peer_reviewed",
            year: 2024,
            snippet: "hello",
            body: "# note body",
            source_id: "leak",
            score: 0.99,
            body_markdown: "# secret",
          },
        ],
      }),
    );
    expect(out!.documents).toEqual([
      {
        title: "Auth",
        path: "https://x/auth",
        tier: "peer_reviewed",
        year: 2024,
        snippet: "hello",
        body: "# note body",
      },
    ]);
    expect(JSON.stringify(out!.documents)).not.toContain("body_markdown");
    expect(JSON.stringify(out!.documents)).not.toContain("source_id");
  });

  it("keeps an opaque document handle and drops a raw document id", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [
          { title: "Auth", path: "https://x/auth", docId: "doc-0123456789abcdef" },
          {
            title: "Other",
            path: "https://x/other",
            docId: "609e63ae-2671-47ad-bf5a-779ff7d8b757",
          },
        ],
      }),
    );
    expect(out!.documents?.[0]?.docId).toBe("doc-0123456789abcdef");
    // A raw source id must never travel in the client facing payload.
    expect(out!.documents?.[1]?.docId).toBeUndefined();
  });

  it("caps snippet length", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [
          {
            title: "T",
            path: "p",
            snippet: "s".repeat(MAX_SNIPPET_CHARS + 40),
          },
        ],
      }),
    );
    expect(out!.documents![0].snippet).toHaveLength(MAX_SNIPPET_CHARS);
  });

  it("marks a capped snippet with a trailing ellipsis, reserving space so the cap doesn't clip it off", () => {
    // #2306-era finding: the note behind this snippet can be 1000s of chars long, and a
    // bare slice with no marker is indistinguishable from a note that just happens to be
    // exactly this short — a user has no way to tell "this is everything" from "this is
    // the first 280 characters of a lot more". Mirrors the backend's own fix for the
    // model-facing payload (digigraph/orchestration/builtin.py's _mark_truncated_excerpts);
    // this is the same problem one layer up, for the human reading the activity panel.
    const full = "x".repeat(MAX_SNIPPET_CHARS + 200);
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [{ title: "T", path: "p", snippet: full }],
      }),
    );
    const snippet = out!.documents![0].snippet!;
    // Exactly MAX_SNIPPET_CHARS total -- the ellipsis is RESERVED space, not appended
    // after the cap, or a naive re-clip anywhere downstream would slice the marker off.
    expect(snippet).toHaveLength(MAX_SNIPPET_CHARS);
    expect(snippet.endsWith("…")).toBe(true);
    expect(snippet.slice(0, -1)).toBe(full.slice(0, MAX_SNIPPET_CHARS - 1));
  });

  it("does not add an ellipsis to a snippet that was never truncated", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [{ title: "T", path: "p", snippet: "A short, complete snippet." }],
      }),
    );
    expect(out!.documents![0].snippet).toBe("A short, complete snippet.");
  });

  it("rejects non-finite year and non-string tier/snippet without dropping the doc", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "retrieve",
        status: "completed",
        documents: [{ title: "T", path: "p", tier: 1, year: "2024", snippet: 9 }],
      }),
    );
    expect(out!.documents).toEqual([{ title: "T", path: "p" }]);
  });

  it("allowlists brief themes/questions and drops undeclared brief keys", () => {
    const out = sanitizeActivitySpan(
      span({
        operation: "chat",
        status: "completed",
        brief: {
          themes: [
            { label: "Auth", summary: "RS256", internal: true },
            ...Array.from({ length: MAX_BRIEF_THEMES + 3 }, (_, i) => ({
              label: `t${i}`,
              summary: `s${i}`,
            })),
          ],
          questions: Array.from({ length: MAX_BRIEF_QUESTIONS + 2 }, (_, i) => `q${i}`),
          model: "gpt",
        },
      }),
    );
    expect(out!.brief!.themes).toHaveLength(MAX_BRIEF_THEMES);
    expect(out!.brief!.questions).toHaveLength(MAX_BRIEF_QUESTIONS);
    expect(Object.keys(out!.brief!).sort()).toEqual(["questions", "themes"]);
    expect(Object.keys(out!.brief!.themes[0]).sort()).toEqual(["label", "summary"]);
  });

  it("strips documents and brief at labels; preserves documentsWithheld honesty", () => {
    const full: ActivitySpan = {
      operation: "retrieve",
      status: "completed",
      label: "Sources",
      documents: [{ title: "A", path: "p", tier: "t", year: 2020, snippet: "x" }],
      brief: { themes: [{ label: "T", summary: "S" }], questions: ["Q"] },
      reasoningDelta: "think",
    };
    const out = applyActivityDetail(full, "labels")!;
    expect(out.documents).toBeUndefined();
    expect(out.brief).toBeUndefined();
    expect(out.reasoningDelta).toBeUndefined();
    expect(out.documentsWithheld).toBe(true);
    expect("briefWithheld" in out).toBe(false);
  });

  it("brief-only span at labels becomes label row without themes", () => {
    const full: ActivitySpan = {
      operation: "chat",
      status: "completed",
      label: "Research brief",
      brief: { themes: [{ label: "T", summary: "S" }] },
    };
    const out = applyActivityDetail(full, "labels")!;
    expect(out).toEqual({
      operation: "chat",
      status: "completed",
      label: "Research brief",
    });
  });
});

describe("toDigiChatActivity — Phase 2 rich hits + brief", () => {
  it("passes tier/year/snippet through tool_result hits", () => {
    const rows = toDigiChatActivity([
      {
        operation: "retrieve",
        status: "completed",
        label: "Sources",
        toolName: "file_search",
        query: "auth",
        documents: [
          {
            title: "Auth",
            path: "p",
            tier: "peer_reviewed",
            year: 2024,
            snippet: "JWT",
          },
        ],
      },
    ]);
    expect(rows).toEqual([
      {
        kind: "tool_result",
        name: "file_search",
        query: "auth",
        hits: [
          {
            title: "Auth",
            path: "p",
            tier: "peer_reviewed",
            year: 2024,
            snippet: "JWT",
          },
        ],
        count: 1,
      },
    ]);
  });

  it("projects brief spans onto kind brief", () => {
    const rows = toDigiChatActivity([
      {
        operation: "chat",
        status: "completed",
        label: "Research brief",
        brief: {
          themes: [{ label: "Auth", summary: "RS256" }],
          questions: ["Which tenant?"],
        },
      },
    ]);
    expect(rows).toEqual([
      {
        kind: "brief",
        themes: [{ label: "Auth", summary: "RS256" }],
        questions: ["Which tenant?"],
      },
    ]);
  });

  it("projects label-only chat (brief stripped) as trace", () => {
    expect(
      toDigiChatActivity([
        { operation: "chat", status: "completed", label: "Research brief" },
      ]),
    ).toEqual([{ kind: "trace", label: "Research brief", done: true }]);
  });
});

it("messageActivities projects activity parts and ignores digigraphTrace", () => {
  const message = {
    id: "a1",
    role: "assistant",
    parts: [
      {
        type: ACTIVITY_PART_TYPE,
        data: {
          operation: "retrieve",
          status: "completed",
          label: "Sources",
          toolName: "rag_sources",
          documents: [{ title: "Auth", path: "doc-1", tier: "t", year: 2024 }],
        },
      },
      {
        type: "data-digigraphTrace",
        data: { type: "rag_sources", payload: { sources: [{ source_id: "should-not-render" }] } },
      },
    ],
  } as unknown as UIMessage;
  const rows = messageActivities(message);
  expect(rows.some((r) => r.kind === "tool_result")).toBe(true);
  expect(JSON.stringify(rows)).not.toContain("should-not-render");
});

it("messageActivities projects 2.0 standard tool/source/data-status parts", () => {
  const message = {
    id: "a2",
    role: "assistant",
    parts: [
      {
        type: "tool-rag_sources",
        toolCallId: "tool-1",
        state: "output-available",
        input: { query: "auth" },
        output: {
          status: "completed",
          query: "auth",
          documents: [{ title: "Auth", path: "doc-1", tier: "t", year: 2024 }],
          hitCount: 1,
        },
      },
      { type: "source-document", sourceId: "s1", mediaType: "text/plain", title: "Auth", filename: "doc-1" },
      { type: "data-status", data: { status: "completed", label: "Research brief", brief: { themes: [{ label: "T", summary: "S" }] } } },
    ],
  } as unknown as UIMessage;
  const rows = messageActivities(message);
  expect(rows.some((r) => r.kind === "tool_result" && r.hits[0]?.title === "Auth")).toBe(true);
  expect(rows.some((r) => r.kind === "brief")).toBe(true);
});

describe("sanitizeActivitySpan toolResult", () => {
  it("keeps a generic MCP result record", () => {
    const out = sanitizeActivitySpan(
      span({
        status: "completed",
        toolName: "tenanta__list_connections",
        toolResult: { connections: [{ name: "a", id: "1" }] },
      }),
    );
    expect(out?.toolResult).toEqual({ connections: [{ name: "a", id: "1" }] });
  });

  it("truncates oversize results to a preview instead of dropping them", () => {
    const out = sanitizeActivitySpan(
      span({
        status: "completed",
        toolName: "tenanta__search",
        toolResult: { hits: Array.from({ length: 50 }, (_, i) => `hit-${i}-` + "x".repeat(280)) },
      }),
    );
    expect(out?.toolResult).toMatchObject({ truncated: true });
    expect(JSON.stringify(out?.toolResult).length).toBeLessThan(13_000);
  });

  it("drops undeclared-shaped results (null, nested blobs)", () => {
    expect(
      sanitizeActivitySpan(span({ status: "completed", toolResult: null }))?.toolResult,
    ).toBeUndefined();
    expect(
      sanitizeActivitySpan(span({ status: "completed", toolResult: { a: { b: { c: { d: 1 } } } } }))?.toolResult,
    ).toBeUndefined();
  });

  it("labels gate keeps toolResult while withholding documents", () => {
    const out = applyActivityDetail(
      {
        operation: "execute_tool",
        status: "completed",
        label: "tenanta__list_connections",
        toolName: "tenanta__list_connections",
        documents: [{ title: "T", path: "P" }],
        toolResult: { count: 2 },
      },
      "labels",
    );
    expect(out?.documentsWithheld).toBe(true);
    expect(out).toMatchObject({ toolResult: { count: 2 } });
  });
});

describe("standardPartsToSpans tool status", () => {
  it("maps an errored tool part to a failed span, not completed", () => {
    const spans = standardPartsToSpans([
      {
        type: "dynamic-tool",
        toolCallId: "t1",
        toolName: "digivault_get_note",
        state: "output-error",
        input: { vault_paths: ["clients/digithings/a.md"] },
        errorText: "Tool did not return a result before the stream ended.",
      },
    ] as unknown as UIMessage["parts"]);
    expect(spans).toContainEqual({
      operation: "execute_tool",
      status: "failed",
      label: "digivault_get_note",
      toolName: "digivault_get_note",
    });
  });

  it("maps a returned tool part to a completed span", () => {
    const spans = standardPartsToSpans([
      {
        type: "dynamic-tool",
        toolCallId: "t1",
        toolName: "tenanta__list_connections",
        state: "output-available",
        input: {},
        output: { result: { connections: [] } },
      },
    ] as unknown as UIMessage["parts"]);
    expect(spans).toContainEqual({
      operation: "execute_tool",
      status: "completed",
      label: "tenanta__list_connections",
      toolName: "tenanta__list_connections",
    });
  });
});
