import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

/**
 * The attribution line is 11px text on the thread canvas and on the composer
 * footer (`bg-surface`). A 22% mix of --ink-mute measured about 1.2:1. AA for
 * text this small is 4.5:1, so the rule uses --ink-soft and these pairs pin
 * the default theme and the digichat thread theme.
 */

const here = __dirname;
const AA_TEXT = 4.5;

const skin = readFileSync(path.join(here, "chat-digichat.css"), "utf8");
const thread = readFileSync(path.join(here, "chat-aui.css"), "utf8");
const tokens = readFileSync(path.resolve(here, "../../design/tokens.css"), "utf8");

function blockFrom(src: string, start: number): string {
  let depth = 0;
  let i = src.indexOf("{", start);
  const open = i;
  for (; i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}") {
      depth--;
      if (depth === 0) break;
    }
  }
  return src.slice(open, i + 1);
}

function hexToken(block: string, name: string): string {
  const value = block.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{6})`))?.[1];
  expect(value, `--${name}`).toBeDefined();
  return value!;
}

function luminance([r, g, b]: [number, number, number]): number {
  const lin = (c: number) => {
    const s = c / 255;
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
}

function contrast(a: string, b: string): number {
  const rgb = (hex: string): [number, number, number] => [
    parseInt(hex.slice(1, 3), 16),
    parseInt(hex.slice(3, 5), 16),
    parseInt(hex.slice(5, 7), 16),
  ];
  const hi = Math.max(luminance(rgb(a)), luminance(rgb(b)));
  const lo = Math.min(luminance(rgb(a)), luminance(rgb(b)));
  return (hi + 0.05) / (lo + 0.05);
}

describe("attribution line contrast", () => {
  it("paints --ink-soft and does not fade the line", () => {
    const start = skin.indexOf(".aui-skin-credit {");
    expect(start).toBeGreaterThan(-1);
    const rule = blockFrom(skin, start);
    expect(rule).toContain("color: var(--ink-soft)");
    expect(rule).not.toMatch(/color-mix|opacity|transparent/);
  });

  const grounds = ["bg", "surface", "term-bg"] as const;
  const sources: Array<[string, string]> = [
    ["tokens dark", blockFrom(tokens, tokens.indexOf(':root[data-theme="dark"]'))],
    ["tokens light", blockFrom(tokens, tokens.indexOf(':root[data-theme="light"]'))],
    ["thread", blockFrom(thread, thread.indexOf(".digichat-thread {"))],
    [
      "thread light",
      blockFrom(thread, thread.indexOf(':root:not([data-palette])[data-theme="light"] .digichat-thread')),
    ],
  ];

  for (const [label, block] of sources) {
    for (const ground of grounds) {
      it(`${label} --ink-soft on --${ground} clears 4.5:1`, () => {
        const ratio = contrast(hexToken(block, "ink-soft"), hexToken(block, ground));
        expect(ratio).toBeGreaterThanOrEqual(AA_TEXT);
      });
    }
  }
});
