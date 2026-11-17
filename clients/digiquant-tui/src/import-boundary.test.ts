import { existsSync } from "node:fs";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "bun:test";

const CLIENT_ROOT = resolve(fileURLToPath(new URL("..", import.meta.url)));
const REPO_ROOT = resolve(CLIENT_ROOT, "../..");

const ALLOWED_PREFIXES = [
  CLIENT_ROOT,
  join(REPO_ROOT, "packages/contract"),
  join(REPO_ROOT, "packages/ui"),
  join(REPO_ROOT, "packages/tui-frame"),
];

function isAllowed(resolved: string): boolean {
  const normalized = resolve(resolved);
  return ALLOWED_PREFIXES.some((prefix) => normalized === prefix || normalized.startsWith(`${prefix}/`));
}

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

const IMPORT_RE = /(?:from\s+["'](\.\.?\/[^"']+)["']|import\s+["'](\.\.?\/[^"']+)["'])/g;
const URL_READ_RE = /new URL\(\s*["'](\.\.?\/[^"']+)["']/g;

function relativeRefs(text: string): string[] {
  const refs: string[] = [];
  for (const re of [IMPORT_RE, URL_READ_RE]) {
    re.lastIndex = 0;
    let match: RegExpExecArray | null;
    while ((match = re.exec(text)) !== null) {
      const spec = match[1] ?? match[2];
      if (spec) refs.push(spec);
    }
  }
  return refs;
}

function resolveSpec(fromFile: string, spec: string): string {
  const base = dirname(fromFile);
  const withoutQuery = spec.replace(/\?.*$/, "");
  const candidates = [
    resolve(base, withoutQuery),
    `${resolve(base, withoutQuery)}.ts`,
    `${resolve(base, withoutQuery)}.tsx`,
    join(resolve(base, withoutQuery), "index.ts"),
    join(resolve(base, withoutQuery), "index.tsx"),
  ];
  for (const candidate of candidates) {
    if (existsSync(candidate)) return candidate;
  }
  return resolve(base, withoutQuery);
}

test("src only imports or reads files inside allowed in-repo roots", () => {
  const srcRoot = join(CLIENT_ROOT, "src");
  const violations: string[] = [];
  const missing: string[] = [];

  for (const file of walk(srcRoot)) {
    const text = readFileSync(file, "utf8");
    for (const spec of relativeRefs(text)) {
      const resolved = resolveSpec(file, spec);
      if (!existsSync(resolved)) {
        missing.push(`${relative(srcRoot, file)} → ${spec} (resolved ${relative(REPO_ROOT, resolved)})`);
        continue;
      }
      if (!isAllowed(resolved)) {
        violations.push(`${relative(srcRoot, file)} → ${spec} (resolved ${relative(REPO_ROOT, resolved)})`);
      }
    }
  }

  expect(missing, missing.join("\n")).toEqual([]);
  expect(violations, violations.join("\n")).toEqual([]);
});

/** R0 removed these trees; any live reference is either a tracked gap or a regression. */
const DELETED_APP_RE = /apps\/(?:digiquant-web|dashboard-api|dashboard)/g;

type KnownGap = { file: string; path: string; issue: number };

function dashFixture(name: string): string {
  return ["apps", "dashboard", "fixtures", "tui-frames", name].join("/");
}

const KNOWN_GAPS: KnownGap[] = [
  {
    file: "clients/digiquant-tui/src/export-frame.ts",
    path: dashFixture("digiquant-tui.json"),
    issue: 166,
  },
  {
    file: "clients/digiquant-tui/src/export-frame.test.ts",
    path: dashFixture("digiquant-tui.json"),
    issue: 166,
  },
  {
    file: "packages/tui-frame/src/write.test.ts",
    path: dashFixture("digichat-tui.json"),
    issue: 112,
  },
  {
    file: "packages/tui-frame/src/write.test.ts",
    path: dashFixture("digiquant-tui.json"),
    issue: 112,
  },
];

/**
 * Every client that ships in this repo, not just this one: a deleted-app import
 * re-added in a sibling client is the same regression as one re-added here.
 * The worker guard below scans the same set, so the two cannot drift apart.
 */

function repoRel(filePath: string): string {
  return relative(REPO_ROOT, filePath).split("\\").join("/");
}

function gapsForFile(repoPath: string): KnownGap[] {
  return KNOWN_GAPS.filter((gap) => gap.file === repoPath);
}

function deletedAppHits(text: string): string[] {
  const hits: string[] = [];
  for (const match of text.matchAll(DELETED_APP_RE)) {
    if (match[0]) hits.push(match[0]);
  }
  return hits;
}

test("no deleted R2/R3 app paths except tracked gaps", () => {
  const violations: string[] = [];
  const stale: string[] = [];
  const satisfied = new Set<string>();
  const gapKey = (gap: KnownGap): string => `${gap.file}\u0000${gap.path}`;

  const self = repoRel(fileURLToPath(import.meta.url));
  for (const root of SCAN_ROOTS) {
    for (const file of walk(root)) {
      const rel = repoRel(file);
      if (rel === self) continue;
      const text = readFileSync(file, "utf8");
      const hits = deletedAppHits(text);
      if (hits.length === 0) continue;
      const gaps = gapsForFile(rel);
      if (gaps.length === 0) {
        for (const hit of hits) {
          violations.push(`${rel} → ${hit} (not in KNOWN_GAPS)`);
        }
        continue;
      }
      // A gap exempts one exact fixture reference, never the whole file: strip
      // the tracked paths out and anything left over is an untracked regression.
      let remainder = text;
      for (const gap of gaps) {
        if (!text.includes(gap.path)) continue;
        satisfied.add(gapKey(gap));
        remainder = remainder.split(gap.path).join("");
      }
      for (const hit of deletedAppHits(remainder)) {
        violations.push(`${rel} → ${hit} (not in KNOWN_GAPS)`);
      }
    }
  }

  for (const gap of KNOWN_GAPS) {
    if (!satisfied.has(gapKey(gap))) {
      stale.push(`${gap.file} (#${gap.issue}) — fixture "${gap.path}" not referenced; remove or refresh KNOWN_GAPS`);
    }
  }

  expect(violations, violations.join("\n")).toEqual([]);
  expect(stale, stale.join("\n")).toEqual([]);
});

const DASHBOARD_API_PKG = /["']dashboard-api(?:\/[^"']*)?["']/g;
const DASHBOARD_API_PATH = /apps\/dashboard-api/g;

function clientSrcRoots(): string[] {
  const clientsDir = join(REPO_ROOT, "clients");
  if (!existsSync(clientsDir)) return [];
  const roots: string[] = [];
  for (const name of readdirSync(clientsDir)) {
    const src = join(clientsDir, name, "src");
    if (existsSync(src) && statSync(src).isDirectory()) roots.push(src);
  }
  return roots;
}

const WORKER_GUARD_ROOTS = [...clientSrcRoots(), join(REPO_ROOT, "packages/tui-frame/src")];
const SCAN_ROOTS = WORKER_GUARD_ROOTS;

function workerGuardHits(text: string): string[] {
  const hits: string[] = [];
  for (const match of text.matchAll(DASHBOARD_API_PKG)) {
    if (match[0]) hits.push(`dashboard-api pkg: ${match[0]}`);
  }
  for (const match of text.matchAll(DASHBOARD_API_PATH)) {
    if (match[0]) hits.push(`dashboard-api path: ${match[0]}`);
  }
  return hits;
}

test("clients never import the private dashboard-api worker by package or path", () => {
  const violations: string[] = [];
  const self = repoRel(fileURLToPath(import.meta.url));

  for (const root of WORKER_GUARD_ROOTS) {
    for (const file of walk(root)) {
      const rel = repoRel(file);
      if (rel === self) continue;
      const hits = workerGuardHits(readFileSync(file, "utf8"));
      for (const hit of hits) violations.push(`${rel} → ${hit}`);
    }
  }

  expect(violations, violations.join("\n")).toEqual([]);
});