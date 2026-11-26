/**
 * Studio config verbs (leaf S2): get, set, unset, validate, diff.
 * Studio bundle verbs (leaf S3): export, import.
 *
 * No TTY and no stdin. Agents call this with a config path (or, for import, a
 * bundle path). JSON goes to stdout. Exit 0 is ok, 1 is invalid, 2 is an IO
 * failure. Every failure is a JSON body with ok:false — never a stack trace.
 *
 * get and diff read the raw overlay. validate, set and unset check the
 * document after `extends` expansion. set and unset edit that raw file with
 * the YAML document API so comments stay, and they rename a temp file in the
 * same directory into place after copying the original file mode. A value that
 * is already there, or a path that
 * is already absent, does not rewrite the file. A write is refused when the
 * expanded document would no longer parse.
 *
 * The bundle verbs are a thin shell over app/(devkit)/devkit/devkit-export.ts:
 * this module reads and writes files and gzips the tar, and every transform
 * (canonical document, secret refusal, tar bytes, schema validation) lives
 * there.
 *
 * Bundle IO is fail-closed and bounded:
 * - the compressed input file is capped at MAX_BUNDLE_INPUT_BYTES (8 MiB) and
 *   the gunzip output at MAX_BUNDLE_TAR_BYTES (32 MiB, zlib maxOutputLength),
 *   so a gzip bomb is refused before it can exhaust memory;
 * - the tar reader caps entries at STUDIO_MAX_FILES (256) and total
 *   uncompressed content at STUDIO_MAX_CONTENT_BYTES (16 MiB), and refuses
 *   duplicate paths; the manifest listing is cross-checked against the tar
 *   both ways (see devkit-export.ts);
 * - export and import writes go through the same tmp + rename atomic path as
 *   set/unset. A symlink (or any non-file) at the destination is refused, an
 *   --out equal to the input path is refused, and an existing file is only
 *   replaced with an explicit --force.
 *
 * Leak-refusal limits (accepted, fail-closed everywhere else): the scan covers
 * raw, percent-encoded, base64 (standard and URL-safe) and hex (upper- and
 * lower-case) copies of every registered secret, including block-scalar lines,
 * spaced copies that straddle a YAML fold, and short values on exact token
 * boundaries. These evasions ship: case-changed copies, reversed copies, a
 * zero-width character inserted in the value, HTML-entity copies, form
 * `+`-encoded spaces, a separator inserted mid-value, a secret split across two
 * keys (undetectable by any substring scan), and any transformation not listed
 * here. A 1-3 char registered value is not a real secret: it refuses only on an
 * exact standalone token match elsewhere (so `token: '1'` refuses any bundle,
 * because `version: 1` is always present) — an accepted false positive under the
 * refuse decision, with the colliding line named in the error.
 */

import { createHash } from "node:crypto";
import {
  chmodSync,
  existsSync,
  lstatSync,
  readFileSync,
  realpathSync,
  renameSync,
  statSync,
  unlinkSync,
  writeFileSync,
} from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import { gzipSync, gunzipSync } from "node:zlib";
import { load as loadYaml } from "js-yaml";
import { isMap, isSeq, parseDocument, type Document, type Node } from "yaml";
import {
  buildStudioBundle,
  importStudioBundle,
  referencedStudioSkins,
  type StudioAsset,
} from "../app/(devkit)/devkit/devkit-export";
import { expandDigichatDocument } from "../lib/deploy-config/loader";
import { parseDigichatConfig } from "../lib/deploy-config/schema";
import { composeUp, hasComposeEngine, runStudioDeploy, type StudioDeployDeps } from "./studio-deploy";

export type StudioExit = 0 | 1 | 2;

export type StudioOutcome = {
  exitCode: StudioExit;
  body: Record<string, unknown>;
};

const VERBS = new Set(["get", "set", "unset", "validate", "diff"]);
const BUNDLE_VERBS = new Set(["export", "import"]);
const DEPLOY_VERBS = new Set(["preview", "deploy"]);

/** Compressed bundle input cap: a config + skins bundle is a few KiB gzipped. */
const MAX_BUNDLE_INPUT_BYTES = 8 * 1024 * 1024;
/** Decompressed tar cap, enforced by zlib before the whole buffer exists. */
const MAX_BUNDLE_TAR_BYTES = 32 * 1024 * 1024;

