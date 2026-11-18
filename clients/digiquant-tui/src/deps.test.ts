import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "bun:test";

const CLIENT_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const SRC_ROOT = join(CLIENT_ROOT, "src");
const MANIFEST = join(CLIENT_ROOT, "package.json");

const FROM_RE = /\bfrom\s*["']([^"']+)["']/g;
const BARE_IMPORT_RE = /\bimport\s*["']([^"']+)["']/g;
const DYNAMIC_IMPORT_RE = /\bimport\s*\(\s*["']([^"']+)["']\s*\)/g;

const IGNORED_PREFIXES = [".", "node:", "bun:"];

function walk(dir: string): string[] {
  const out: string[] = [];
  for (const name of readdirSync(dir)) {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) {
      out.push(...walk(path));
      continue;
    }
    if (name.endsWith(".ts") || name.endsWith(".tsx")) out.push(path);
  }
  return out;
}

function specifiers(text: string): string[] {
  const found: string[] = [];
  for (const re of [FROM_RE, BARE_IMPORT_RE, DYNAMIC_IMPORT_RE]) {
    re.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(text)) !== null) {
      const spec = match[1];
      if (spec) found.push(spec);
    }
  }
  return found;
}

/** `@opentui/react/test-utils` → `@opentui/react`; `react/jsx-runtime` → `react`. */
function packageName(spec: string): string {
  const parts = spec.split("/");
  if (spec.startsWith("@")) return parts.slice(0, 2).join("/");
  return parts[0] ?? spec;
}

function isBare(spec: string): boolean {
  return !IGNORED_PREFIXES.some((prefix) => spec.startsWith(prefix));
}

type Manifest = {
  dependencies?: Record<string, string>;
  devDependencies?: Record<string, string>;
};

test("every bare import in src is declared in package.json", () => {
  const manifest = JSON.parse(readFileSync(MANIFEST, "utf8")) as Manifest;
  const declared = new Set([
    ...Object.keys(manifest.dependencies ?? {}),
    ...Object.keys(manifest.devDependencies ?? {}),
  ]);

  const files = walk(SRC_ROOT);
  expect(files.length).toBeGreaterThan(0);

  const violations: string[] = [];
  const used = new Set<string>();

  for (const file of files) {
    const rel = relative(SRC_ROOT, file);
    for (const spec of specifiers(readFileSync(file, "utf8"))) {
      if (!isBare(spec)) continue;
      const pkg = packageName(spec);
      used.add(pkg);
      if (!declared.has(pkg)) violations.push(`${rel} → ${spec} (package "${pkg}" not declared)`);
    }
  }

  expect(violations, violations.join("\n")).toEqual([]);
});
