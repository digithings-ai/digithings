import { expect, test } from "bun:test";
import { NARROW_WIDTH, narrowLayout } from "./layout";

test("the wide rail and mark are kept at every size the desk was designed for", () => {
  expect(narrowLayout(120)).toBe(false);
  expect(narrowLayout(80)).toBe(false);
  expect(narrowLayout(NARROW_WIDTH)).toBe(false);
});

test("below the threshold the layout degrades on purpose", () => {
  expect(narrowLayout(40)).toBe(true);
  expect(narrowLayout(NARROW_WIDTH - 1)).toBe(true);
  expect(narrowLayout(0)).toBe(false);
  expect(narrowLayout(Number.NaN)).toBe(false);
});
