/**
 * Tests for the shared desk manifest contract (`@digiquant/contract/desk-manifest`).
 *
 * The manifest is R2's `GET /access/manifest` payload: the server decides what a
 * caller may see, the client only folds it into a rail. So the interesting
 * behaviour is what the contract must REFUSE — a malformed payload must never be
 * half-rendered — and what ORDER it must preserve, because the rail follows the
 * API and not a hard-coded table.
 *
 * The baseline fixture mirrors the page list `apps/app-api/src/access.ts`
 * publishes in R2 at `6e636ef`: the brief and portfolio pages with their
 * sub-pages, `/performance` only ever as a block route, `/observability/traces`
 * between `/pipeline` and `/strategies`, and the FX desk withheld from a public
 * caller (it is `hidden` in R2 and omitted for anyone without the group).
 *
 * Each refusal case builds on one valid manifest, breaks exactly one thing, and
 * asserts the message that field is supposed to produce. Asserting only a
 * generic error would let an earlier check mask every later one.
 */
import { describe, expect, it } from "vitest";

import {
  findDesk,
  navFromDesk,
  parseManifest,
  type Manifest,
} from "./desk-manifest";

function validManifest(): Record<string, unknown> {
  return {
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
            ],
          },
          { path: "/portfolio/ledger", label: "Ledger", access: "granted", blocks: [] },
          {
            path: "/portfolio/tearsheet",
            label: "Tearsheet",
            access: "granted",
            blocks: [
              { id: "performance", route: "/performance", access: "granted" },
              { id: "navtable", route: "/nav-series", access: "granted" },
            ],
          },
          { path: "/pipeline", label: "Pipeline", access: "granted", blocks: [] },
          {
            path: "/observability/traces",
            label: "Traces",
            access: "granted",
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
            path: "/strategies/deploy",
            label: "Deploy",
            status: "wip",
            access: "locked",
            reason: "Requires desk tier",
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
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

describe("parseManifest", () => {
  it("accepts a manifest and keeps the API order", () => {
    const manifest = parseManifest(validManifest());

    expect(manifest.caller).toEqual({ tier: "desk", groups: [] });
    expect(manifest.desks.map((entry) => entry.id)).toEqual(["baseline"]);
    expect(manifest.desks[0].pages.map((entry) => entry.path)).toEqual([
      "/brief",
      "/portfolio",
      "/portfolio/ledger",
      "/portfolio/tearsheet",
      "/pipeline",
      "/observability/traces",
      "/strategies",
      "/strategies/deploy",
      "/tools/terminal",
    ]);
  });

  it("accepts an empty blurb, because R2 types blurb as a plain string", () => {
    const empty = validManifest();
    (empty.desks as Record<string, unknown>[])[0].blurb = "";

    expect(() => parseManifest(empty)).not.toThrow();
  });

  it("does not mutate the payload it is given", () => {
    const raw = validManifest();
    const before = clone(raw);

    parseManifest(raw);

    expect(raw).toEqual(before);
  });

  it.each<[string, unknown, RegExp]>([
    ["a payload that is not an object", "not a manifest", /payload must be an object/],
    ["an array payload", [], /payload must be an object/],
    [
      "a missing desks list",
      { caller: { tier: "free", groups: [] } },
      /desks must be a list/,
    ],
    [
      "an unknown tier",
      { caller: { tier: "platinum", groups: [] }, desks: [] },
      /caller\.tier is not a known tier/,
    ],
    [
      "a groups list holding a non-string",
      { caller: { tier: "free", groups: ["a", 3] }, desks: [] },
      /caller\.groups must be a list of strings/,
    ],
  ])("refuses %s", (_name, payload, message) => {
    expect(() => parseManifest(payload)).toThrow(message);
  });

  it.each<[string, (manifest: Record<string, unknown>) => void, RegExp]>([
    [
      "a desk with no pages list",
      (manifest) => {
        delete (manifest.desks as Record<string, unknown>[])[0].pages;
      },
      /desks\[0\]\.pages must be a list/,
    ],
    [
      "a desk whose access is neither granted nor locked",
      (manifest) => {
        const target = (manifest.desks as Record<string, unknown>[])[0];
        target.access = "maybe";
      },
      /desks\[0\]\.access must be granted or locked/,
    ],
    [
      "a desk whose blurb is not a string",
      (manifest) => {
        (manifest.desks as Record<string, unknown>[])[0].blurb = 7;
      },
      /desks\[0\]\.blurb must be a string/,
    ],
    [
      "a page with no path",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        delete pages[0].path;
      },
      /desks\[0\]\.pages\[0\]\.path must be a non-empty string/,
    ],
    [
      "a page whose access is neither granted nor locked",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].access = "maybe";
      },
      /desks\[0\]\.pages\[0\]\.access must be granted or locked/,
    ],
    [
      "a page whose status is not wip or soon",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].status = "later";
      },
      /desks\[0\]\.pages\[0\]\.status must be wip or soon/,
    ],
    [
      "a page whose reason is not a string",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].reason = 7;
      },
      /desks\[0\]\.pages\[0\]\.reason must be a string/,
    ],
    [
      "a page whose blocks are not a list",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].blocks = null;
      },
      /desks\[0\]\.pages\[0\]\.blocks must be a list/,
    ],
    [
      "a block that is not an object",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].blocks = ["nope"];
      },
      /desks\[0\]\.pages\[0\]\.blocks\[0\] must be an object/,
    ],
    [
      "a block whose route is missing",
      (manifest) => {
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        const blocks = pages[1].blocks as Record<string, unknown>[];
        delete blocks[0].route;
      },
      /desks\[0\]\.pages\[1\]\.blocks\[0\]\.route must be a non-empty string/,
    ],
  ])("refuses %s", (_name, breakIt, message) => {
    const manifest = validManifest();
    breakIt(manifest);

    expect(() => parseManifest(manifest)).toThrow(message);
  });

  it("gives every refusal exactly one clause, nested fields included", () => {
    const cases: Array<() => unknown> = [
      () => parseManifest("not a manifest"),
      () => parseManifest({ ...validManifest(), caller: "caller" }),
      () => {
        const manifest = validManifest();
        const pages = (manifest.desks as Record<string, unknown>[])[0]
          .pages as Record<string, unknown>[];
        pages[0].blocks = ["nope"];
        return parseManifest(manifest);
      },
    ];

    const messages = cases.map((broken) => {
      try {
        broken();
      } catch (error) {
        return (error as Error).message;
      }
      throw new Error("expected a refusal");
    });

    for (const message of messages) {
      expect(message.match(/must be/g) ?? []).toHaveLength(1);
    }
  });
});

