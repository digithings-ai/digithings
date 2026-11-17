import { expect, test } from "bun:test";
import { parseManifest, type Manifest } from "../../../packages/contract/src/desk-manifest";
import { deskFor, railPaths, railRows } from "./manifest";
import { RAIL_COLS, RAIL_COLS_DEFAULT, railLine, stepRailCols } from "./rail";

function page(
  path: string,
  label: string,
  extra: { status?: "wip" | "soon"; access?: "granted" | "locked"; reason?: string } = {},
) {
  return {
    path,
    label,
    access: extra.access ?? ("granted" as const),
    ...(extra.status ? { status: extra.status } : {}),
    ...(extra.reason ? { reason: extra.reason } : {}),
    blocks: [] as { id: string; route: string; access: "granted" | "locked" }[],
  };
}

/** Public baseline page list the live manifest serves (blocks omitted; they never become rows). */
function baselineManifest(): Manifest {
  return parseManifest({
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "baseline",
        label: "Baseline",
        blurb: "The house pipeline desk: brief, portfolio, pipeline and tools.",
        access: "granted",
        pages: [
          page("/brief", "Brief"),
          page("/portfolio", "Portfolio"),
          page("/portfolio/holdings", "Holdings"),
          page("/portfolio/attribution", "Attribution"),
          page("/portfolio/ledger", "Ledger"),
          page("/portfolio/tearsheet", "Tearsheet"),
          page("/portfolio/theses", "Theses"),
          page("/pipeline", "Pipeline"),
          page("/observability/traces", "Traces"),
          page("/strategies", "Strategies", { status: "wip" }),
          page("/strategies/detail", "Detail", { status: "wip" }),
          page("/strategies/deploy", "Deploy", { status: "wip" }),
          page("/tools/terminal", "Terminal", { status: "soon" }),
          page("/tools/gloomberb", "Gloomberb", { status: "soon" }),
          page("/tools/vela", "Vela", { status: "soon" }),
          page("/tools/digichat", "digichat", { status: "wip" }),
          page("/settings", "Settings"),
          page("/settings/paper", "Paper"),
        ],
      },
    ],
  });
}

test("the baseline rail is the web sidebar, in order", () => {
  const manifest = baselineManifest();
  const rows = railRows(manifest, "baseline").filter((row) => row.kind === "page");
  expect(railPaths(manifest, "baseline")).toEqual([
    "/brief",
    "/portfolio",
    "/portfolio/holdings",
    "/portfolio/attribution",
    "/portfolio/ledger",
    "/portfolio/tearsheet",
    "/portfolio/theses",
    "/pipeline",
    "/observability/traces",
    "/strategies",
    "/strategies/detail",
    "/strategies/deploy",
    "/tools/terminal",
    "/tools/gloomberb",
    "/tools/vela",
    "/tools/digichat",
    "/settings",
    "/settings/paper",
  ]);
  expect(rows.map((row) => row.label)).toEqual([
    "Brief",
    "Portfolio",
    "Holdings",
    "Attribution",
    "Ledger",
    "Tearsheet",
    "Theses",
    "Pipeline",
    "Traces",
    "Strategies",
    "Detail",
    "Deploy",
    "Terminal",
    "Gloomberb",
    "Vela",
    "digichat",
    "Settings",
    "Paper",
  ]);
  expect(railPaths(manifest, "baseline")).not.toContain("/performance");
  expect(railPaths(manifest, "baseline")).not.toContain("/fx");
  const strategies = rows.find((row) => row.path === "/strategies");
  expect(strategies && railLine(strategies)).toBe("▾ /strategies [wip]");
  const vela = rows.find((row) => row.path === "/tools/vela");
  expect(vela && railLine(vela)).toBe("▸ /tools/vela [soon]");
  expect(railRows(manifest, "baseline").some((row) => row.kind === "title" && row.text === "tools")).toBe(true);
});

test("the rail steps larger and smaller and stops at the ends", () => {
  expect(stepRailCols(RAIL_COLS_DEFAULT, 1)).toBe(48);
  expect(stepRailCols(RAIL_COLS_DEFAULT, -1)).toBe(24);
  expect(stepRailCols(RAIL_COLS[0], -1)).toBe(RAIL_COLS[0]);
  expect(stepRailCols(RAIL_COLS[RAIL_COLS.length - 1], 1)).toBe(RAIL_COLS[RAIL_COLS.length - 1]);
});

test("the public catalog has no invite-only desk", () => {
  const manifest = baselineManifest();
  expect(deskFor(manifest, "fx")).toBeUndefined();
  expect(railPaths(manifest, "fx")).toEqual([]);
  expect(railRows(manifest, "fx")).toEqual([]);
});
