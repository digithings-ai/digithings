/**
 * The terminal palette is a restatement of the shared tokens, so it can drift.
 * This pins it: every text tone is the token it claims to be, on each ground,
 * and every text tone clears the 4.5:1 floor on a black terminal (dark ladder)
 * and on a white terminal (light ladder). The ground is the terminal's own, not
 * a painted colour, so both are asserted.
 */
import { readFileSync } from "node:fs";
import { expect, test } from "bun:test";

import { BG, DANGER, GROUND, INK, LADDERS, MUTE, SOFT, WARN, detectGround } from "./theme";

const TOKENS = readFileSync(
  new URL("../../../packages/ui/design/tokens.css", import.meta.url),
  "utf8",
);

function block(name: "dark" | "light"): string {
  const open = TOKENS.indexOf(`:root[data-theme="${name}"]`);
  return TOKENS.slice(open, TOKENS.indexOf("}", open));
}

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

/** WCAG relative luminance of a `#rrggbb` colour. */
function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => channel(parseInt(h.slice(i, i + 2), 16)));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio between two `#rrggbb` colours. */
function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test("the terminal text tones are the token values, per ground", () => {
  const dark = block("dark");
  expect(dark).toMatch(new RegExp(`--term-ink:\\s+${LADDERS.dark.ink}`, "i"));
  expect(dark).toMatch(new RegExp(`--ink-soft:\\s+${LADDERS.dark.soft}`, "i"));
  expect(dark).toMatch(new RegExp(`--term-mute:\\s+${LADDERS.dark.mute}`, "i"));
  expect(dark).toMatch(/--term-hair:\s+rgba\(255,\s*255,\s*255,\s*0\.09\)/);
  expect(dark).toMatch(/--term-fill:\s+rgba\(255,\s*255,\s*255,\s*0\.05\)/);
  expect(dark).toMatch(/--warn:\s+#E0B341/i);
  expect(dark).toMatch(/--down:\s+#E5533E/i);
  const light = block("light");
  expect(light).toMatch(new RegExp(`--term-ink:\\s+${LADDERS.light.ink}`, "i"));
  expect(light).toMatch(new RegExp(`--ink-soft:\\s+${LADDERS.light.soft}`, "i"));
  expect(light).toMatch(new RegExp(`--term-mute:\\s+${LADDERS.light.mute}`, "i"));
  expect(light).toMatch(/--term-hair:\s+rgba\(10,\s*15,\s*20,\s*0\.12\)/);
  expect(light).toMatch(/--term-fill:\s+rgba\(10,\s*15,\s*20,\s*0\.05\)/);
  expect(light).toMatch(new RegExp(`--warn:\\s+${LADDERS.light.warn}`, "i"));
  expect(light).toMatch(new RegExp(`--danger:\\s+${LADDERS.light.danger}`, "i"));
});

test("the ground is the terminal's own and the chrome has no accent", () => {
  expect(BG).toBe("transparent");
  expect(INK).toBe(LADDERS[GROUND].ink);
  expect(SOFT).toBe(LADDERS[GROUND].soft);
  expect(MUTE).toBe(LADDERS[GROUND].mute);
  expect(DANGER).toBe(LADDERS[GROUND].danger);
  expect(WARN).toBe(LADDERS[GROUND].warn);
  expect(Object.keys(LADDERS.dark)).not.toContain("accent");
  expect(Object.keys(LADDERS.light)).not.toContain("accent");
});

test("detectGround reads the override, then COLORFGBG, then defaults dark", () => {
  expect(detectGround({})).toBe("dark");
  expect(detectGround({ COLORFGBG: "15;0" })).toBe("dark");
  expect(detectGround({ COLORFGBG: "0;15" })).toBe("light");
  expect(detectGround({ COLORFGBG: "0;default;7" })).toBe("light");
  expect(detectGround({ COLORFGBG: "0;15", DIGI_TUI_GROUND: "dark" })).toBe("dark");
  expect(detectGround({ DIGI_TUI_GROUND: "LIGHT" })).toBe("light");
});

const GROUNDS = { dark: "#000000", light: "#FFFFFF" } as const;

for (const [ground, bg] of Object.entries(GROUNDS) as ["dark" | "light", string][]) {
  test(`every text tone clears 4.5:1 on a ${ground} terminal ground (${bg})`, () => {
    const l = LADDERS[ground];
    for (const [name, hex] of Object.entries({ ink: l.ink, soft: l.soft, mute: l.mute, danger: l.danger, warn: l.warn })) {
      const ratio = contrast(hex, bg);
      expect(ratio, `${ground} ${name} ${hex} on ${bg} is ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(l.ink, bg)).toBeGreaterThan(contrast(l.soft, bg));
    expect(contrast(l.soft, bg)).toBeGreaterThan(contrast(l.mute, bg));
    expect(contrast(l.hair, bg)).toBeGreaterThan(1.05);
    expect(contrast(l.hair, bg)).toBeLessThan(2);
  });
}
