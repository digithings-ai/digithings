import { existsSync, mkdirSync, mkdtempSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { buildStudioCompose } from "../app/(devkit)/devkit/devkit-export";
import { formatStudioOutcome } from "./studio-config";
import { composeUpArgs, resolveStudioSkinsDir, runStudioDeploy } from "./studio-deploy";
import pkg from "../../package.json";

const GOOD = [
  "version: 1",
  "schema_version: 2",
  "deployment:",
  "  slug: acme",
  "  backend:",
  "    type: digigraph",
  "",
].join("\n");

function fixture(text = GOOD): { dir: string; file: string; out: string } {
  const dir = mkdtempSync(join(tmpdir(), "studio-deploy-"));
  const file = join(dir, "digichat.yaml");
  writeFileSync(file, text, "utf8");
  return { dir, file, out: join(dir, "acme.compose.yaml") };
}

const IMAGE = `ghcr.io/digithings-ai/digichat:v${pkg.version}`;

describe("studio deploy compose generation", () => {
  it("extends buildComposeBundle into a pinned, mount-first compose file", () => {
    const { file } = fixture();
    const built = buildStudioCompose({
      text: GOOD,
      source: file,
      version: pkg.version,
      configPath: file,
    });
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    expect(built.compose.image).toBe(IMAGE);
    expect(built.compose.url).toBe("http://127.0.0.1:3005");
    expect(built.compose.slug).toBe("acme");
    const text = built.compose.composeYaml;
    expect(text).toContain(`image: ${IMAGE}`);
    expect(text).toContain(`- "${file}:/app/config/acme.yaml:ro"`);
    expect(text).toContain("DIGICHAT_CONFIG_PATH: /app/config/acme.yaml");
    expect(text).toContain("- \"127.0.0.1:3005:3000\"");
    expect(text).toContain("AUTH_SECRET:");
    expect(text).not.toContain("build:");
    expect(text).not.toContain("REPLACE-");
    expect(text).not.toContain("examples/skins");
  });

  it("adds a read-only skins volume when a skins directory is supplied", () => {
    const { file } = fixture();
    const built = buildStudioCompose({
      text: GOOD,
      source: file,
      version: pkg.version,
      configPath: file,
      skinsPath: "/srv/skins",
    });
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    expect(built.compose.composeYaml).toContain(`- "/srv/skins:/app/config/examples/skins:ro"`);
  });

  it("escapes quotes in host paths inside the compose YAML", () => {
    const { file } = fixture();
    const configPath = `/tmp/a"b.yaml`;
    const skinsPath = `/tmp/sk"ins`;
    const built = buildStudioCompose({
      text: GOOD,
      source: file,
      version: pkg.version,
      configPath,
      skinsPath,
    });
    expect(built.ok).toBe(true);
    if (!built.ok) return;
    const text = built.compose.composeYaml;
    expect(text).toContain(`- ${JSON.stringify(`${configPath}:/app/config/acme.yaml:ro`)}`);
    expect(text).toContain(`- ${JSON.stringify(`${skinsPath}:/app/config/examples/skins:ro`)}`);
    expect(text).toContain(`- ${JSON.stringify("127.0.0.1:3005:3000")}`);
    expect(text).not.toContain(`"/tmp/a"b.yaml`);
  });

  it("refuses a REPLACE- placeholder and writes no compose file", () => {
    const text = GOOD.replace(
      "    type: digigraph",
      "    type: foundry\n    agentName: REPLACE-AGENT-NAME",
    );
    const { file, out } = fixture(text);
    const result = runStudioDeploy(["preview", "--config", file, "--out", out]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toMatch(/REPLACE-/);
    expect(existsSync(out)).toBe(false);
  });

  it("refuses a config that does not parse and writes no compose file", () => {
    const { file, out } = fixture("deployment: [broken\n");
    const result = runStudioDeploy(["deploy", "--config", file, "--out", out]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toMatch(/invalid YAML/);
    expect(existsSync(out)).toBe(false);
  });
});

describe("studio deploy verbs", () => {
  it("preview writes the compose file and prints the local URL as JSON", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["preview", "--config", file, "--out", out]);
    expect(result.exitCode).toBe(0);
    expect(result.body).toMatchObject({
      ok: true,
      verb: "preview",
      url: "http://127.0.0.1:3005",
      image: IMAGE,
      slug: "acme",
    });
    expect(existsSync(out)).toBe(true);
    expect(readFileSync(out, "utf8")).toContain(`image: ${IMAGE}`);
    const compact = formatStudioOutcome(result, true);
    expect(compact).toContain('"ok":true');
    expect(compact).toContain(`"url":"http://127.0.0.1:3005"`);
    expect(compact).not.toContain("\n  ");
  });

  it("deploy writes the same compose file without starting a container", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["deploy", "--config", file, "--out", out]);
    expect(result.exitCode).toBe(0);
    expect(result.body.verb).toBe("deploy");
    expect(result.body.url).toBe("http://127.0.0.1:3005");
    expect(readFileSync(out, "utf8")).toContain(`- "${file}:/app/config/acme.yaml:ro"`);
  });

  it("reads DIGICHAT_CONFIG_PATH when --config is omitted", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["preview", "--out", out], {
      DIGICHAT_CONFIG_PATH: file,
    });
    expect(result.exitCode).toBe(0);
    expect(result.body.config).toBe(file);
  });

  it("preview uses docker compose -f <file> up -d --no-build", () => {
    expect(composeUpArgs("/tmp/acme.compose.yaml")).toEqual([
      "compose",
      "-f",
      "/tmp/acme.compose.yaml",
      "up",
      "-d",
      "--no-build",
    ]);
  });

  it("deploy writes the file when no container engine is available", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["deploy", "--config", file, "--out", out], {}, {
      engineAvailable: () => false,
      composeUp: () => {
        throw new Error("compose up must not run");
      },
    });
    expect(result.exitCode).toBe(0);
    expect(existsSync(out)).toBe(true);
  });

  it("resolves an extends base from deps.cwd", () => {
    const cwd = mkdtempSync(join(tmpdir(), "studio-extends-"));
    mkdirSync(join(cwd, "config"));
    writeFileSync(join(cwd, "config", "only-here.yaml"), GOOD, "utf8");
    const site = mkdtempSync(join(tmpdir(), "studio-site-"));
    const file = join(site, "digichat.yaml");
    writeFileSync(
      file,
      ["version: 1", "schema_version: 2", "extends: only-here", "deployment:", "  slug: acme", ""].join("\n"),
      "utf8",
    );
    const out = join(cwd, "out.yaml");
    const missed = runStudioDeploy(["deploy", "--config", file, "--out", out]);
    expect(missed.exitCode).toBe(1);
    expect(String(missed.body.error)).toMatch(/only-here/);
    const hit = runStudioDeploy(["deploy", "--config", file, "--out", out], {}, { cwd });
    expect(hit.exitCode).toBe(0);
    expect(readFileSync(out, "utf8")).toContain("image:");
  });

  it("returns exit 2 when no container engine is available", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["preview", "--config", file, "--out", out], {}, {
      engineAvailable: () => false,
    });
    expect(result.exitCode).toBe(2);
    expect(String(result.body.error)).toMatch(/engine/);
    expect(existsSync(out)).toBe(false);
  });

  it("uses exit 2 when the config file is missing", () => {
    const { dir } = fixture();
    const missing = join(dir, "missing.yaml");
    const result = runStudioDeploy(["preview", "--config", missing, "--out", join(dir, "x.yaml")]);
    expect(result.exitCode).toBe(2);
    expect(String(result.body.error)).toMatch(/not found/);
  });

  it("preview runs the injected compose up and does not start one when the runner is omitted", () => {
    const { file, out } = fixture();
    const calls: string[] = [];
    const result = runStudioDeploy(["preview", "--config", file, "--out", out], {}, {
      composeUp: (composeFile) => {
        calls.push(composeFile);
        return { status: 0 };
      },
    });
    expect(result.exitCode).toBe(0);
    expect(result.body.booted).toBe(true);
    expect(calls).toEqual([out]);
    const quiet = runStudioDeploy(["preview", "--config", file, "--out", out, "--force"]);
    expect(quiet.exitCode).toBe(0);
    expect(quiet.body.booted).toBe(false);
  });

  it("deploy writes the file and does not call compose up", () => {
    const { file, out } = fixture();
    const calls: string[] = [];
    const result = runStudioDeploy(["deploy", "--config", file, "--out", out], {}, {
      composeUp: (composeFile) => {
        calls.push(composeFile);
        return { status: 0 };
      },
    });
    expect(result.exitCode).toBe(0);
    expect(calls).toEqual([]);
    expect(result.body.booted).toBeUndefined();
  });

  it("returns exit 2 when preview's compose up fails, after the file is written", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["preview", "--config", file, "--out", out], {}, {
      composeUp: () => ({ status: 1, error: "no such image" }),
    });
    expect(result.exitCode).toBe(2);
    expect(String(result.body.error)).toMatch(/no such image/);
    expect(existsSync(out)).toBe(true);
  });

  it("does not boot when the engine probe is false", () => {
    const { file, out } = fixture();
    const result = runStudioDeploy(["preview", "--config", file, "--out", out], {}, {
      engineAvailable: () => false,
      composeUp: () => {
        throw new Error("compose up must not run");
      },
    });
    expect(result.exitCode).toBe(2);
    expect(existsSync(out)).toBe(false);
  });

  it("treats a second identical run as success and still refuses a different file", () => {
    const { file, out } = fixture();
    const first = runStudioDeploy(["deploy", "--config", file, "--out", out]);
    expect(first.exitCode).toBe(0);
    const stamped = statSync(out).mtimeMs;
    const second = runStudioDeploy(["deploy", "--config", file, "--out", out]);
    expect(second.exitCode).toBe(0);
    expect(statSync(out).mtimeMs).toBe(stamped);
    writeFileSync(out, "other: true\n", "utf8");
    const changed = runStudioDeploy(["deploy", "--config", file, "--out", out], {}, {
      composeUp: () => {
        throw new Error("compose up must not run");
      },
    });
    expect(changed.exitCode).toBe(1);
    expect(String(changed.body.error)).toMatch(/--force/);
    expect(readFileSync(out, "utf8")).toBe("other: true\n");
    const forced = runStudioDeploy(["deploy", "--config", file, "--out", out, "--force"]);
    expect(forced.exitCode).toBe(0);
    expect(readFileSync(out, "utf8")).toContain(`image: ${IMAGE}`);
  });

  it("mounts the skins directory the CLI resolves", () => {
    const { dir, file, out } = fixture();
    const skins = join(dir, "config/examples/skins");
    mkdirSync(skins, { recursive: true });
    writeFileSync(join(skins, "chatgpt.yaml"), "version: 1\n", "utf8");
    const siblingOnly = mkdtempSync(join(tmpdir(), "studio-skins-"));
    const sibling = join(siblingOnly, "skins");
    mkdirSync(sibling);
    const nested = join(siblingOnly, "site.yaml");
    expect(resolveStudioSkinsDir(nested, dir)).toBe(skins);
    expect(resolveStudioSkinsDir(nested, siblingOnly)).toBe(sibling);
    expect(resolveStudioSkinsDir(join(dir, "missing.yaml"), mkdtempSync(join(tmpdir(), "studio-none-")))).toBeNull();
    const result = runStudioDeploy(["deploy", "--config", file, "--out", out], {}, { cwd: dir });
    expect(result.exitCode).toBe(0);
    expect(readFileSync(out, "utf8")).toContain(`- "${skins}:/app/config/examples/skins:ro"`);
  });
});
