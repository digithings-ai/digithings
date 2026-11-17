import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "bun:test";
import { parseManifest, type Manifest } from "../../../packages/contract/src/desk-manifest";
import {
  MANIFEST_UNAVAILABLE,
  deskFor,
  loadManifest,
  railRows,
} from "./manifest";

const SRC = dirname(fileURLToPath(import.meta.url));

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

test("fetch reject, timeout, malformed payload, and empty desks each yield the empty-state sentence", async () => {
  const reject = await loadManifest({
    apiBase: "http://127.0.0.1:9",
    fetch: async () => {
      throw new Error("connect ECONNREFUSED\n    at fetch (/tmp/stack.ts:1:1)");
    },
  });
  expect(reject.ok).toBe(false);
  if (!reject.ok) {
    expect(reject.reason.length).toBeLessThanOrEqual(120);
    expect(reject.reason).not.toContain("\n");
    expect(reject.reason).not.toMatch(/at fetch/);
  }

  const timeout = await loadManifest({
    apiBase: "http://example.test",
    timeoutMs: 20,
    fetch: (_input, init) =>
      new Promise((_resolve, rejectFetch) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("The operation was aborted");
          err.name = "AbortError";
          rejectFetch(err);
        });
      }),
  });
  expect(timeout.ok).toBe(false);
  if (!timeout.ok) {
    expect(timeout.reason.length).toBeLessThanOrEqual(120);
    expect(timeout.reason).not.toContain("\n");
  }

  const malformed = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ caller: { tier: "desk", groups: [] }, desks: "nope" }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  expect(malformed.ok).toBe(false);
  if (!malformed.ok) {
    expect(malformed.reason.length).toBeLessThanOrEqual(120);
    expect(malformed.reason).not.toContain("\n");
  }

  const empty = await loadManifest({
    apiBase: "http://example.test",
    fetch: async () =>
      new Response(JSON.stringify({ caller: { tier: "desk", groups: [] }, desks: [] }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
  });
  expect(empty.ok).toBe(false);
  if (!empty.ok) {
    expect(empty.reason.length).toBeLessThanOrEqual(120);
  }

  expect(MANIFEST_UNAVAILABLE).toMatch(/API did not answer/i);
  expect(MANIFEST_UNAVAILABLE).not.toContain("—");
  expect(MANIFEST_UNAVAILABLE.length).toBeGreaterThan(10);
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