const USAGE = [
  "usage: studio config <get|set|unset|validate|diff> [--config <path>] [--against <path>] [--json]",
  "       studio export --config <path> [--out <bundle.tar.gz>] [--force] [--json]",
  "       studio import --bundle <bundle.tar.gz> [--out <config.yaml>] [--force] [--json]",
  "       studio preview|deploy [--config <path>] [--out <compose.yaml>] [--force] [--json]",
  "  --out defaults to <slug>.tar.gz in the working directory for export; import writes only with --out.",
  "  --force replaces an existing output file; without it an existing file, a symlink, or --out equal to the input is refused.",
  "  preview starts the compose project after writing it. deploy only writes the file. A same-content file is left as-is.",
  "exit codes: 0 ok, 1 invalid, 2 IO failure",
].join("\n");

type Flags = {
  configPath: string | null;
  against: string | null;
  outPath: string | null;
  bundlePath: string | null;
  json: boolean;
  force: boolean;
  verb: string | null;
  positionals: string[];
  error: string | null;
};

function fail(exitCode: StudioExit, error: string, extra: Record<string, unknown> = {}): StudioOutcome {
  return { exitCode, body: { ok: false, error, ...extra } };
}

function ok(body: Record<string, unknown>): StudioOutcome {
  return { exitCode: 0, body: { ok: true, ...body } };
}

export function parseStudioArgs(argv: string[], env: NodeJS.ProcessEnv): Flags {
  const flags: Flags = {
    configPath: env.DIGICHAT_CONFIG_PATH?.trim() || null,
    against: null,
    outPath: null,
    bundlePath: null,
    json: false,
    force: false,
    verb: null,
    positionals: [],
    error: null,
  };
  const args = argv[0] === "studio" ? argv.slice(1) : argv;
  const rest = args[0] === "config" ? args.slice(1) : args;
  for (let i = 0; i < rest.length; i += 1) {
    const token = rest[i];
    if (token === "--json") {
      flags.json = true;
      continue;
    }
    if (token === "--force" || token === "--overwrite") {
      flags.force = true;
      continue;
    }
    if (token === "--help" || token === "-h") {
      flags.verb = "help";
      continue;
    }
    if (
      token === "--config" ||
      token === "--against" ||
      token === "--out" ||
      token === "--bundle"
    ) {
      const value = rest[i + 1];
      if (!value || value.startsWith("--")) {
        flags.error = `${token} needs a path`;
        return flags;
      }
      if (token === "--config") flags.configPath = value;
      else if (token === "--against") flags.against = value;
      else if (token === "--out") flags.outPath = value;
      else flags.bundlePath = value;
      i += 1;
      continue;
    }
    if (token.startsWith("--")) {
      flags.error = `unknown flag ${token}`;
      return flags;
    }
    if (!flags.verb) {
      flags.verb = token;
      continue;
    }
    flags.positionals.push(token);
  }
  return flags;
}

function partsOf(path: string): string[] | null {
  if (!path || path.startsWith(".") || path.endsWith(".") || path.includes("..")) return null;
  const parts = path.split(".");
  if (parts.some((part) => part === "" || part === "__proto__" || part === "prototype" || part === "constructor")) {
    return null;
  }
  return parts;
}

function jsonValue(node: unknown): unknown {
  if (node !== null && typeof node === "object" && "toJSON" in node && typeof node.toJSON === "function") {
    return node.toJSON();
  }
  return node;
}

function sameValue(left: unknown, right: unknown): boolean {
  return JSON.stringify(left) === JSON.stringify(right);
}

function readDocument(file: string): { doc: Document } | { error: StudioOutcome } {
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    return { error: fail(2, code === "ENOENT" ? `config not found: ${file}` : `cannot read ${file}`, { path: file }) };
  }
  const doc = parseDocument(text);
  if (doc.errors.length > 0) {
    return { error: fail(1, `invalid YAML: ${doc.errors[0].message}`, { path: file }) };
  }
  if (doc.contents != null && !isMap(doc.contents)) {
    return { error: fail(1, "config root must be a mapping", { path: file }) };
  }
  return { doc };
}

