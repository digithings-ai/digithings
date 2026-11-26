/**
 * The landing's only control must stay readable: `--ink-mute` on white fails
 * WCAG AA for small text (3.22:1 on the DataTap light palette), so the
 * retry label uses the status line's `--ink-soft` (6.35:1 light, passes dark).
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const css = readFileSync(join(__dirname, "trial-landing.css"), "utf8");

function rule(selector: string): string {
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} rule`).toBeGreaterThanOrEqual(0);
  return css.slice(start, css.indexOf("}", start));
}

describe("trial landing text colours", () => {
  it("draws the Check again label in --ink-soft, never --ink-mute", () => {
    const action = rule(".trial-landing-action");
    expect(action).toMatch(/\n\s*color:\s*var\(--ink-soft\b/);
    expect(action).not.toContain("--ink-mute");
  });

  it("keeps the underline and the focus ring on the label", () => {
    expect(rule(".trial-landing-action")).toContain("text-decoration: underline");
    expect(rule(".trial-landing-action:focus-visible")).toMatch(/outline:\s*2px solid/);
  });

  it("draws the status line in --ink-soft", () => {
    expect(rule(".trial-landing-status")).toMatch(/\n\s*color:\s*var\(--ink-soft\b/);
  });
});
