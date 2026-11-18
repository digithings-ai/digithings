import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { modules } from "../../data/modules";
import { ModuleGrid, moduleFocusIndex, type ModuleGridItem } from "./ModuleGrid";

const byId = (id: string) => {
  const found = modules.find((m) => m.id === id);
  if (!found) throw new Error(`missing module ${id}`);
  return found;
};

const ITEMS: ModuleGridItem[] = [
  { module: byId("digitrace"), lines: 950, version: "0.3.0" },
  { module: byId("digistore"), lines: null, version: null },
  { module: byId("digiquant"), lines: 178_900, version: "0.9.2", counts: "41 endpoints" },
  { module: byId("digigraph"), lines: 62_400, version: "1.4.0" },
];

describe("ModuleGrid", () => {
  const html = renderToStaticMarkup(<ModuleGrid items={ITEMS} label="modules by size" />);

  it("orders tiles biggest first and roadmap modules last", () => {
    const order = [...html.matchAll(/data-mod="([^"]+)"/g)].map((m) => m[1]);
    expect(order).toEqual(["digiquant", "digigraph", "digitrace", "digistore"]);
  });

  it("labels the list and states each version, roadmap without a fabricated one", () => {
    expect(html).toContain('role="list"');
    expect(html).toContain('aria-label="modules by size"');
    expect(html).toContain("v0.9.2");
    expect(html).toContain(">roadmap<");
  });

  it("names each tile's facts on its focus control", () => {
    expect(html).toContain("178,900 lines · 41 endpoints");
  });

  it("keeps focus detail mounted so a step can enter and leave", () => {
    expect(html).toContain("dg-mosaic-enter");
    expect(html.match(/dg-mosaic-detail/g)?.length).toBeGreaterThan(1);
  });

  it("honours an editorial order when one is given, without changing sizes", () => {
    const withOrder = renderToStaticMarkup(
      <ModuleGrid
        items={ITEMS}
        order={["digitrace", "digillm", "digigraph"]}
        label="modules by editorial order"
      />,
    );
    const order = [...withOrder.matchAll(/data-mod="([^"]+)"/g)].map((m) => m[1]);
    // digillm has no item here; it is skipped. Unlisted items keep the size
    // order: digiquant (178,900) then digistore (roadmap).
    expect(order).toEqual(["digitrace", "digigraph", "digiquant", "digistore"]);
    expect(withOrder).toContain("178,900 lines · 41 endpoints");
  });
});

describe("moduleFocusIndex", () => {
  it("holds the first tile longer than each later one", () => {
    expect(moduleFocusIndex(0, 11)).toBe(0);
    expect(moduleFocusIndex(0.1, 11)).toBe(0);
    expect(moduleFocusIndex(0.2, 11)).toBe(1);
    const first = 1.75 / (1.75 + 10);
    expect(moduleFocusIndex(first - 0.001, 11)).toBe(0);
    expect(moduleFocusIndex(first + 0.001, 11)).toBe(1);
  });
});
