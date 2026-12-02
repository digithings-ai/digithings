import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "bun:test";
import { parseManifest, type Manifest } from "../../../packages/contract/src/desk-manifest";
import {
  MANIFEST_FAIL_REASON,
  deskFor,
  loadManifest,
  railRows,
  type ManifestFailCategory,
} from "./manifest";

const SRC = dirname(fileURLToPath(import.meta.url));

/** Sentinel that must never appear in a failure reason (M1). */
const SENTINEL = "SENTINEL_PARSER_LEAK_BODY_xyzzy";

function page(
  path: string,
  label: string,
  extra: { status?: "wip" | "soon"; access?: "granted" | "locked"; reason?: string; blocks?: unknown[] } = {},
) {
  return {
    path,
    label,
    access: extra.access ?? "granted",
    ...(extra.status ? { status: extra.status } : {}),
    ...(extra.reason ? { reason: extra.reason } : {}),
    blocks: extra.blocks ?? [],
  };
}

/** Ordered subset used to pin API order, including Traces between Pipeline and Strategies. */
function orderManifest(): Manifest {
  return parseManifest({
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The book.",
        access: "granted",
        pages: [
          page("/brief", "Brief"),
          page("/portfolio", "Portfolio", {
            blocks: [{ id: "performance", route: "/performance", access: "granted" }],
          }),
          page("/pipeline", "Pipeline"),
          page("/observability/traces", "Traces"),
          page("/strategies", "Strategies", { status: "wip" }),
          page("/tools/terminal", "Terminal", { status: "soon" }),
        ],
      },
    ],
  });
}

function expectFail(
  result: Awaited<ReturnType<typeof loadManifest>>,
  category: ManifestFailCategory,
): void {
  expect(result.ok).toBe(false);
  if (result.ok) return;
  expect(result.category).toBe(category);
  expect(result.reason).toBe(MANIFEST_FAIL_REASON[category]);
  expect(result.reason).not.toContain(SENTINEL);
  expect(result.reason).not.toMatch(/at fetch|SyntaxError|manifest:/i);
}

test("the rail follows the manifest order, with Traces between Pipeline and Strategies", () => {
  const rows = railRows(orderManifest(), "baseline").filter((row) => row.kind === "page");
  expect(rows.map((row) => row.path)).toEqual([
    "/brief",
    "/portfolio",
    "/pipeline",
    "/observability/traces",
    "/strategies",
    "/tools/terminal",
  ]);
  const paths = rows.map((row) => row.path);
  expect(paths.indexOf("/observability/traces")).toBe(paths.indexOf("/pipeline") + 1);
  expect(paths.indexOf("/strategies")).toBe(paths.indexOf("/observability/traces") + 1);
  expect(paths).not.toContain("/performance");
});

test("interleaved children stay where the API put them", () => {
  const manifest = parseManifest({
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The book.",
        access: "granted",
        pages: [
          page("/portfolio", "Portfolio"),
          page("/pipeline", "Pipeline"),
          page("/portfolio/holdings", "Holdings"),
        ],
      },
    ],
  });
  const rows = railRows(manifest, "baseline").filter((row) => row.kind === "page");
  expect(rows.map((row) => row.path)).toEqual([
    "/portfolio",
    "/pipeline",
    "/portfolio/holdings",
  ]);
  expect(rows[0]).toMatchObject({ path: "/portfolio", depth: 0, folder: true });
  expect(rows[1]).toMatchObject({ path: "/pipeline", depth: 0, folder: false });
  expect(rows[2]).toMatchObject({ path: "/portfolio/holdings", depth: 1, folder: false });
});

test("deskFor finds a served desk and misses a withheld one", () => {
  const manifest = orderManifest();
  expect(deskFor(manifest, "baseline")?.id).toBe("baseline");
  expect(deskFor(manifest, "fx")).toBeUndefined();
});

test("a locked page stays in the rail with its reason tag", () => {
  const manifest = parseManifest({
    caller: { tier: "free", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The book.",
        access: "granted",
        pages: [
          page("/brief", "Brief"),
          page("/strategies/deploy", "Deploy", {
            status: "wip",
            access: "locked",
            reason: "Requires desk tier",
          }),
        ],
      },
    ],
  });
  const deploy = railRows(manifest, "baseline").find(
    (row) => row.kind === "page" && row.path === "/strategies/deploy",
  );
  expect(deploy).toMatchObject({ kind: "page", path: "/strategies/deploy", tag: "desk", folder: false });
});

test("/fx paths never become rail rows, whatever desk served them", () => {
  const manifest = parseManifest({
    caller: { tier: "studio", groups: [] },
    desks: [
      {
        id: "fx",
        label: "FX",
        blurb: "Rates.",
        access: "granted",
        pages: [
          page("/fx", "FX Hub", { status: "soon" }),
          page("/fx/ideas", "Ideas"),
          page("/brief", "Brief"),
        ],
      },
    ],
  });
  const paths = railRows(manifest, "fx").flatMap((row) => (row.kind === "page" ? [row.path] : []));
  expect(paths).toEqual(["/brief"]);
  expect(paths).not.toContain("/fx");
});

test("folder, depth, and status tags still fold the way the rail paints them", () => {
  const manifest = parseManifest({
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The book.",
        access: "granted",
        pages: [
          page("/strategies", "Strategies", { status: "wip" }),
          page("/strategies/detail", "Detail", { status: "wip" }),
          page("/tools/terminal", "Terminal", { status: "soon" }),
          page("/tools/vela", "Vela", { status: "soon" }),
        ],
      },
    ],
  });
  const rows = railRows(manifest, "baseline");
  expect(rows.some((row) => row.kind === "title" && row.text === "tools")).toBe(true);
  const strategies = rows.find((row) => row.kind === "page" && row.path === "/strategies");
  expect(strategies).toMatchObject({ depth: 0, folder: true, tag: "wip" });
  const detail = rows.find((row) => row.kind === "page" && row.path === "/strategies/detail");
  expect(detail).toMatchObject({ depth: 1, folder: false, tag: "wip" });
  const vela = rows.find((row) => row.kind === "page" && row.path === "/tools/vela");
  expect(vela).toMatchObject({ depth: 0, folder: false, tag: "soon" });
});

