// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import path from "node:path";
import { beforeEach, describe, expect, it } from "vitest";

const here = __dirname;
// The @import of palettes.css is irrelevant to the ground tokens; strip it so
// the stylesheet can be injected as text without a resolver.
const css = readFileSync(path.resolve(here, "../../design/tokens.css"), "utf8").replace(
  /^@import[^\n]*\n/m,
  "",
);

function computed(theme?: string) {
  const root = document.documentElement;
  if (theme === undefined) root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
  const style = getComputedStyle(root);
  return {
    bg: style.getPropertyValue("--bg").trim(),
    surface: style.getPropertyValue("--surface").trim(),
    ink: style.getPropertyValue("--ink").trim(),
    colorScheme: style.colorScheme,
  };
}

describe("default ground on :root", () => {
  beforeEach(() => {
    document.head.replaceChildren();
    const style = document.createElement("style");
    style.textContent = css;
    document.head.append(style);
  });

  it("resolves the dark ground when data-theme is absent or unknown", () => {
    const absent = computed();
    const nonsense = computed("no-such-theme");
    expect(nonsense.bg).toBe("#000000");
    expect(nonsense.surface).toBe("#101214");
    expect(nonsense.ink).toBe("#ECEEF0");
    expect(nonsense).toEqual(absent);
  });

  it("leaves the named themes unchanged", () => {
    expect(computed("light")).toMatchObject({ bg: "#FFFFFF", surface: "#F5F5F7", ink: "#14181B" });
    expect(computed("dark")).toMatchObject({ bg: "#000000", surface: "#101214", ink: "#ECEEF0" });
  });
});
