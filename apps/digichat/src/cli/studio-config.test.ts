import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import {
  chmodSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { gzipSync } from "node:zlib";
import { afterEach, describe, expect, it } from "vitest";
import { formatStudioOutcome, parseStudioArgs, runStudioConfig } from "./studio-config";
import { buildStudioTar } from "../app/(devkit)/devkit/devkit-export";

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

describe("studio bundle verbs", () => {
  it("parses --out and --bundle", () => {
    const flags = parseStudioArgs(
      ["export", "--config", "acme.yaml", "--out", "out.tar.gz", "--bundle", "in.tar.gz"],
      {},
    );
    expect(flags.error).toBeNull();
    expect(flags.verb).toBe("export");
    expect(flags.outPath).toBe("out.tar.gz");
    expect(flags.bundlePath).toBe("in.tar.gz");
    expect(flags.configPath).toBe("acme.yaml");
    expect(parseStudioArgs(["import", "--bundle"], {}).error).toBe("--bundle needs a path");
    expect(parseStudioArgs(["export", "--out"], {}).error).toBe("--out needs a path");
  });

  it("exports a bundle and reports slug, sha256, and files", () => {
    const file = fixture();
    const out = join(file, "..", "acme.tar.gz");
    const result = runStudioConfig(["export", "--config", file, "--out", out]);
    expect(result.exitCode).toBe(0);
    expect(result.body.slug).toBe("acme");
    expect(result.body.sha256).toMatch(/^[a-f0-9]{64}$/);
    expect(result.body.files).toEqual(
      expect.arrayContaining(["config/acme.yaml", "embed/acme.env", "embed/acme.html"]),
    );
    const gzipped = readFileSync(out);
    expect(result.body.sha256).toBe(createHash("sha256").update(gzipped).digest("hex"));
    expect(result.body.bytes).toBe(gzipped.length);

    const imported = runStudioConfig([
      "import",
      "--bundle",
      out,
      "--out",
      join(file, "..", "imported.yaml"),
    ]);
    expect(imported.exitCode).toBe(0);
    expect(imported.body.slug).toBe("acme");
    expect(imported.body.files).toEqual(
      expect.arrayContaining(["config/acme.yaml", "studio.json"]),
    );

    const again = runStudioConfig([
      "export",
      "--config",
      join(file, "..", "imported.yaml"),
      "--out",
      join(file, "..", "again.tar.gz"),
    ]);
    expect(again.exitCode).toBe(0);
    expect(again.body.sha256).toBe(result.body.sha256);
  });

  it("refuses a gzip that is not a Studio bundle", () => {
    const dir = mkdtempSync(join(tmpdir(), "studio-config-"));
    dirs.push(dir);
    const bundle = join(dir, "not-a-bundle.tar.gz");
    writeFileSync(bundle, gzipSync(Buffer.from("this is not a studio bundle\n")));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(result.body.ok).toBe(false);
  });

  it("refuses import when --bundle is missing", () => {
    const result = runStudioConfig(["import"]);
    expect(result.exitCode).toBe(1);
    expect(result.body.error).toBe("missing bundle: pass --bundle <bundle.tar.gz>");
  });

  it("refuses a devkit sentinel on export", () => {
    const dir = mkdtempSync(join(tmpdir(), "studio-config-"));
    dirs.push(dir);
    const file = join(dir, "sentinel.yaml");
    writeFileSync(
      file,
      [
        "version: 1",
        "schema_version: 2",
        "deployment:",
        "  slug: acme",
        "  token: __DEVKIT_PRESERVED__",
        "  backend:",
        "    type: digigraph",
      ].join("\n"),
    );
    const result = runStudioConfig(["export", "--config", file, "--out", join(dir, "out.tar.gz")]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("__DEVKIT_PRESERVED__");
  });

  it("uses exit 2 when the config or the bundle is missing", () => {
    const missingConfig = runStudioConfig([
      "export",
      "--config",
      join(tmpdir(), "studio-export-does-not-exist.yaml"),
      "--out",
      join(tmpdir(), "studio-export-out.tar.gz"),
    ]);
    expect(missingConfig.exitCode).toBe(2);
    const missingBundle = runStudioConfig([
      "import",
      "--bundle",
      join(tmpdir(), "studio-import-does-not-exist.tar.gz"),
    ]);
    expect(missingBundle.exitCode).toBe(2);
  });
});

describe("studio bundle tar reader hardening (review LOW4)", () => {
  /** Recompute the ustar header checksum after mutating header bytes. */
  function fixChecksum(header: Uint8Array): void {
    for (let i = 148; i < 156; i += 1) header[i] = 0x20;
    let sum = 0;
    for (let i = 0; i < 512; i += 1) sum += header[i];
    const checksum = sum.toString(8).padStart(6, "0").slice(-6);
    for (let i = 0; i < 6; i += 1) header[148 + i] = checksum.charCodeAt(i);
    header[154] = 0;
    header[155] = 0x20;
  }

  function writeBundle(mutate: (tar: Buffer) => Buffer): string {
    const dir = mkdtempSync(join(tmpdir(), "studio-tar-"));
    dirs.push(dir);
    const base = Buffer.from(buildStudioTar([{ path: "a.yaml", content: "x: 1\n" }]));
    const bundle = join(dir, "hostile.tar.gz");
    writeFileSync(bundle, gzipSync(mutate(base)));
    return bundle;
  }

  it("refuses a base-256 size field with exit 1, naming the entry", () => {
    const bundle = writeBundle((tar) => {
      tar[124] = 0x80; // high bit on the first size byte = base-256 encoding
      fixChecksum(tar.subarray(0, 512));
      return tar;
    });
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("non-octal size");
    expect(String(result.body.error)).toContain("a.yaml");
  });

  it("refuses a populated ustar prefix field with exit 1", () => {
    const bundle = writeBundle((tar) => {
      tar[345] = 0x78; // 'x' in the prefix field (bytes 345–500)
      fixChecksum(tar.subarray(0, 512));
      return tar;
    });
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("prefix field");
  });

  it("refuses a header cut short with exit 1 instead of ending silently", () => {
    const dir = mkdtempSync(join(tmpdir(), "studio-tar-"));
    dirs.push(dir);
    // a.yaml occupies header(512) + padded body(512) = 1024 bytes; b.yaml's
    // header starts at 1024. Keep only 100 bytes of it: a cut-short header.
    const tar = Buffer.from(
      buildStudioTar([
        { path: "a.yaml", content: "x: 1\n" },
        { path: "b.yaml", content: "y: 2\n" },
      ]),
    );
    const bundle = join(dir, "truncated.tar.gz");
    writeFileSync(bundle, gzipSync(tar.subarray(0, 1024 + 100)));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("truncated tar header");
  });

  it("refuses an archive with no end-of-archive zero blocks with exit 1", () => {
    // a.yaml = header(512) + padded body(512) = 1024 bytes; the writer appends
    // two zero blocks (1024). Strip both: the archive just runs out of entries.
    // Before the fix the read loop ended silently and the bundle was accepted.
    const bundle = writeBundle((tar) => tar.subarray(0, tar.length - 1024));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("end-of-archive");
  });

  it("refuses an archive with only one end-of-archive zero block with exit 1", () => {
    // Keep a single zero block: the marker requires two consecutive blocks.
    const bundle = writeBundle((tar) => tar.subarray(0, tar.length - 512));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("end-of-archive");
  });
});

describe("studio bundle IO hardening (review round 3)", () => {
  function tempDir(prefix: string): string {
    const dir = mkdtempSync(join(tmpdir(), prefix));
    dirs.push(dir);
    return dir;
  }

  /** A freshly exported, valid bundle plus its config and directory. */
  function bundleFixture(): { dir: string; config: string; bundle: string } {
    const config = fixture();
    const dir = dirname(config);
    const bundle = join(dir, "acme.tar.gz");
    const res = runStudioConfig(["export", "--config", config, "--out", bundle]);
    if (res.exitCode !== 0) throw new Error(String(res.body.error));
    return { dir, config, bundle };
  }

  it("parses --force / --overwrite and --help", () => {
    expect(parseStudioArgs(["export", "--force"], {}).force).toBe(true);
    expect(parseStudioArgs(["import", "--overwrite"], {}).force).toBe(true);
    expect(parseStudioArgs(["export"], {}).force).toBe(false);
    expect(parseStudioArgs(["--help"], {}).verb).toBe("help");
  });

  it("refuses a gzip bomb before the decompressed buffer can exhaust memory", () => {
    const dir = tempDir("studio-bomb-");
    const bomb = join(dir, "bomb.tar.gz");
    // 40 MiB of zeros gzips to a few tens of KiB — well past the 32 MiB cap.
    writeFileSync(bomb, gzipSync(Buffer.alloc(40 * 1024 * 1024)));
    const result = runStudioConfig(["import", "--bundle", bomb]);
    expect(result.exitCode).toBe(1);
    expect(result.body.ok).toBe(false);
    expect(String(result.body.error)).toContain("decompressed tar exceeds");
  });

  it("refuses an oversized compressed input from its stat alone", () => {
    const dir = tempDir("studio-biginput-");
    const big = join(dir, "big.tar.gz");
    writeFileSync(big, Buffer.alloc(9 * 1024 * 1024));
    const result = runStudioConfig(["import", "--bundle", big]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("compressed size limit");
  });

  it("refuses an entry flood past the tar entry-count cap", () => {
    const dir = tempDir("studio-flood-");
    const entries = Array.from({ length: 257 }, (_, i) => ({ path: `f${i}.yaml`, content: "x: 1\n" }));
    const bundle = join(dir, "flood.tar.gz");
    writeFileSync(bundle, gzipSync(Buffer.from(buildStudioTar(entries))));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("too many tar entries");
  });

  it("refuses a symlink at the import --out destination and leaves the target alone", () => {
    const { dir, bundle } = bundleFixture();
    const target = join(dir, "target.yaml");
    writeFileSync(target, "keep me\n");
    const link = join(dir, "link.yaml");
    symlinkSync(target, link);
    const result = runStudioConfig(["import", "--bundle", bundle, "--out", link]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("symlink");
    expect(readFileSync(target, "utf8")).toBe("keep me\n");
  });

  it("refuses a symlink at the export --out destination and leaves the target alone", () => {
    const { dir, config } = bundleFixture();
    const target = join(dir, "target.tar.gz");
    writeFileSync(target, "keep me\n");
    const link = join(dir, "link.tar.gz");
    symlinkSync(target, link);
    const result = runStudioConfig(["export", "--config", config, "--out", link]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("symlink");
    expect(readFileSync(target, "utf8")).toBe("keep me\n");
  });

  it("refuses import --out equal to the bundle input path", () => {
    const { bundle } = bundleFixture();
    const before = readFileSync(bundle);
    const result = runStudioConfig(["import", "--bundle", bundle, "--out", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("input path");
    expect(readFileSync(bundle)).toEqual(before);
  });

  it("refuses export --out equal to the config input path", () => {
    const { config } = bundleFixture();
    const before = readFileSync(config, "utf8");
    const result = runStudioConfig(["export", "--config", config, "--out", config]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("input path");
    expect(readFileSync(config, "utf8")).toBe(before);
  });

  it("refuses overwriting an existing export without --force and allows it with --force", () => {
    const { dir, config } = bundleFixture();
    const out = join(dir, "acme.tar.gz");
    const again = runStudioConfig(["export", "--config", config, "--out", out]);
    expect(again.exitCode).toBe(1);
    expect(String(again.body.error)).toContain("--force");
    const forced = runStudioConfig(["export", "--config", config, "--out", out, "--force"]);
    expect(forced.exitCode).toBe(0);
    expect(forced.body.sha256).toMatch(/^[a-f0-9]{64}$/);
  });

  it("refuses overwriting an existing import --out without --force and allows it with --force", () => {
    const { dir, bundle } = bundleFixture();
    const out = join(dir, "existing.yaml");
    writeFileSync(out, "old\n");
    const refused = runStudioConfig(["import", "--bundle", bundle, "--out", out]);
    expect(refused.exitCode).toBe(1);
    expect(String(refused.body.error)).toContain("--force");
    expect(readFileSync(out, "utf8")).toBe("old\n");
    const forced = runStudioConfig(["import", "--bundle", bundle, "--out", out, "--force"]);
    expect(forced.exitCode).toBe(0);
    expect(readFileSync(out, "utf8")).toContain("slug: acme");
  });

  it("writes atomically: no tmp debris, and a failed write keeps the original intact", () => {
    const { dir, bundle } = bundleFixture();
    expect(readdirSync(dir).filter((name) => name.endsWith(".tmp"))).toEqual([]);
    // A read-only directory makes the tmp write fail: exit 2, the existing
    // target untouched, and no half-written temp file left behind.
    const ro = join(dir, "ro");
    mkdirSync(ro);
    const out = join(ro, "kept.yaml");
    writeFileSync(out, "old\n");
    chmodSync(ro, 0o555);
    const result = runStudioConfig(["import", "--bundle", bundle, "--out", out, "--force"]);
    chmodSync(ro, 0o755);
    expect(result.exitCode).toBe(2);
    expect(readFileSync(out, "utf8")).toBe("old\n");
    expect(readdirSync(ro).filter((name) => name.endsWith(".tmp"))).toEqual([]);
  });

  it("a 120-char slug yields {ok:false} + exit 1 from the real CLI, no stack trace", () => {
    const dir = tempDir("studio-longslug-");
    const file = join(dir, "long.yaml");
    writeFileSync(
      file,
      `version: 1\nschema_version: 2\ndeployment:\n  slug: ${"s".repeat(120)}\n  backend:\n    type: digigraph\n`,
    );
    const result = runStudioConfig(["export", "--config", file, "--out", join(dir, "long.tar.gz")]);
    expect(result.exitCode).toBe(1);
    expect(result.body.ok).toBe(false);
    const ran = spawnSync(
      "npx",
      ["tsx", "src/cli/studio-config.ts", "export", "--config", file, "--out", join(dir, "long2.tar.gz"), "--json"],
      { cwd: resolve(__dirname, "../.."), encoding: "utf8" },
    );
    expect(ran.status).toBe(1);
    const body = JSON.parse(ran.stdout) as { ok: boolean };
    expect(body.ok).toBe(false);
    expect(ran.stderr).not.toMatch(/^\s+at /m);
  });

  it("usage/--help documents --out, --bundle, --force and the exit-code legend", () => {
    const help = runStudioConfig(["--help"]);
    expect(help.exitCode).toBe(0);
    const usage = String(help.body.usage);
    for (const token of ["--out", "--bundle", "--force", "0 ok", "1 invalid", "2 IO"]) {
      expect(usage).toContain(token);
    }
    const bad = runStudioConfig(["nope"]);
    expect(bad.exitCode).toBe(1);
    expect(String(bad.body.error)).toContain("--bundle");
    expect(String(bad.body.error)).toContain("exit codes");
  });

  it("refuses a Windows drive-letter path inside the tar", () => {
    const dir = tempDir("studio-drive-");
    const bundle = join(dir, "drive.tar.gz");
    writeFileSync(bundle, gzipSync(Buffer.from(buildStudioTar([{ path: "C:evil.yaml", content: "x: 1\n" }]))));
    const result = runStudioConfig(["import", "--bundle", bundle]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("unsafe path");
  });

  it("refuses an extends name that traverses out of the config directory", () => {
    const dir = tempDir("studio-extends-");
    const file = join(dir, "overlay.yaml");
    writeFileSync(
      file,
      "version: 1\nschema_version: 2\nextends: ../outside.yaml\ndeployment:\n  slug: acme\n  backend:\n    type: digigraph\n",
    );
    const result = runStudioConfig(["export", "--config", file, "--out", join(dir, "out.tar.gz")]);
    expect(result.exitCode).toBe(1);
    expect(String(result.body.error)).toContain("not a config name");
    // A drive-letter name passes the extends-merge check and is refused by the
    // base reader itself: it must stay inside the config directory.
    writeFileSync(
      file,
      "version: 1\nschema_version: 2\nextends: C:outside.yaml\ndeployment:\n  slug: acme\n  backend:\n    type: digigraph\n",
    );
    const drive = runStudioConfig(["export", "--config", file, "--out", join(dir, "out2.tar.gz")]);
    expect(drive.exitCode).toBe(1);
    expect(String(drive.body.error)).toContain("config directory");
  });
});
