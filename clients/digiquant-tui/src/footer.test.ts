import { expect, test } from "bun:test";
import { fitFooter } from "./footer";

const HINTS = ["↑↓ page", "→ block", "[ ] sidebar", "d desk", "/ path", "q quit"];
const DETAIL = ["/brief", "moved"];

function row(width: number): string {
  return fitFooter(width, [...HINTS, ...DETAIL], ["q quit"]);
}

test("the hint row keeps every segment when it fits", () => {
  expect(row(118)).toBe("↑↓ page   → block   [ ] sidebar   d desk   / path   q quit   /brief   moved");
  expect(row(78)).toBe(row(118));
});

test("width pressure drops detail and right-hand hints, never q quit", () => {
  const narrow = row(38);
  expect(narrow).toContain("q quit");
  expect(narrow).toContain("↑↓ page");
  expect(narrow).not.toContain("/ path");
  expect(narrow).not.toContain("/brief");
  expect(narrow.length).toBeLessThanOrEqual(38);

  const tighter = row(12);
  expect(tighter).toBe("q quit");
  expect(row(8)).toBe("q quit");
});

test("the fitted row is always one row: no wrapping into a clipped second line", () => {
  for (const width of [12, 20, 26, 38, 60, 78, 120]) {
    expect(row(width).length).toBeLessThanOrEqual(width);
    expect(row(width)).not.toContain("\n");
  }
});

test("modes without q quit pin their last hint instead", () => {
  const segments = ["↑↓ choose", "enter open", "esc"];
  expect(fitFooter(40, segments, ["esc"])).toBe("↑↓ choose   enter open   esc");
  expect(fitFooter(12, segments, ["esc"])).toBe("esc");
});
