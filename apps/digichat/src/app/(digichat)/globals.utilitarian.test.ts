import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));
const globalsPath = join(here, "globals.css");
const layoutPath = join(here, "layout.tsx");
const embedClientPath = join(here, "embed/embed-client.tsx");

function read(path: string): string {
  return readFileSync(path, "utf8");
}

/**
 * Every catalog skin paints the one face, digimono = OpenMono (Chris, 14 Oct; face swapped 2 Dec), from the
 * shared bridge — and `chrome.skin: digichat` consumes package
 * `chat-digichat.css`, not the 1.5 CLI session sheets.
 */
describe("product chrome vs 1.5 utilitarian-terminal", () => {
  const css = read(globalsPath);
  // Stock tokens live in the shared bridge globals.css imports (WS1).
  const bridgePath = join(here, "../../../../../packages/ui/src/styles/digichat-app-theme.css");
  const bridge = read(bridgePath);

  it("keeps stock shadcn radius/type on product globals, not CLI ink/paper", () => {
    expect(css).toContain("@digithings-ai/ui/styles/digichat-app-theme.css");
    expect(bridge).toMatch(/--radius:\s*0\.625rem/);
    expect(bridge).toMatch(/--font-sans:\s*var\(--font-mono-face,\s*"OpenMono"\)/);
    expect(css).not.toMatch(
      /--font-sans:\s*var\(--font-geist-mono\),\s*ui-monospace,\s*monospace/,
    );
    expect(css).not.toMatch(/--primary:\s*var\(--ink\)/);
  });

  it("loads no face except the one mono loader", () => {
    const layout = read(layoutPath);
    expect(layout).toMatch(/fontVariables/);
    expect(layout).not.toMatch(/next\/font/);
    expect(layout).not.toMatch(/\.variable\b/);
  });

  it("does not fill the embed BYOK CTA with module accent", () => {
    const embed = read(embedClientPath);
    expect(embed).not.toMatch(/backgroundColor:\s*["']var\(--accent\)["']/);
  });
});
