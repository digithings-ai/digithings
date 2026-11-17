import { expect, test } from "bun:test";
import { parseManifest, type Manifest } from "../../../packages/contract/src/desk-manifest";
import {
  commandPages,
  deskChoices,
  isPublicDesk,
  isPublicPage,
  nextDesk,
  publicRailPaths,
  searchCommandPages,
} from "./command";
import { railPaths, railRows } from "./manifest";

function page(
  path: string,
  label: string,
  extra: { status?: "wip" | "soon" } = {},
) {
  return {
    path,
    label,
    access: "granted" as const,
    ...(extra.status ? { status: extra.status } : {}),
    blocks: [] as { id: string; route: string; access: "granted" | "locked" }[],
  };
}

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

function labels(manifest: Manifest, id: string): string[] {
  return railRows(manifest, id).flatMap((row) => (row.kind === "page" ? [row.label] : []));
}

test("the public desk dropdown is Baseline", () => {
  const manifest = baselineManifest();
  expect(deskChoices(manifest).map((desk) => desk.id)).toEqual(["baseline"]);
  expect(deskChoices(manifest).map((desk) => desk.label)).toEqual(["Baseline"]);
  expect(deskChoices(manifest).some((desk) => desk.label.toLowerCase().includes("fx hub"))).toBe(false);
  expect(nextDesk(manifest, "baseline")).toBe("baseline");
  expect(nextDesk(manifest, "fx")).toBe("baseline");
});

test("the public page list is the baseline rail", () => {
  const manifest = baselineManifest();
  const hits = commandPages(manifest, "baseline");
  expect(hits.map((hit) => hit.path)).toEqual(railPaths(manifest, "baseline"));
  expect(hits.map((hit) => hit.label)).toEqual(labels(manifest, "baseline"));
  expect(publicRailPaths(manifest, "fx")).toEqual(railPaths(manifest, "baseline"));
  expect(commandPages(manifest, "fx").map((hit) => hit.path)).toEqual(railPaths(manifest, "baseline"));
  expect(hits.some((hit) => hit.path === "/fx" || hit.path.startsWith("/fx/"))).toBe(false);
  const blob = JSON.stringify(hits).toLowerCase();
  expect(blob).not.toContain("fx hub");
});

test("a query matches the public path, label, and web href", () => {
  const manifest = baselineManifest();
  expect(searchCommandPages(manifest, "portfolio", "baseline").map((hit) => hit.path)).toEqual([
    "/portfolio",
    "/portfolio/holdings",
    "/portfolio/attribution",
    "/portfolio/ledger",
    "/portfolio/tearsheet",
    "/portfolio/theses",
  ]);
  expect(searchCommandPages(manifest, "vela", "baseline")[0]?.path).toBe("/tools/vela");
  expect(searchCommandPages(manifest, "gloomberb", "baseline")[0]?.path).toBe("/tools/gloomberb");
  expect(searchCommandPages(manifest, "digichat", "baseline").map((hit) => hit.label)).toEqual(["digichat"]);
  expect(searchCommandPages(manifest, "/app/tools/terminal/", "baseline").map((hit) => hit.label)).toEqual([
    "Terminal",
  ]);
  expect(searchCommandPages(manifest, "fx", "baseline")).toEqual([]);
  expect(searchCommandPages(manifest, "fx hub", "baseline")).toEqual([]);
  expect(searchCommandPages(manifest, "luxalgo", "baseline")).toEqual([]);
  expect(searchCommandPages(manifest, "/", "baseline").map((hit) => hit.path)).toEqual(
    publicRailPaths(manifest, "baseline"),
  );
});

test("palette filtering is path-only: a desk labelled FX Hub public overview stays", () => {
  const manifest = parseManifest({
    caller: { tier: "desk", groups: [] },
    desks: [
      {
        id: "overview",
        label: "FX Hub public overview",
        blurb: "FX Hub desk blurb that must not hide non-/fx pages.",
        access: "granted",
        pages: [
          page("/brief", "Brief"),
          page("/fx", "FX Hub"),
          page("/pipeline", "Pipeline"),
        ],
      },
      {
        id: "fx-only",
        label: "Rates",
        blurb: "Invite routes only.",
        access: "granted",
        pages: [page("/fx", "FX Hub"), page("/fx/ideas", "Ideas")],
      },
    ],
  });
  expect(isPublicDesk(manifest.desks[0]!)).toBe(true);
  expect(isPublicDesk(manifest.desks[1]!)).toBe(false);
  expect(isPublicPage("/brief")).toBe(true);
  expect(isPublicPage("/fx")).toBe(false);
  expect(isPublicPage("/fx/ideas")).toBe(false);
  expect(deskChoices(manifest).map((desk) => desk.id)).toEqual(["overview"]);
  expect(deskChoices(manifest)[0]?.label).toBe("FX Hub public overview");
  expect(publicRailPaths(manifest, "overview")).toEqual(["/brief", "/pipeline"]);
  expect(commandPages(manifest, "overview").map((hit) => hit.path)).toEqual(["/brief", "/pipeline"]);
});