function plainRecord(doc: Document, file: string): { record: Record<string, unknown> } | { error: StudioOutcome } {
  let plain: unknown;
  try {
    plain = doc.toJS();
  } catch (err) {
    return { error: fail(1, `invalid YAML: ${(err as Error).message}`, { path: file }) };
  }
  if (plain == null) return { record: {} };
  if (typeof plain !== "object" || Array.isArray(plain)) {
    return { error: fail(1, "config root must be a mapping", { path: file }) };
  }
  return { record: plain as Record<string, unknown> };
}

function checkedConfig(doc: Document, file: string): { schemaVersion: unknown } | { error: StudioOutcome } {
  const plain = plainRecord(doc, file);
  if ("error" in plain) return plain;
  try {
    const parsed = parseDigichatConfig(expandDigichatDocument(plain.record), file);
    return { schemaVersion: parsed.schema_version ?? null };
  } catch (err) {
    return { error: fail(1, (err as Error).message, { path: file }) };
  }
}

function rootCollection(doc: Document): Node | null {
  if (doc.contents == null) {
    const created = doc.createNode({});
    doc.contents = created;
  }
  return isMap(doc.contents) || isSeq(doc.contents) ? doc.contents : null;
}

function lookup(root: Node, parts: string[]): { found: boolean; value?: unknown; error?: string } {
  let cursor: unknown = root;
  for (const part of parts) {
    if (isSeq(cursor)) {
      if (!/^\d+$/.test(part)) return { found: false, error: `${part} is not an index` };
      const index = Number(part);
      if (index >= cursor.items.length) return { found: false };
      cursor = cursor.get(index, true);
      continue;
    }
    if (!isMap(cursor)) return { found: false };
    if (!cursor.has(part)) return { found: false };
    cursor = cursor.get(part, true);
  }
  return { found: true, value: jsonValue(cursor) };
}

function setPath(doc: Document, parts: string[], value: unknown): { changed: boolean; error?: string } {
  let cursor = rootCollection(doc);
  if (!isMap(cursor)) return { changed: false, error: "config root must be a mapping" };
  for (let i = 0; i < parts.length - 1; i += 1) {
    const part = parts[i];
    const nextIsIndex = /^\d+$/.test(parts[i + 1]);
    if (isSeq(cursor)) {
      if (!/^\d+$/.test(part)) return { changed: false, error: `${part} is not an index` };
      const index = Number(part);
      if (index >= cursor.items.length) return { changed: false, error: `missing ${parts.slice(0, i + 1).join(".")}` };
      const child: unknown = cursor.get(index, true);
      if (isMap(child) || isSeq(child)) {
        cursor = child;
        continue;
      }
      const created = doc.createNode(nextIsIndex ? [] : {});
      cursor.set(index, created);
      if (!isMap(created) && !isSeq(created)) return { changed: false, error: "cannot write there" };
      cursor = created;
      continue;
    }
    if (!isMap(cursor)) return { changed: false, error: `cannot write under ${parts.slice(0, i).join(".")}` };
    const existing: unknown = cursor.has(part) ? cursor.get(part, true) : undefined;
    if (isMap(existing) || isSeq(existing)) {
      cursor = existing;
      continue;
    }
    if (existing !== undefined && !nextIsIndex) {
      return { changed: false, error: `cannot write under ${parts.slice(0, i + 1).join(".")}` };
    }
    const created = doc.createNode(nextIsIndex ? [] : {});
    cursor.set(part, created);
    if (!isMap(created) && !isSeq(created)) return { changed: false, error: "cannot write there" };
    cursor = created;
  }
  const key = parts[parts.length - 1];
  const node = doc.createNode(value);
  if (isSeq(cursor)) {
    if (!/^\d+$/.test(key)) return { changed: false, error: `${key} is not an index` };
    const index = Number(key);
    if (index > cursor.items.length) return { changed: false, error: `index ${key} is past the end` };
    if (index < cursor.items.length && sameValue(jsonValue(cursor.get(index, true)), value)) {
      return { changed: false };
    }
    cursor.set(index, node);
    return { changed: true };
  }
  if (!isMap(cursor)) return { changed: false, error: "cannot write there" };
  if (cursor.has(key) && sameValue(jsonValue(cursor.get(key, true)), value)) return { changed: false };
  cursor.set(key, node);
  return { changed: true };
}