describe("navFromDesk", () => {
  it("folds a desk's pages into rail items in API order", () => {
    const manifest = parseManifest(validManifest());
    const baseline = findDesk(manifest, "baseline");
    expect(baseline).toBeDefined();

    expect(navFromDesk(baseline!).map((item) => item.label)).toEqual([
      "Brief",
      "Portfolio",
      "Ledger",
      "Tearsheet",
      "Pipeline",
      "Traces",
      "Strategies",
      "Deploy",
      "Terminal",
    ]);
  });

  it("keeps Traces between Pipeline and Strategies, because the API puts it there", () => {
    const baseline = findDesk(parseManifest(validManifest()), "baseline")!;
    const paths = navFromDesk(baseline).map((item) => item.path);

    expect(paths.indexOf("/observability/traces")).toBe(paths.indexOf("/pipeline") + 1);
    expect(paths.indexOf("/strategies")).toBe(paths.indexOf("/observability/traces") + 1);
  });

  it("never turns a block route into a rail row", () => {
    const baseline = findDesk(parseManifest(validManifest()), "baseline")!;
    const paths = navFromDesk(baseline).map((item) => item.path);

    expect(paths).not.toContain("/performance");
    expect(paths).not.toContain("/nav-series");
    expect(paths).not.toContain("/allocations/enriched");
  });

  it("keeps a locked page visible with its reason and carries wip/soon status", () => {
    const baseline = findDesk(parseManifest(validManifest()), "baseline")!;
    const nav = navFromDesk(baseline);

    expect(nav.find((item) => item.path === "/strategies/deploy")).toMatchObject({
      access: "locked",
      reason: "Requires desk tier",
    });
    expect(nav.find((item) => item.path === "/strategies")?.status).toBe("wip");
    expect(nav.find((item) => item.path === "/tools/terminal")?.status).toBe("soon");
    expect(nav.find((item) => item.path === "/brief")?.status).toBeUndefined();
  });

  it("returns fresh items, so a renderer cannot mutate the manifest", () => {
    const manifest: Manifest = parseManifest(validManifest());
    const baseline = findDesk(manifest, "baseline")!;

    const nav = navFromDesk(baseline);
    nav[0].label = "changed";
    nav[0].path = "/changed";

    expect(baseline.pages[0].label).toBe("Brief");
    expect(navFromDesk(baseline)[0]).toMatchObject({
      label: "Brief",
      path: "/brief",
    });
  });
});

describe("findDesk", () => {
  it("finds nothing when the API withheld the desk (a hidden desk is not served)", () => {
    expect(findDesk(parseManifest(validManifest()), "fx")).toBeUndefined();
  });

  it("folds the FX desk when an invited caller is served it", () => {
    const invited = validManifest() as {
      caller: { tier: string; groups: string[] };
      desks: Record<string, unknown>[];
    };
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

    const fx = findDesk(parseManifest(invited), "fx");

    expect(fx?.id).toBe("fx");
    expect(navFromDesk(fx!).map((item) => item.path)).toEqual(["/fx", "/fx/ideas"]);
  });
});
