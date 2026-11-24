import { expect, test } from "bun:test";
import { resolve } from "node:path";

import { MENU_FALLBACK, screenForLabel } from "./keys";

/**
 * The fixture CLI stands in for digivoice, so its payload has to have the shape
 * the client reads. It drifted twice, and both drifts were invisible in the
 * golden frame: the menu advertised the pre-split labels, and the settings were
 * nested under a `settings` key while `settings_public_dict` dumps them flat,
 * so every pane value rendered "(unset)". These assertions read the fixture the
 * way `read.ts` does.
 */
const FIXTURE = resolve(import.meta.dir, "./fixture-cli.ts");

async function setupJson(): Promise<Record<string, unknown>> {
  const child = Bun.spawn([process.execPath, FIXTURE, "setup", "--json"], {
    stdout: "pipe",
    stderr: "pipe",
  });
  const text = await new Response(child.stdout).text();
  const exitCode = await child.exited;
  if (exitCode !== 0) throw new Error(`fixture exited ${exitCode}`);
  return JSON.parse(text) as Record<string, unknown>;
}

const META = new Set([
  "paths",
  "hotkeys",
  "presets",
  "rewrite_model_hint",
  "setup_menu",
  "model_fields",
  "postprocess_fields",
  "legacy_model_fields",
  "feature_fields",
  "hardware_recommendations",
]);

test("the fixture dumps settings flat, the way settings_public_dict does", async () => {
  const root = await setupJson();
  expect(Object.hasOwn(root, "settings")).toBe(false);
  expect(root.stt_model).toBe("ggml-base.en");
  expect(root.paths).toBeDefined();
});

test("every fixture menu label opens a pane", async () => {
  const root = await setupJson();
  const menu = root.setup_menu as string[];
  expect(menu.length).toBeGreaterThan(0);
  for (const label of menu) {
    expect({ label, target: screenForLabel(label) }).toMatchObject({
      label,
      target: expect.any(String),
    });
  }
  expect(menu.map((label) => screenForLabel(label))).toContain("postprocess");
  // The fallback rail is the same menu, so it cannot advertise a pane the
  // payload menu does not, or the reverse.
  expect(menu).toEqual([...MENU_FALLBACK]);
});

test("every field group names keys the settings actually carry", async () => {
  const root = await setupJson();
  const settings = Object.fromEntries(Object.entries(root).filter(([key]) => !META.has(key)));
  for (const group of ["model_fields", "postprocess_fields", "feature_fields"]) {
    const fields = root[group] as string[];
    expect(fields.length).toBeGreaterThan(0);
    for (const field of fields) {
      expect({ group, field, present: Object.hasOwn(settings, field) }).toMatchObject({
        group,
        field,
        present: true,
      });
    }
  }
});