function unsetPath(doc: Document, parts: string[]): { changed: boolean; error?: string } {
  if (!isMap(doc.contents) && !isSeq(doc.contents)) return { changed: false };
  let cursor: Node = doc.contents;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const part = parts[i];
    if (isSeq(cursor)) {
      if (!/^\d+$/.test(part)) return { changed: false, error: `${part} is not an index` };
      const index = Number(part);
      if (index >= cursor.items.length) return { changed: false };
      const child: unknown = cursor.get(index, true);
      if (!isMap(child) && !isSeq(child)) return { changed: false };
      cursor = child;
      continue;
    }
    if (!isMap(cursor) || !cursor.has(part)) return { changed: false };
    const child: unknown = cursor.get(part, true);
    if (!isMap(child) && !isSeq(child)) return { changed: false };
    cursor = child;
  }
  const key = parts[parts.length - 1];
  if (isSeq(cursor)) {
    if (!/^\d+$/.test(key)) return { changed: false, error: `${key} is not an index` };
    const index = Number(key);
    if (index >= cursor.items.length) return { changed: false };
    cursor.delete(index);
    return { changed: true };
  }
  if (!isMap(cursor) || !cursor.has(key)) return { changed: false };
  cursor.delete(key);
  return { changed: true };
}

function writeAtomic(file: string, text: string): StudioOutcome | null {
  const body = text.endsWith("\n") ? text : `${text}\n`;
  let mode: number;
  try {
    mode = statSync(file).mode & 0o777;
  } catch {
    return fail(2, `cannot write ${file}`, { path: file });
  }
  const tmp = join(dirname(file), `.${basename(file)}.${process.pid}.${Date.now()}.tmp`);
  try {
    writeFileSync(tmp, body, "utf8");
    chmodSync(tmp, mode);
    renameSync(tmp, file);
    return null;
  } catch {
    try {
      unlinkSync(tmp);
    } catch {
      // The temp file was never created, or it was already renamed.
    }
    return fail(2, `cannot write ${file}`, { path: file });
  }
}

function persist(file: string, doc: Document): StudioOutcome | null {
  const checked = checkedConfig(doc, file);
  if ("error" in checked) return checked.error;
  return writeAtomic(file, doc.toString());
}

/**
 * Write guard for bundle outputs (export's .tar.gz, import's --out). Refuses:
 * - an --out equal to the input path (resolve-equal, or realpath-equal when
 *   both exist — a symlinked alias of the input is the same file);
 * - a symlink or any non-file at the destination (lstat, never follow);
 * - an existing file without an explicit --force.
 * A refusal is exit 1 (an invalid request); an access error is exit 2.
 */
function guardWriteTarget(out: string, force: boolean, inputPath: string | null): StudioOutcome | null {
  if (inputPath && out === inputPath) {
    return fail(1, `refusing to write ${out}: --out equals the input path`, { path: out });
  }
  let existing;
  try {
    existing = lstatSync(out);
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    if (code !== "ENOENT") return fail(2, `cannot access ${out}`, { path: out });
    return null;
  }
  if (existing.isSymbolicLink()) {
    return fail(1, `refusing to write through a symlink: ${out}`, { path: out });
  }
  if (!existing.isFile()) {
    return fail(1, `refusing to overwrite a non-file destination: ${out}`, { path: out });
  }
  if (inputPath) {
    try {
      if (realpathSync(out) === realpathSync(inputPath)) {
        return fail(1, `refusing to write ${out}: --out is the input path`, { path: out });
      }
    } catch {
      // Either path vanished between the checks; the rename below decides.
    }
  }
  if (!force) {
    return fail(1, `refusing to overwrite ${out} — pass --force to replace it`, { path: out });
  }
  return null;
}

/**
 * Guarded atomic bundle write: the same tmp-file + renameSync path as
 * set/unset, so a reader never sees a half-written bundle and a planted
 * symlink is replaced, never followed. Keeps the existing file's mode when
 * replacing one; new files are 0644.
 */
