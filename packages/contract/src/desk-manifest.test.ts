/**
 * Tests for the shared desk manifest contract (`@digiquant/contract/desk-manifest`).
 *
 * The manifest is R2's `GET /access/manifest` payload: the server decides what a
 * caller may see, the client only folds it into a rail. So the interesting
 * behaviour is what the contract must REFUSE (a malformed payload must never be
 * half-rendered) and what ORDER it must preserve (the rail follows the API, not
 * a hard-coded table).
 *
 * The baseline fixture below mirrors the page list `apps/app-api/src/access.ts`
 * publishes in R2 (paths and labels, `...PRO` pages included, `/performance`
 * present only as a block route, FX omitted for a public caller).
 */
import { describe, expect, it } from "vitest";

import {
  findDesk,
  navFromDesk,
  parseManifest,
  type Manifest,
} from "./desk-manifest";

const baseline = {
  caller: { tier: "desk", groups: [] },
  desks: [
    {
      id: "baseline",
      label: "Baseline",
      blurb: "The book.",
      access: "granted",
      pages: [
        { path: "/brief", label: "Brief", access: "granted", blocks: [] },
        {
          path: "/portfolio",
          label: "Portfolio",
          access: "granted",
          blocks: [
            { id: "holdings", route: "/allocations/enriched", access: "granted" },
            { id: "performance", route: "/performance", access: "granted" },
          ],
        },
        { path: "/pipeline", label: "Pipeline", access: "granted", blocks: [] },
        {
          path: "/observability/traces",
          label: "Traces",
          access: "locked",
          reason: "plan",
          blocks: [],
        },
        {
          path: "/strategies",
          label: "Strategies",
          status: "wip",
          access: "granted",
          blocks: [],
        },
        {
          path: "/tools/terminal",
          label: "Terminal",
          status: "soon",
          access: "granted",
          blocks: [],
        },
      ],
    },
  ],
};

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

describe("parseManifest", () => {
  it("accepts a manifest and keeps the API order", () => {
    const manifest = parseManifest(clone(baseline));

    expect(manifest.caller).toEqual({ tier: "desk", groups: [] });
    expect(manifest.desks.map((desk) => desk.id)).toEqual(["baseline"]);
    expect(manifest.desks[0].pages.map((page) => page.path)).toEqual([
      "/brief",
      "/portfolio",
      "/pipeline",
      "/observability/traces",
      "/strategies",
      "/tools/terminal",
    ]);
  });

  it("does not mutate the payload it is given", () => {
    const raw = clone(baseline);
    const before = clone(raw);

    parseManifest(raw);

    expect(raw).toEqual(before);
  });

  it.each([
    ["a non-object payload", "not a manifest"],
    ["a missing desks list", { caller: { tier: "free", groups: [] } }],
    ["an unknown tier", { caller: { tier: "platinum", groups: [] }, desks: [] }],
    [
      "a desk without pages",
      { caller: { tier: "free", groups: [] }, desks: [{ id: "x", label: "X", blurb: "", access: "granted" }] },
    ],
    [
      "a page without a path",
      {
        caller: { tier: "free", groups: [] },
        desks: [{ id: "x", label: "X", blurb: "", access: "granted", pages: [{ label: "X", access: "granted", blocks: [] }] }],
      },
    ],
    [
      "an access value that is neither granted nor locked",
      {
        caller: { tier: "free", groups: [] },
        desks: [
          {
            id: "x",
            label: "X",
            blurb: "",
            access: "maybe",
            pages: [{ path: "/x", label: "X", access: "granted", blocks: [] }],
          },
        ],
      },
    ],
    [
      "an unknown page status",
      {
        caller: { tier: "free", groups: [] },
        desks: [
          {
            id: "x",
            label: "X",
            blurb: "",
            access: "granted",
            pages: [{ path: "/x", label: "X", status: "later", access: "granted", blocks: [] }],
          },
        ],
      },
    ],
    [
      "a reason that is not a string",
      {
        caller: { tier: "free", groups: [] },
        desks: [
          {
            id: "x",
            label: "X",
            blurb: "",
            access: "granted",
            pages: [{ path: "/x", label: "X", access: "locked", reason: 7, blocks: [] }],
          },
        ],
      },
    ],
  ])("refuses %s", (_name, payload) => {
    expect(() => parseManifest(payload)).toThrow(/manifest/i);
  });
});

describe("navFromDesk", () => {
  it("folds a desk's pages into rail items in API order", () => {
    const desk = findDesk(parseManifest(clone(baseline)), "baseline");
    expect(desk).toBeDefined();

    const nav = navFromDesk(desk!);

    expect(nav.map((item) => item.label)).toEqual([
      "Brief",
      "Portfolio",
      "Pipeline",
      "Traces",
      "Strategies",
      "Terminal",
    ]);
  });

  it("keeps Traces between Pipeline and Strategies, because the API puts it there", () => {
    const desk = findDesk(parseManifest(clone(baseline)), "baseline")!;
    const paths = navFromDesk(desk).map((item) => item.path);

    expect(paths.indexOf("/observability/traces")).toBe(paths.indexOf("/pipeline") + 1);
    expect(paths.indexOf("/strategies")).toBe(paths.indexOf("/observability/traces") + 1);
  });

  it("never turns a block route into a rail row", () => {
    const desk = findDesk(parseManifest(clone(baseline)), "baseline")!;
    const paths = navFromDesk(desk).map((item) => item.path);

    expect(paths).not.toContain("/performance");
    expect(paths).not.toContain("/allocations/enriched");
  });

  it("keeps a locked page visible with its reason and carries wip/soon status", () => {
    const desk = findDesk(parseManifest(clone(baseline)), "baseline")!;
    const nav = navFromDesk(desk);

    const traces = nav.find((item) => item.path === "/observability/traces");
    expect(traces).toMatchObject({ access: "locked", reason: "plan" });
    expect(nav.find((item) => item.path === "/strategies")?.status).toBe("wip");
    expect(nav.find((item) => item.path === "/tools/terminal")?.status).toBe("soon");
    expect(nav.find((item) => item.path === "/brief")?.status).toBeUndefined();
  });

  it("returns a fresh array and fresh items, so a caller cannot mutate the manifest", () => {
    const manifest: Manifest = parseManifest(clone(baseline));
    const desk = findDesk(manifest, "baseline")!;

    const nav = navFromDesk(desk);
    nav[0].label = "changed";

    expect(desk.pages[0].label).toBe("Brief");
    expect(navFromDesk(desk)[0].label).toBe("Brief");
  });
});

describe("findDesk", () => {
  it("finds nothing when the API withheld the desk (a hidden desk is not served)", () => {
    const manifest = parseManifest(clone(baseline));

    expect(findDesk(manifest, "fx")).toBeUndefined();
  });

  it("folds the FX desk when an invited caller is served it", () => {
    const invited = clone(baseline);
    invited.caller = { tier: "studio", groups: ["fx"] };
    invited.desks.push({
      id: "fx",
      label: "FX",
      blurb: "Rates and FX.",
      access: "granted",
      pages: [
        { path: "/fx", label: "FX Hub", status: "soon", access: "granted", blocks: [] },
        { path: "/fx/ideas", label: "Ideas", access: "granted", blocks: [] },
      ],
    });

    const desk = findDesk(parseManifest(invited), "fx");

    expect(desk?.id).toBe("fx");
    expect(navFromDesk(desk!).map((item) => item.path)).toEqual(["/fx", "/fx/ideas"]);
  });
});
