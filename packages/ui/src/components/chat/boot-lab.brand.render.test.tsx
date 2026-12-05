import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import * as React from "react";

import { BootLabOverlay, resolveBootLabVariant } from "./boot-lab";

(globalThis as unknown as Record<string, unknown>).React ??= React;

const here = dirname(fileURLToPath(import.meta.url));
const css = readFileSync(join(here, "../../styles/digichat-boot-loader.css"), "utf8");

describe("BootLabOverlay — white-label brand loader", () => {
  it("resolves the brand variant without falling back to banner", () => {
    expect(resolveBootLabVariant("brand")).toBe("brand");
  });

  it("renders the deployment logo, title, and Loading… without any DigiChat mark", () => {
    const html = renderToStaticMarkup(
      <BootLabOverlay
        variant="brand"
        ready={false}
        onSettled={() => {}}
        accent="#b5562b"
        brand={{ logoSrc: "/icons/synthetic-oem.svg", title: "synthetic-oem Chat" }}
      />,
    );
    expect(html).toContain('data-variant="brand"');
    expect(html).toContain('src="/icons/synthetic-oem.svg"');
    expect(html).toContain("synthetic-oem Chat");
    expect(html).toContain("Loading…");
    expect(html).not.toContain('aria-label="digichat"');
    expect(html).not.toContain("dboot-lab-tools");
  });

  it("disables brand loader motion under prefers-reduced-motion: reduce", () => {
    expect(css).toMatch(/\.dboot-brand-dot\b/);
    expect(css).toMatch(
      /@media\s*\(prefers-reduced-motion:\s*reduce\)[\s\S]*?\.dboot-brand-dot[\s\S]*?animation:\s*none/,
    );
  });
});
