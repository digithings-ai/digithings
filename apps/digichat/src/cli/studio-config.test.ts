import { spawnSync } from "node:child_process";
import { chmodSync, mkdtempSync, readFileSync, readdirSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import { formatStudioOutcome, runStudioConfig } from "./studio-config";

const dirs: string[] = [];

function fixture(): string {
  const dir = mkdtempSync(join(tmpdir(), "studio-config-"));
  dirs.push(dir);
  const file = join(dir, "digichat.yaml");
  writeFileSync(
    file,
    "version: 1\nschema_version: 2\ndeployment:\n  slug: acme\n  backend:\n    type: digigraph\n",
    "utf8",
  );
  return file;
}

afterEach(() => {
  dirs.splice(0);
});

describe("studio config verbs", () => {
  it("gets a dotted path as JSON", () => {
    const file = fixture();
    const result = runStudioConfig(["config", "get", "deployment.slug", "--config", file]);
    expect(result.exitCode).toBe(0);
    expect(result.body.value).toBe("acme");
  });

  it("sets a new value and leaves the file alone when set again", () => {
    const file = fixture();
    const first = runStudioConfig([
      "config",
      "set",
      "deployment.chrome.title",
      JSON.stringify("ask acme"),
      "--config",
      file,
    ]);
    expect(first.exitCode).toBe(0);
    expect(first.body.changed).toBe(true);
    const text = readFileSync(file, "utf8");
    const before = statSync(file).mtimeMs;
    const second = runStudioConfig([
      "config",
      "set",
      "deployment.chrome.title",
      JSON.stringify("ask acme"),
      "--config",
      file,
    ]);
    expect(second.exitCode).toBe(0);
    expect(second.body.changed).toBe(false);
    expect(readFileSync(file, "utf8")).toBe(text);
    expect(statSync(file).mtimeMs).toBe(before);
  });

  it("unsets a path and treats a second unset as already done", () => {
    const file = fixture();
    const first = runStudioConfig(["config", "unset", "schema_version", "--config", file]);
    expect(first.exitCode).toBe(0);
    expect(first.body.changed).toBe(true);
    expect(readFileSync(file, "utf8")).not.toContain("schema_version");
    const text = readFileSync(file, "utf8");
    const second = runStudioConfig(["config", "unset", "schema_version", "--config", file]);
    expect(second.exitCode).toBe(0);
    expect(second.body.changed).toBe(false);
    expect(readFileSync(file, "utf8")).toBe(text);
  });

  it("validates a document and refuses an unknown schema_version without writing", () => {
    const file = fixture();
    const good = runStudioConfig(["config", "validate", "--config", file]);
    expect(good.exitCode).toBe(0);
    expect(good.body.schema_version).toBe(2);
    const before = readFileSync(file, "utf8");
    const bad = runStudioConfig(["config", "set", "schema_version", "9", "--config", file]);
    expect(bad.exitCode).toBe(1);
    expect(readFileSync(file, "utf8")).toBe(before);
  });

  it("diffs two files and reports no changes for the same document", () => {
    const file = fixture();
    const other = join(file, "..", "other.yaml");
    writeFileSync(other, readFileSync(file));
    const same = runStudioConfig(["config", "diff", "--config", file, "--against", other]);
    expect(same.exitCode).toBe(0);
    expect(same.body.changes).toEqual([]);
    writeFileSync(other, readFileSync(file, "utf8").replace("slug: acme", "slug: other"));
    const changed = runStudioConfig(["config", "diff", "--config", file, "--against", other]);
    expect(changed.exitCode).toBe(0);
    expect(changed.body.changes).toEqual([
      { path: "deployment.slug", before: "acme", after: "other" },
    ]);
  });

  it("uses exit 2 when the file is missing and exit 1 for a bad JSON value", () => {
    const missing = runStudioConfig([
      "config",
      "get",
      "version",
      "--config",
      join(tmpdir(), "studio-config-does-not-exist.yaml"),
    ]);
    expect(missing.exitCode).toBe(2);
    const file = fixture();
    const before = readFileSync(file, "utf8");
    const bad = runStudioConfig(["config", "set", "deployment.slug", "acme", "--config", file]);
    expect(bad.exitCode).toBe(1);
    expect(readFileSync(file, "utf8")).toBe(before);
  });

  it("reads DIGICHAT_CONFIG_PATH when --config is omitted", () => {
    const file = fixture();
    const result = runStudioConfig(["config", "get", "version"], { DIGICHAT_CONFIG_PATH: file });
    expect(result.exitCode).toBe(0);
    expect(result.body.value).toBe(1);
  });

  it("validates an extends: fixtures/base.yaml overlay instead of rejecting the key", () => {
    const dir = mkdtempSync(join(tmpdir(), "studio-config-"));
    dirs.push(dir);
    const file = join(dir, "overlay.yaml");
    writeFileSync(
      file,
      "# keep me\nversion: 1\nschema_version: 2\nextends: fixtures/base.yaml\ndeployment:\n  chrome:\n    title: from overlay\n",
    );
    const result = runStudioConfig(["config", "validate", "--config", file], {});
    expect(result.exitCode).toBe(0);
    expect(String(result.body.error ?? "")).not.toContain("Unrecognized key");
    expect(result.body.schema_version).toBe(2);
  });

  it("keeps mode 0600 after set", () => {
    const file = fixture();
    chmodSync(file, 0o600);
    const set = runStudioConfig([
      "config",
      "set",
      "deployment.chrome.title",
      JSON.stringify("kept mode"),
      "--config",
      file,
    ]);
    expect(set.exitCode).toBe(0);
    expect(set.body.changed).toBe(true);
    expect(statSync(file).mode & 0o777).toBe(0o600);
  });

  it("keeps a schema_version 1 file readable and settable without dropping its comment", () => {
    const dir = mkdtempSync(join(tmpdir(), "studio-config-"));
    dirs.push(dir);
    const file = join(dir, "legacy.yaml");
    const original = "# keep me\nversion: 1\nschema_version: 1\ndeployment:\n  slug: acme\n  backend:\n    type: digigraph\n";
    writeFileSync(file, original);
    const read = runStudioConfig(["config", "validate", "--config", file]);
    expect(read.exitCode).toBe(0);
    expect(read.body.schema_version).toBe(2);
    const set = runStudioConfig([
      "config",
      "set",
      "deployment.chrome.title",
      JSON.stringify("legacy title"),
      "--config",
      file,
    ]);
    expect(set.exitCode).toBe(0);
    expect(set.body.changed).toBe(true);
    const text = readFileSync(file, "utf8");
    expect(text).toContain("# keep me");
    expect(text).toContain("schema_version: 1");
    expect(text).toContain("legacy title");
    expect(readdirSync(dir).filter((name) => name.endsWith(".tmp"))).toEqual([]);
  });

  it("refuses to unset a required key and leaves the file unchanged", () => {
    const file = fixture();
    const before = readFileSync(file, "utf8");
    const result = runStudioConfig(["config", "unset", "version", "--config", file]);
    expect(result.exitCode).toBe(1);
    expect(readFileSync(file, "utf8")).toBe(before);
  });

  it("sets and gets an array index", () => {
    const file = fixture();
    const set = runStudioConfig([
      "config",
      "set",
      "deployment.chrome.suggestions.0",
      JSON.stringify("hello"),
      "--config",
      file,
    ]);
    expect(set.exitCode).toBe(0);
    expect(readFileSync(file, "utf8")).toMatch(/suggestions:\n\s+- hello\n/);
    const got = runStudioConfig(["config", "get", "deployment.chrome.suggestions.0", "--config", file]);
    expect(got.exitCode).toBe(0);
    expect(got.body.value).toBe("hello");
  });

  it("rejects prototype paths and usage mistakes with exit 1", () => {
    const file = fixture();
    expect(runStudioConfig(["config", "get", "deployment.__proto__.x", "--config", file]).exitCode).toBe(1);
    expect(runStudioConfig(["config", "--config", file]).exitCode).toBe(1);
    expect(runStudioConfig(["config", "nope", "--config", file]).exitCode).toBe(1);
  });

  it("prints compact JSON for --json and pretty JSON otherwise", () => {
    const file = fixture();
    const outcome = runStudioConfig(["config", "get", "version", "--config", file, "--json"]);
    expect(formatStudioOutcome(outcome, true)).toBe(
      '{"ok":true,"verb":"get","path":"version","value":1}\n',
    );
    expect(formatStudioOutcome(outcome, false)).toContain("\n  ");
  });

  it("exits from the direct entry with the outcome code", () => {
    const file = fixture();
    const ran = spawnSync(
      "npx",
      ["tsx", "src/cli/studio-config.ts", "config", "get", "version", "--config", file, "--json"],
      { cwd: resolve(__dirname, "../.."), encoding: "utf8" },
    );
    expect(ran.status).toBe(0);
    expect(ran.stdout).toBe('{"ok":true,"verb":"get","path":"version","value":1}\n');
  });
});