function writeBundleOutput(
  out: string,
  data: Uint8Array | string,
  force: boolean,
  inputPath: string | null,
): StudioOutcome | null {
  const guarded = guardWriteTarget(out, force, inputPath);
  if (guarded) return guarded;
  let mode = 0o644;
  try {
    mode = statSync(out).mode & 0o777;
  } catch {
    // A new file: the default mode stands.
  }
  const tmp = join(dirname(out), `.${basename(out)}.${process.pid}.${Date.now()}.tmp`);
  try {
    writeFileSync(tmp, data);
    chmodSync(tmp, mode);
    renameSync(tmp, out);
    return null;
  } catch {
    try {
      unlinkSync(tmp);
    } catch {
      // The temp file was never created, or it was already renamed.
    }
    return fail(2, `cannot write ${out}`, { path: out });
  }
}

function flatten(value: unknown, prefix: string, out: Map<string, unknown>): void {
  if (Array.isArray(value)) {
    value.forEach((item, index) => flatten(item, prefix ? `${prefix}.${index}` : String(index), out));
    if (value.length === 0) out.set(prefix, []);
    return;
  }
  if (value !== null && typeof value === "object") {
    const entries = Object.entries(value as Record<string, unknown>);
    if (entries.length === 0 && prefix) out.set(prefix, {});
    for (const [key, child] of entries) flatten(child, prefix ? `${prefix}.${key}` : key, out);
    return;
  }
  if (prefix) out.set(prefix, value);
}

function diffDocs(left: Record<string, unknown>, right: Record<string, unknown>): Array<Record<string, unknown>> {
  const a = new Map<string, unknown>();
  const b = new Map<string, unknown>();
  flatten(left, "", a);
  flatten(right, "", b);
  const keys = [...new Set([...a.keys(), ...b.keys()])].sort();
  const changes: Array<Record<string, unknown>> = [];
  for (const key of keys) {
    const before = a.has(key) ? a.get(key) : undefined;
    const after = b.has(key) ? b.get(key) : undefined;
    if (!a.has(key)) changes.push({ path: key, before: null, after });
    else if (!b.has(key)) changes.push({ path: key, before, after: null });
    else if (!sameValue(before, after)) changes.push({ path: key, before, after });
  }
  return changes;
}

/**
 * Where an `extends:` base may live, for an export that has to inline it.
 * First the overlay's own directory (the local convention), then the digichat
 * config dir and the working directory (`apps/digichat` runs the CLI).
 */
function baseCandidates(configPath: string): string[] {
  const dirs = [dirname(resolve(configPath)), join(process.cwd(), "config"), process.cwd()];
  return [...new Set(dirs)];
}

function readBaseReader(configPath: string): (name: string) => unknown {
  const dirs = baseCandidates(configPath);
  return (name) => {
    // An extends name stays inside the config dirs: no traversal, no absolute
    // roots, no backslashes, no Windows drive letters.
    if (name.includes("..") || name.startsWith("/") || name.includes("\\") || /^[A-Za-z]:/.test(name)) {
      throw new Error(`extends name '${name}' must stay inside the config directory`);
    }
    const file = name.endsWith(".yaml") || name.endsWith(".yml") ? name : `${name}.yaml`;
    for (const dir of dirs) {
      const candidate = join(dir, file);
      if (!existsSync(candidate)) continue;
      try {
        return loadYaml(readFileSync(candidate, "utf8"));
      } catch (err) {
        throw new Error(`${candidate}: invalid YAML: ${(err as Error).message.split("\n")[0]}`);
      }
    }
    throw new Error(`not found (looked in ${dirs.join(", ")})`);
  };
}

/** Skin example directories, in the order they are probed. */
function skinDirs(configPath: string): string[] {
  const dirs = [
    join(process.cwd(), "config/examples/skins"),
    join(dirname(resolve(configPath)), "skins"),
  ];
  return [...new Set(dirs)];
}