test("loadManifest success parses desks and clears the timeout timer", async () => {
  let seenSignal: AbortSignal | undefined;
  const cleared: unknown[] = [];
  const realClear = globalThis.clearTimeout;
  globalThis.clearTimeout = ((handle?: Parameters<typeof clearTimeout>[0]) => {
    cleared.push(handle);
    return realClear(handle);
  }) as typeof clearTimeout;
  try {
  const payload = {
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The book.",
        access: "granted",
        pages: [page("/brief", "Brief"), page("/pipeline", "Pipeline")],
      },
    ],
  };
  const result = await loadManifest({
    apiBase: "http://example.test",
    timeoutMs: 5_000,
    fetch: async (_input, init) => {
      seenSignal = init?.signal;
      expect(seenSignal).toBeDefined();
      expect(seenSignal?.aborted).toBe(false);
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { "content-type": "application/json" },
      });
    },
  });
  expect(result.ok).toBe(true);
  if (!result.ok) return;
  expect(result.manifest.desks.map((desk) => desk.id)).toEqual(["baseline"]);
  expect(railRows(result.manifest, "baseline").map((row) => (row.kind === "page" ? row.path : null)).filter(Boolean)).toEqual([
    "/brief",
    "/pipeline",
  ]);
  // The pending timer must be cleared, not merely left not-to-have-fired yet:
  // spy on clearTimeout so deleting the finally block fails this test.
  expect(cleared).toHaveLength(1);
  expect(seenSignal?.aborted).toBe(false);
  } finally {
    globalThis.clearTimeout = realClear;
  }
});

test("fetch reject, timeout, malformed payload, and empty desks use closed failure categories", async () => {
  const reject = await loadManifest({
    apiBase: "http://127.0.0.1:9",
    fetch: async () => {
      throw new Error(`connect ECONNREFUSED ${SENTINEL}\n    at fetch (/tmp/stack.ts:1:1)`);
    },
  });
  expectFail(reject, "unreachable");

  let abortReached = false;
  const timeout = await loadManifest({
    apiBase: "http://example.test",
    timeoutMs: 20,
    fetch: (_input, init) =>
      new Promise((_resolve, rejectFetch) => {
        expect(init?.signal).toBeDefined();
        init?.signal?.addEventListener("abort", () => {
          abortReached = true;
          const err = new Error("The operation was aborted");
          err.name = "AbortError";
          rejectFetch(err);
        });
      }),
  });
  expect(abortReached).toBe(true);
  expectFail(timeout, "timeout");

  const malformedJson = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(`{${SENTINEL}`, {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  expectFail(malformedJson, "invalid_response");

  const malformedShape = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ caller: { tier: "desk", groups: [] }, desks: "nope", leak: SENTINEL }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  expectFail(malformedShape, "invalid_response");
  if (!malformedShape.ok) {
    expect(malformedShape.reason).not.toContain("desks must be a list");
  }

  const empty = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ caller: { tier: "desk", groups: [] }, desks: [] }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  expectFail(empty, "no_desks");

  const sentences = Object.values(MANIFEST_FAIL_REASON);
  expect(new Set(sentences).size).toBe(sentences.length);
  for (const sentence of sentences) {
    expect(sentence.length).toBeGreaterThan(10);
    expect(sentence.length).toBeLessThanOrEqual(120);
    expect(sentence).not.toContain("—");
    expect(sentence).not.toMatch(/SENTINEL|stack|\bat .*\(/);
  }
  // The rail must paint the failure the loader reported, not a fixed string:
  // a constant in the JSX would pass every other test in this file.
  const app = readFileSync(new URL("./app.tsx", import.meta.url), "utf8");
  expect(app).toContain("{unavailable}");
  expect(app).not.toMatch(/<text fg=\{MUTE\}>The (API|access manifest)/);
});

test("a 5xx names its status and the bounded outage message, a 4xx stays invalid", async () => {
  const down = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ error: { message: "scheduled maintenance window" } }), { status: 503 }),
  });
  expect(down.ok).toBe(false);
  if (down.ok) return;
  expect(down.category).toBe("server_error");
  expect(down.reason).toBe("The access manifest failed (503): scheduled maintenance window");
  expect(down.reason).not.toContain("invalid");
  expect(down.reason).not.toContain(SENTINEL);

  const bare = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () => new Response("{}", { status: 502 }),
  });
  expect(bare.ok).toBe(false);
  if (bare.ok) return;
  expect(bare.category).toBe("server_error");
  expect(bare.reason).toBe("The access manifest failed (502)");

  const clientError = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ error: { message: SENTINEL } }), { status: 404 }),
  });
  expectFail(clientError, "invalid_response");
});

test("rail.ts and desk-access.ts carry no hard-coded DESKS table", () => {
  const files = ["rail.ts", "desk-access.ts"];
  for (const name of files) {
    const path = join(SRC, name);
    if (!existsSync(path)) {
      expect(name).toBe("desk-access.ts");
      continue;
    }
    const src = readFileSync(path, "utf8");
    expect(src, `${name} must not declare DESKS`).not.toMatch(/\b(?:export\s+)?const\s+DESKS\b/);
    expect(src, `${name} must not import DESKS`).not.toMatch(/\bDESKS\b/);
  }
});
