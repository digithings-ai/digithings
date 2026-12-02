import { existsSync, readFileSync, readdirSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const here = __dirname;
const repoRoot = path.resolve(here, "../../../..");
const at = (rel: string) => readFileSync(path.join(repoRoot, rel), "utf8");

const tokens = at("packages/ui/design/tokens.css");
const digichatTheme = at("packages/ui/src/styles/digichat-app-theme.css");

/**
 * One font loader for every surface (REF-3000). `packages/ui/design/fonts.ts` is
 * the only file allowed to call `next/font`. Each surface config re-exports it.
 */
const LOADER = "packages/ui/design/fonts.ts";

const SURFACES = [
  { surface: "digichat", config: "apps/digichat/src/app/fonts.ts" },
  { surface: "dashboard", config: "apps/dashboard/app/fonts.ts" },
  { surface: "digiquant.io", config: "apps/digiquant-web/app/fonts.ts" },
  { surface: "digithings.ai", config: "apps/digithings-web/app/fonts.ts" },
  // A surface whose app is not in this checkout (the public repo ships some
  // apps only) is not checked; a present app must still carry its config.
].filter(({ config }) => existsSync(path.join(repoRoot, config.split("/").slice(0, 2).join("/"))));

/**
 * digiquant-app still loads three faces through its own `next/font` call. It
 * rejoins SURFACES when its fonts move to `@digithings-ai/ui/design/fonts`.
 *
 * digichat rejoined in digithings#370: its route layouts import `fontVariables`
 * from `@/app/fonts`, which re-exports the shared loader, and no layout loads a
 * face of its own.
 */
const PENDING_PORT = ["apps/digiquant-app/"];

/**
 * Type-specimen galleries and demos show font alternatives on purpose.
 */
const OUT_OF_SCOPE = ["apps/digiweb/", "apps/digichat/reference/"];

/** Build output and vendored deps are copies of source, not sources. */
const GENERATED = [".next/", "node_modules/", "dist/", "out/", ".turbo/"];

function filesUnder(root: string): string[] {
  const abs = path.join(repoRoot, root);
  if (!existsSync(abs)) return [];
  const out: string[] = [];
  for (const entry of readdirSync(abs, { withFileTypes: true })) {
    const rel = `${root}/${entry.name}`;
    if (entry.isDirectory()) {
      if (GENERATED.some((dir) => `${rel}/`.endsWith(dir))) continue;
      out.push(...filesUnder(rel));
    } else out.push(rel);
  }
  return out;
}

/** Every source file the font decision can reach, minus the galleries. */
const IN_SCOPE = [...filesUnder("apps"), ...filesUnder("packages")]
  .filter((file) => /\.(ts|tsx|css|html|md|svg)$/.test(file))
  .filter((file) => !OUT_OF_SCOPE.some((dir) => file.startsWith(dir)))
  .filter((file) => !PENDING_PORT.some((dir) => file.startsWith(dir)))
  // This contract names the retired fonts on purpose, so it cannot scan itself.
  .filter((file) => !file.endsWith("font-tokens.contract.test.ts"));

/** Docs may quote `next/font` to explain the swap; only code can call it. */
const CODE = IN_SCOPE.filter((file) => !file.endsWith(".md"));

/** Slice the first bare `:root[data-theme] { … }` block (top-level braces only). */
function themedRoot(): string {
  const open = /:root\[data-theme\]\s*\{/.exec(tokens);
  expect(open, "tokens.css has a bare :root[data-theme] block").not.toBeNull();
  const start = open!.index;
  let depth = 0;
  let i = tokens.indexOf("{", start);
  for (; i < tokens.length; i++) {
    if (tokens[i] === "{") depth++;
    else if (tokens[i] === "}") {
      depth--;
      if (depth === 0) break;
    }
  }
  return tokens.slice(start, i + 1);
}

/**
 * A bare `var(--font-mono-face)` as a whole font-family would drop every glyph
 * the face lacks onto the browser default (Geist Mono lacked U+25B8 / U+25BE /
 * U+2318; OpenMono has them, but machines that never load the web font still
 * need a chain), so every stack keeps a real system fallback chain behind it.
 */
const FALLBACK_CHAIN = ["ui-monospace", "SF Mono", "Menlo", "DejaVu Sans Mono", "Segoe UI Symbol"];

// Several cases read every in-scope file synchronously, so they outgrow the 5s default as the repo grows.
describe("font tokens contract", { timeout: 30_000 }, () => {
  it("loads digimono (OpenMono, vendored in packages/digifonts) once, in the shared design loader", () => {
    const source = at(LOADER);
    expect(source).toMatch(/from ["']next\/font\/local["']/);
    expect(source).toMatch(/localFont\(\{/);
    expect(source).toMatch(/variable:\s*["']--font-mono-face["']/);
    expect(source).not.toMatch(/Geist_Mono/);
    const paths = [...source.matchAll(/path:\s*["']([^"']+)["']/g)].map((m) => m[1]);
    expect(paths.length).toBeGreaterThan(0);
    for (const rel of paths) {
      expect(rel).toMatch(/digifonts\/fonts\/openmono\/woff2\/OpenMono-[A-Za-z]+\.woff2$/);
      expect(existsSync(path.resolve(repoRoot, "packages/ui/design", rel)), rel).toBe(true);
    }
    expect(source).toMatch(/export const fontVariables/);
  });

  it("points every surface config at that loader", () => {
    for (const { surface, config } of SURFACES) {
      expect(existsSync(path.join(repoRoot, config)), `${surface} has ${config}`).toBe(true);
      const source = at(config);
      expect(source, `${surface} re-exports the shared loader`).toMatch(
        /export\s*\{[^}]*fontVariables[^}]*\}\s*from\s*["']@digithings-ai\/ui\/design\/fonts["']/,
      );
      expect(source, `${surface} does not call next/font`).not.toMatch(/from ["']next\/font/);
    }
  });

  it("keeps next/font out of every file but the shared loader", () => {
    const callers = CODE.filter((file) => /from ["']next\/font/.test(at(file)));
    expect(callers).toEqual([LOADER]);
  });

  it("loads no Inter face in the shared loader or a surface config", () => {
    expect(at(LOADER)).not.toMatch(/Inter\(\{/);
    for (const { surface, config } of SURFACES) {
      expect(at(config), `${surface} ${config} has no Inter loader`).not.toMatch(/Inter\(\{/);
    }
  });

  it.skipIf(!existsSync(path.join(repoRoot, "apps/digiquant-web")))(
    "points the digiquant.io themed sans voice at the mono stack",
    () => {
      const dq = at("apps/digiquant-web/app/globals.css");
      expect(dq).toMatch(/--font-sans:\s*var\(--font-stack-mono\)/);
      expect(dq).not.toMatch(/--font-sans:\s*var\(--font-stack-sans\)/);
    },
  );

  it("retires the JetBrains and IBM Plex Mono variables from every source file", () => {
    // Code only: prose may name an alternative face (the design library lists
    // mono candidates), but no stylesheet, component or config may declare or
    // read the retired variables.
    const retired =
      /jetbrains|plex\s?mono|IBM_Plex_Mono|--font-jbmono|--font-ibm-plex-mono|--font-jetbrains-mono/i;
    expect(CODE.filter((file) => retired.test(at(file)))).toEqual([]);
  });

  it("builds the mono stack once in tokens.css, behind a face var", () => {
    expect(tokens).toMatch(
      /--font-stack-mono:\s*var\(--font-mono-face,\s*"OpenMono"\)\s*,\s*ui-monospace/,
    );
    expect(tokens).toMatch(/--font-family-mono:\s*var\(--font-stack-mono\)/);
    expect(themedRoot()).toMatch(/--font-mono:\s*var\(--font-stack-mono\)/);
    expect(themedRoot()).toMatch(/--font-display:\s*var\(--font-stack-display\)/);
  });

  it("keeps the glyph fallback chain on every mono stack", () => {
    for (const chain of FALLBACK_CHAIN) {
      expect(tokens, `tokens.css mono stack falls back to ${chain}`).toContain(chain);
      expect(digichatTheme, `digichat mono stack falls back to ${chain}`).toContain(chain);
    }
    // A stack may never be the bare face var: that loses every glyph the face lacks.
    for (const source of [tokens, digichatTheme]) {
      expect(source).not.toMatch(/:\s*var\(--font-(?:sans|mono|display)-face\)\s*;/);
    }
  });

  it("aliases --font-geist-mono to the mono face so the chat skin keeps working", () => {
    // Declared in chat-aui.css, not digichat-app-theme.css: chat-aui.css is the
    // only sheet that reads the retired name, and digiquant-web /
    // digithings.ai mount it without ever loading the digichat app theme.
    expect(at("packages/ui/src/styles/chat-aui.css")).toMatch(
      /--font-geist-mono:\s*var\(--font-mono-face,\s*"OpenMono"\)/,
    );
    expect(digichatTheme).not.toMatch(/--font-geist-mono:/);
  });
});