/** Read the skin files the document references, as bundle assets. */
function skinAssets(configPath: string, text: string): StudioAsset[] {
  const dirs = skinDirs(configPath);
  const assets: StudioAsset[] = [];
  for (const skin of referencedStudioSkins(text)) {
    const source = dirs.map((dir) => join(dir, `${skin}.yaml`)).find((file) => existsSync(file));
    if (!source) continue;
    assets.push({ path: `skins/${skin}.yaml`, content: readFileSync(source, "utf8") });
  }
  return assets;
}

function runStudioExport(flags: Flags): StudioOutcome {
  if (!flags.configPath) {
    return fail(1, "missing config path: pass --config or set DIGICHAT_CONFIG_PATH");
  }
  const file = resolve(flags.configPath);
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    return fail(2, code === "ENOENT" ? `config not found: ${file}` : `cannot read ${file}`, {
      path: file,
    });
  }
  const built = buildStudioBundle({
    text,
    source: file,
    readBase: readBaseReader(file),
    assets: skinAssets(file, text),
  });
  if (!built.ok) return fail(1, built.error);

  const out = resolve(flags.outPath ?? `${built.bundle.slug}.tar.gz`);
  const gzipped = gzipSync(Buffer.from(built.bundle.tar), { level: 9 });
  const written = writeBundleOutput(out, gzipped, flags.force, file);
  if (written) return written;
  return ok({
    verb: "export",
    path: out,
    slug: built.bundle.slug,
    schema_version: built.bundle.manifest.schema_version,
    files: built.bundle.manifest.files,
    skins: built.bundle.skins,
    secrets: built.bundle.secrets,
    bytes: gzipped.length,
    sha256: createHash("sha256").update(gzipped).digest("hex"),
  });
}

function runStudioImport(flags: Flags): StudioOutcome {
  if (!flags.bundlePath) return fail(1, "missing bundle: pass --bundle <bundle.tar.gz>");
  const bundlePath = resolve(flags.bundlePath);
  let raw: Buffer;
  try {
    // Cap the compressed input before reading it: a hostile multi-GB file is
    // refused from its stat alone, never loaded into memory.
    const size = statSync(bundlePath).size;
    if (size > MAX_BUNDLE_INPUT_BYTES) {
      return fail(
        1,
        `invalid bundle ${bundlePath}: input is ${size} bytes, over the ${MAX_BUNDLE_INPUT_BYTES}-byte compressed size limit`,
        { path: bundlePath },
      );
    }
    raw = readFileSync(bundlePath);
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    return fail(
      2,
      code === "ENOENT" ? `bundle not found: ${bundlePath}` : `cannot read ${bundlePath}`,
      {
        path: bundlePath,
      },
    );
  }
  let tar: Uint8Array;
  try {
    // maxOutputLength refuses a gzip bomb inside zlib, before the decompressed
    // buffer grows past the cap.
    tar = new Uint8Array(gunzipSync(raw, { maxOutputLength: MAX_BUNDLE_TAR_BYTES }));
  } catch (err) {
    const message = (err as Error).message;
    if ((err as NodeJS.ErrnoException).code === "ERR_BUFFER_TOO_LARGE" || /maxOutputLength/i.test(message)) {
      return fail(
        1,
        `invalid bundle ${bundlePath}: decompressed tar exceeds the ${MAX_BUNDLE_TAR_BYTES}-byte limit (gzip bomb refused)`,
        { path: bundlePath },
      );
    }
    return fail(1, `invalid bundle ${bundlePath}: not gzip: ${message}`, {
      path: bundlePath,
    });
  }
  const imported = importStudioBundle(tar, bundlePath);
  if (!imported.ok) return fail(1, imported.error, { path: bundlePath });

  const out = flags.outPath ? resolve(flags.outPath) : null;
  if (out) {
    const written = writeBundleOutput(out, imported.configYaml, flags.force, bundlePath);
    if (written) return written;
  }
  return ok({
    verb: "import",
    bundle: bundlePath,
    slug: imported.slug,
    schema_version: imported.schemaVersion,
    config: imported.configPath,
    out,
    files: imported.files.map((entry) => entry.path),
  });
}

