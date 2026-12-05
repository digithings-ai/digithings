#!/usr/bin/env node
/**
 * Image-boundary guard for the generic digichat build.
 *
 * Runs in the Dockerfile runner stage, so it sees exactly the files that ship.
 * It also runs locally with `--root <checkout>`. A deployment's own artwork,
 * config and test fixtures belong with that deployment, never in this image or
 * in the shared UI package. Markers are supplied by the release lane; the
 * default marker is a synthetic fixture name used by the negative-control test.
 */
import { readdirSync, readFileSync, statSync, existsSync } from "node:fs";
import { join, relative } from "node:path";

const args = process.argv.slice(2);
const rootIndex = args.indexOf("--root");
const root = rootIndex >= 0 ? args[rootIndex + 1] : "/app";
const markerIndex = args.indexOf("--marker");
const markers = (markerIndex >= 0 ? [args[markerIndex + 1]] : [])
  .concat((process.env.DIGICHAT_IMAGE_GUARD_MARKERS ?? "").split(","))
  .map((m) => m.trim().toLowerCase())
  .filter(Boolean);

const SCAN_DIRS = [
  "apps/digichat/.next",
  "apps/digichat/public",
  "apps/digichat/config",
  "apps/digichat/src",
  "packages/ui/src",
  // Runner stage copies the config tree to /app/config, not the source path.
  "config",
];
const SCAN_EXT = /\.(?:ts|tsx|js|mjs|cjs|json|css|html|yaml|yml|svg|txt|md)$/i;
// A checkout keeps config next to the app. The image copies that directory to /app/config.
const REQUIRED_ANY = [
  ["apps/digichat/config/defaults.yaml", "config/defaults.yaml"],
  ["apps/digichat/public/icons/digi-app-192.png"],
];

const problems = [];
for (const group of REQUIRED_ANY) {
  if (!group.some((rel) => existsSync(join(root, rel)))) {
    problems.push(`missing required generic asset: ${group.join(" or ")}`);
  }
}

function walk(dir, out = []) {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === ".git") continue;
    const full = join(dir, name);
    if (statSync(full).isDirectory()) walk(full, out);
    else out.push(full);
  }
  return out;
}

for (const dir of SCAN_DIRS) {
  for (const file of walk(join(root, dir))) {
    const rel = relative(root, file);
    const low = rel.toLowerCase();
    // Test files are not copied into the image; they carry the negative-control
    // marker on purpose.
    if (/\.(?:test|spec)\.[^/]+$/.test(low)) continue;
    for (const marker of markers) {
      if (low.includes(marker)) problems.push(`marker in shipped path: ${rel}`);
    }
    if (!SCAN_EXT.test(file)) continue;
    let content;
    try {
      content = readFileSync(file, "utf8").toLowerCase();
    } catch {
      continue;
    }
    for (const marker of markers) {
      if (content.includes(marker)) problems.push(`marker in shipped content: ${rel}`);
    }
  }
}

if (problems.length) {
  console.error("digichat image boundary: FAIL");
  for (const p of problems.slice(0, 40)) console.error(`  - ${p}`);
  if (problems.length > 40) console.error(`  ... and ${problems.length - 40} more`);
  process.exit(1);
}
console.log("digichat image boundary: OK");
