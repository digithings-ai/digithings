import { existsSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { buildStudioCompose } from "../app/(devkit)/devkit/devkit-export";
import { formatStudioOutcome } from "./studio-config";
import { runStudioDeploy } from "./studio-deploy";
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
});
