import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { describe, expect, it } from "vitest";

const GUARD = join(__dirname, "../../../../..", "scripts/check_digichat_image_boundary.mjs");
const MARKER = "boundary-probe-7f3a";

function fixture() {
  const root = mkdtempSync(join(tmpdir(), "digichat-boundary-"));
  for (const dir of [
    "apps/digichat/config",
    "apps/digichat/public/icons",
    "apps/digichat/.next/static/chunks",
  ]) {
    mkdirSync(join(root, dir), { recursive: true });
  }
  writeFileSync(join(root, "apps/digichat/config/defaults.yaml"), "version: 1\n");
  writeFileSync(join(root, "apps/digichat/public/icons/digi-app-192.png"), "png");
  return root;
}

const run = (root: string) =>
  spawnSync(process.execPath, [GUARD, "--root", root, "--marker", MARKER], {
    encoding: "utf8",
  });

describe("generic image boundary guard", () => {
  it("passes a clean artifact and refuses a seeded bundled string", () => {
    const root = fixture();
    try {
      const bundle = join(root, "apps/digichat/.next/static/chunks/app.js");
      writeFileSync(bundle, "const brand = 'generic';");
      expect(run(root).status).toBe(0);
      writeFileSync(bundle, `const brand = '${MARKER}';`);
      const refused = run(root);
      expect(refused.status).toBe(1);
      expect(refused.stderr).toMatch(/marker in shipped content/);
      expect(refused.stderr).toMatch(/chunks\/app\.js/);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("accepts the runner-stage layout, where config sits at /app/config", () => {
    const root = fixture();
    try {
      mkdirSync(join(root, "config"), { recursive: true });
      writeFileSync(join(root, "config/defaults.yaml"), "version: 1\n");
      rmSync(join(root, "apps/digichat/config/defaults.yaml"));
      expect(run(root).status).toBe(0);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it("refuses a seeded asset path as well as an injected config file", () => {
    const root = fixture();
    try {
      writeFileSync(join(root, "apps/digichat/public", `${MARKER}.svg`), "<svg/>");
      const refusedPath = run(root);
      expect(refusedPath.status).toBe(1);
      expect(refusedPath.stderr).toMatch(/marker in shipped path/);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
});
