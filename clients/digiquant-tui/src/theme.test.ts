import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "bun:test";
import { ACCENT, BG, DANGER, DOWN, GROUND, HAIR, HAIR_STRONG, INK, LADDERS, MUTE, SOFT, UP, WASH, detectGround, hairOnBlack } from "./theme";

function sources(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      out.push(...sources(path));
      continue;
    }
    if (name.endsWith(".test.ts")) continue;
    if (name.endsWith(".ts") || name.endsWith(".tsx")) out.push(path);
  }
  return out;
}

function channel(value: number): number {
  const c = value / 255;
  return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  const h = hex.replace("#", "");
  const [r, g, b] = [0, 2, 4].map((i) => channel(parseInt(h.slice(i, i + 2), 16)));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const TOKENS = readFileSync(new URL("../../../packages/ui/design/tokens.css", import.meta.url), "utf8");
const block = (name: "dark" | "light") => {
  const open = TOKENS.indexOf(`:root[data-theme="${name}"]`);
  return TOKENS.slice(open, TOKENS.indexOf("}", open));
};

test("terminal colors are the web desk tokens, per ground", () => {
  const dark = block("dark");
  expect(dark).toMatch(/--ink:\s+#ECEEF0/);
  expect(dark).toMatch(/--ink-soft:\s+#9AA0A6/);
  expect(dark).toMatch(/--ink-mute:\s+#7D8389/);
  expect(dark).toMatch(/--down:\s+#E5533E/);
  expect(dark).toMatch(/--danger:\s+#E94959/);
  expect(dark).toMatch(/--warn:\s+#E0B341/);
  expect(dark).toMatch(/--hair:\s+rgba\(255,\s*255,\s*255,\s*0\.12\)/);
  expect(dark).toMatch(/--hair-2:\s+rgba\(255,\s*255,\s*255,\s*0\.15\)/);
  expect(dark).toMatch(/--term-fill:\s+rgba\(255,\s*255,\s*255,\s*0\.05\)/);
  const light = block("light");
  expect(light).toMatch(/--ink:\s+#14181B/);
  expect(light).toMatch(/--ink-soft:\s+#5C636A/);
  expect(light).toMatch(/--ink-mute:\s+#666C73/);
  expect(light).toMatch(/--up:\s+#0C7C71/);
  expect(light).toMatch(/--down:\s+#B2452E/);
  expect(light).toMatch(/--danger:\s+#C32232/);
  expect(light).toMatch(/--warn:\s+#8F6220/);
  expect(light).toMatch(/--hair:\s+rgba\(0,\s*0,\s*0,\s*0\.10\)/);
  expect(light).toMatch(/--hair-2:\s+rgba\(0,\s*0,\s*0,\s*0\.18\)/);
  expect(LADDERS.dark).toMatchObject({ ink: "#ECEEF0", soft: "#9AA0A6", mute: "#7D8389", up: "#3DD6C4", down: "#E5533E", danger: "#E94959", warn: "#E0B341" });
  expect(LADDERS.light).toMatchObject({ ink: "#14181B", soft: "#5C636A", mute: "#666C73", up: "#0C7C71", down: "#B2452E", danger: "#C32232", warn: "#8F6220" });
  expect(LADDERS.dark.hair).toBe("#1F1F1F");
  expect(LADDERS.dark.hairStrong).toBe("#262626");
  expect(LADDERS.dark.wash).toBe("#0D0D0D");
  expect(LADDERS.light.hair).toBe("#E6E6E6");
  expect(LADDERS.light.hairStrong).toBe("#D1D1D1");
  expect(LADDERS.light.wash).toBe("#F2F2F2");
});

test("the ground is the terminal's own, and the chrome has no accent", () => {
  expect(BG).toBe("transparent");
  expect(ACCENT).toBe(INK);
  expect(DOWN).toBe(LADDERS[GROUND].down);
  expect(UP).toBe(LADDERS[GROUND].up);
  expect(DANGER).toBe(LADDERS[GROUND].danger);
  expect(HAIR).toBe(LADDERS[GROUND].hair);
  expect(HAIR_STRONG).toBe(LADDERS[GROUND].hairStrong);
  expect(WASH).toBe(LADDERS[GROUND].wash);
  expect(MUTE).toBe(LADDERS[GROUND].mute);
  expect(SOFT).toBe(LADDERS[GROUND].soft);
  expect(hairOnBlack(0.09)).toBe("#171717");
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
  test(`the ink ladder and state colors clear 4.5:1 on a ${ground} terminal ground (${bg})`, () => {
    const l = LADDERS[ground];
    for (const [name, hex] of Object.entries({ ink: l.ink, soft: l.soft, mute: l.mute, up: l.up, down: l.down, danger: l.danger, warn: l.warn })) {
      const ratio = contrast(hex, bg);
      expect(ratio, `${ground} ${name} ${hex} on ${bg} is ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(4.5);
    }
    expect(contrast(l.ink, bg)).toBeGreaterThan(contrast(l.soft, bg));
    expect(contrast(l.soft, bg)).toBeGreaterThan(contrast(l.mute, bg));
  });

  test(`hairlines read as rules on a ${ground} ground without becoming text`, () => {
    const l = LADDERS[ground];
    expect(contrast(l.hair, bg)).toBeGreaterThan(1.1);
    expect(contrast(l.hair, bg)).toBeLessThan(2);
    expect(contrast(l.hairStrong, bg)).toBeGreaterThan(contrast(l.hair, bg));
    expect(contrast(l.wash, bg)).toBeGreaterThan(1);
  });
}

test("the terminal does not keep a second palette", () => {
  const forbidden = ["#14120f", "#e7e1d6", "#8a8175", "#3a342c", "#d4b483", "#c47a6a", "#7d9a78"];
  const root = new URL(".", import.meta.url);
  for (const path of sources(root.pathname)) {
    const text = readFileSync(path, "utf8").toLowerCase();
    for (const hex of forbidden) {
      expect(text.includes(hex), `${path} still uses ${hex}`).toBe(false);
    }
  }
});