export function runStudioConfig(
  argv: string[],
  env: NodeJS.ProcessEnv = process.env,
  deps?: StudioDeployDeps,
): StudioOutcome {
  const flags = parseStudioArgs(argv, env);
  if (flags.error) return fail(1, flags.error);
  if (flags.verb === "help") return ok({ verb: "help", usage: USAGE });
  if (DEPLOY_VERBS.has(flags.verb ?? "")) return runStudioDeploy(argv, env, deps);
  if (!flags.verb || (!VERBS.has(flags.verb) && !BUNDLE_VERBS.has(flags.verb))) {
    return fail(1, USAGE);
  }
  // The bundle verbs honour the exit contract on EVERY path: an unexpected
  // throw becomes {ok:false} JSON with exit 1, never a stack trace.
  try {
    if (flags.verb === "export") return runStudioExport(flags);
    if (flags.verb === "import") return runStudioImport(flags);
  } catch (err) {
    return fail(1, `unexpected failure: ${(err as Error).message}`);
  }
  if (!flags.configPath)
    return fail(1, "missing config path: pass --config or set DIGICHAT_CONFIG_PATH");
  const file = resolve(flags.configPath);
  const loaded = readDocument(file);
  if ("error" in loaded) return loaded.error;
  const doc = loaded.doc;

  if (flags.verb === "validate") {
    if (flags.positionals.length !== 0) return fail(1, "validate takes no path");
    const checked = checkedConfig(doc, file);
    if ("error" in checked) return checked.error;
    return ok({ verb: "validate", path: file, schema_version: checked.schemaVersion });
  }

  if (flags.verb === "diff") {
    if (!flags.against) return fail(1, "diff needs --against <path>");
    const against = resolve(flags.against);
    const other = readDocument(against);
    if ("error" in other) return other.error;
    const left = plainRecord(doc, file);
    if ("error" in left) return left.error;
    const right = plainRecord(other.doc, against);
    if ("error" in right) return right.error;
    return ok({ verb: "diff", path: file, against, changes: diffDocs(left.record, right.record) });
  }

  const pathArg = flags.positionals[0];
  const parts = pathArg ? partsOf(pathArg) : null;
  if (!parts) return fail(1, "path must be dotted keys, such as deployment.chrome.title");
  const root = rootCollection(doc);
  if (!isMap(root)) return fail(1, "config root must be a mapping", { path: file });

  if (flags.verb === "get") {
    if (flags.positionals.length !== 1) return fail(1, "get takes one path");
    const found = lookup(root, parts);
    if (found.error) return fail(1, found.error, { path: pathArg });
    if (!found.found) return fail(1, `missing ${pathArg}`, { path: pathArg });
    return ok({ verb: "get", path: pathArg, value: found.value });
  }

  if (flags.verb === "set") {
    if (flags.positionals.length !== 2) return fail(1, "set takes a path and one JSON value");
    let value: unknown;
    try {
      value = JSON.parse(flags.positionals[1]);
    } catch {
      return fail(1, "set value must be JSON");
    }
    const written = setPath(doc, parts, value);
    if (written.error) return fail(1, written.error);
    if (!written.changed) return ok({ verb: "set", path: pathArg, changed: false });
    const refused = persist(file, doc);
    if (refused) return refused;
    return ok({ verb: "set", path: pathArg, changed: true });
  }

  if (flags.positionals.length !== 1) return fail(1, "unset takes one path");
  const removed = unsetPath(doc, parts);
  if (removed.error) return fail(1, removed.error);
  if (!removed.changed) return ok({ verb: "unset", path: pathArg, changed: false });
  const refused = persist(file, doc);
  if (refused) return refused;
  return ok({ verb: "unset", path: pathArg, changed: true });
}

export function formatStudioOutcome(outcome: StudioOutcome, compact: boolean): string {
  return `${JSON.stringify(outcome.body, null, compact ? undefined : 2)}\n`;
}

function isDirectRun(): boolean {
  const entry = process.argv[1] ?? "";
  return entry.endsWith("studio-config.ts") || entry.endsWith("studio-config.js");
}

if (isDirectRun()) {
  const argv = process.argv.slice(2);
  const compact = argv.includes("--json");
  const outcome = runStudioConfig(argv, process.env, {
    engineAvailable: hasComposeEngine,
    composeUp,
  });
  process.stdout.write(formatStudioOutcome(outcome, compact));
  process.exit(outcome.exitCode);
}
