import { readFileSync } from "node:fs";
import { expect, test } from "bun:test";

test("the header is mark, then desk, then the path field", () => {
  const src = readFileSync(new URL("./app.tsx", import.meta.url), "utf8");
  const mark = src.indexOf("<PixelMark />");
  const desk = src.indexOf("desk:");
  const pathField = src.indexOf('placeholder="/ go to…"');
  expect(mark).toBeGreaterThan(-1);
  expect(desk).toBeGreaterThan(mark);
  expect(pathField).toBeGreaterThan(desk);
  expect(src).toContain('name === "d"');
  expect(src).toContain("searchCommandPages");
  expect(src).toContain("isPublicPage");
  expect(src).toContain("stepRailCols");
  expect(src).toContain("[ ] sidebar");
  expect(src).toContain("loadManifest");
  expect(src).toContain("{unavailable}");
  expect(src).toContain("<text fg={INK}>digiquant</text>");
  expect(src).toContain("shouldRetry");
  expect(src).toContain("setReloadToken");
  expect(src).not.toContain("#d4b483");
  expect(src).not.toContain("#14120f");
  expect(src).not.toContain("FX Hub");
  expect(src).not.toContain("desk-access");
  expect(src).not.toMatch(/\bDESKS\b/);
  const headerEnd = src.indexOf('border={["bottom"]}');
  const overlay = src.indexOf('position="absolute" top={0} left={0} width="100%" zIndex={8}');
  const hits = src.indexOf("<PathHits");
  expect(headerEnd).toBeGreaterThan(mark);
  expect(overlay).toBeGreaterThan(headerEnd);
  expect(hits).toBeGreaterThan(overlay);
});

test("the readme describes the web desk header", () => {
  const readme = readFileSync(new URL("../README.md", import.meta.url), "utf8");
  expect(readme.toLowerCase()).not.toContain("top right");
  expect(readme).toContain("desk:");
  expect(readme).toContain("web rail");
});

test("the readme states only verified support, sizes, CLI and recovery", () => {
  const readme = readFileSync(new URL("../README.md", import.meta.url), "utf8");
  for (const text of ["macOS arm64", "Bun 1.4.2", "tmux 3.6b", "80×24", "40×15", "64 columns", "--help", "--version", "--out", "--captured-at", "DQ_API_URL", "`r`", "`q`"]) {
    expect(readme).toContain(text);
  }
  expect(readme).not.toContain("same pages, in the same order");
  expect(readme.toLowerCase()).toContain("untested");
});
