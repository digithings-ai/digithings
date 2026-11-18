/**
 * Studio config verbs (leaf S2): get, set, unset, validate, diff.
 *
 * No TTY and no stdin. Agents call this with a config path. JSON goes to
 * stdout. Exit 0 is ok, 1 is invalid, 2 is an IO failure.
 *
 * set and unset are idempotent: a value that is already there, or a path
 * that is already absent, does not rewrite the file. A write is refused
 * when the document would no longer parse.
 */

import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { dump, load } from "js-yaml";
import { parseDigichatConfig } from "../lib/deploy-config/schema";

export type StudioExit = 0 | 1 | 2;

export type StudioOutcome = {
  exitCode: StudioExit;
  body: Record<string, unknown>;
};

const VERBS = new Set(["get", "set", "unset", "validate", "diff"]);

type Flags = {
  configPath: string | null;
  against: string | null;
  json: boolean;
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
    json: false,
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
    if (token === "--config" || token === "--against") {
      const value = rest[i + 1];
      if (!value || value.startsWith("--")) {
        flags.error = `${token} needs a path`;
        return flags;
      }
      if (token === "--config") flags.configPath = value;
      else flags.against = value;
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

function readYaml(file: string): { doc: Record<string, unknown> } | { error: StudioOutcome } {
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    return { error: fail(2, code === "ENOENT" ? `config not found: ${file}` : `cannot read ${file}`, { path: file }) };
  }
  let loaded: unknown;
  try {
    loaded = load(text);
  } catch (err) {
    return { error: fail(1, `invalid YAML: ${(err as Error).message}`, { path: file }) };
  }
  if (loaded === null || loaded === undefined) return { doc: {} };
  if (typeof loaded !== "object" || Array.isArray(loaded)) {
    return { error: fail(1, "config root must be a mapping", { path: file }) };
  }
  return { doc: loaded as Record<string, unknown> };
}

function lookup(root: unknown, parts: string[]): { found: boolean; value?: unknown; error?: string } {
  let cursor: unknown = root;
  for (const part of parts) {
    if (Array.isArray(cursor)) {
      if (!/^\d+$/.test(part)) return { found: false, error: `${part} is not an index` };
      const index = Number(part);
      if (index >= cursor.length) return { found: false };
      cursor = cursor[index];
      continue;
    }
    if (cursor === null || typeof cursor !== "object") return { found: false };
    const record = cursor as Record<string, unknown>;
    if (!Object.prototype.hasOwnProperty.call(record, part)) return { found: false };
    cursor = record[part];
  }
  return { found: true, value: cursor };
}

function parentOf(root: Record<string, unknown>, parts: string[], create: boolean): { parent: unknown; key: string } | { error: string } {
  let cursor: unknown = root;
  for (let i = 0; i < parts.length - 1; i += 1) {
    const part = parts[i];
    const next = parts[i + 1];
    const nextIsIndex = /^\d+$/.test(next);
    if (Array.isArray(cursor)) {
      if (!/^\d+$/.test(part)) return { error: `${part} is not an index` };
      const index = Number(part);
      if (index >= cursor.length) return { error: `missing ${parts.slice(0, i + 1).join(".")}` };
      cursor = cursor[index];
      continue;
    }
    if (cursor === null || typeof cursor !== "object") return { error: `cannot write under ${parts.slice(0, i).join(".")}` };
    const record = cursor as Record<string, unknown>;
    if (!Object.prototype.hasOwnProperty.call(record, part)) {
      if (!create) return { error: `missing ${parts.slice(0, i + 1).join(".")}` };
      record[part] = nextIsIndex ? [] : {};
    }
    cursor = record[part];
  }
  return { parent: cursor, key: parts[parts.length - 1] };
}

function sameValue(left: unknown, right: unknown): boolean {
  return JSON.stringify(left) === JSON.stringify(right);
}

function assign(parent: unknown, key: string, value: unknown): { changed: boolean; error?: string } {
  if (Array.isArray(parent)) {
    if (!/^\d+$/.test(key)) return { changed: false, error: `${key} is not an index` };
    const index = Number(key);
    if (index > parent.length) return { changed: false, error: `index ${key} is past the end` };
    if (index === parent.length) {
      parent.push(value);
      return { changed: true };
    }
    if (sameValue(parent[index], value)) return { changed: false };
    parent[index] = value;
    return { changed: true };
  }
  if (parent === null || typeof parent !== "object") return { changed: false, error: "cannot write there" };
  const record = parent as Record<string, unknown>;
  if (Object.prototype.hasOwnProperty.call(record, key) && sameValue(record[key], value)) return { changed: false };
  record[key] = value;
  return { changed: true };
}

function remove(parent: unknown, key: string): { changed: boolean; error?: string } {
  if (Array.isArray(parent)) {
    if (!/^\d+$/.test(key)) return { changed: false, error: `${key} is not an index` };
    const index = Number(key);
    if (index >= parent.length) return { changed: false };
    parent.splice(index, 1);
    return { changed: true };
  }
  if (parent === null || typeof parent !== "object") return { changed: false };
  const record = parent as Record<string, unknown>;
  if (!Object.prototype.hasOwnProperty.call(record, key)) return { changed: false };
  delete record[key];
  return { changed: true };
}

function render(doc: Record<string, unknown>): string {
  const text = dump(doc, { noRefs: true, lineWidth: 100, sortKeys: false });
  return text.endsWith("\n") ? text : `${text}\n`;
}

function persist(file: string, doc: Record<string, unknown>): StudioOutcome | null {
  try {
    parseDigichatConfig(doc, file);
  } catch (err) {
    return fail(1, (err as Error).message, { path: file });
  }
  try {
    writeFileSync(file, render(doc), "utf8");
  } catch {
    return fail(2, `cannot write ${file}`, { path: file });
  }
  return null;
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

export function runStudioConfig(argv: string[], env: NodeJS.ProcessEnv = process.env): StudioOutcome {
  const flags = parseStudioArgs(argv, env);
  if (flags.error) return fail(1, flags.error);
  if (!flags.verb || !VERBS.has(flags.verb)) {
    return fail(1, "usage: config <get|set|unset|validate|diff> [--config path] [--json]");
  }
  if (!flags.configPath) return fail(1, "missing config path: pass --config or set DIGICHAT_CONFIG_PATH");
  const file = resolve(flags.configPath);
  const loaded = readYaml(file);
  if ("error" in loaded) return loaded.error;
  const doc = loaded.doc;

  if (flags.verb === "validate") {
    if (flags.positionals.length !== 0) return fail(1, "validate takes no path");
    try {
      const parsed = parseDigichatConfig(doc, file);
      return ok({ verb: "validate", path: file, schema_version: parsed.schema_version ?? null });
    } catch (err) {
      return fail(1, (err as Error).message, { path: file });
    }
  }

  if (flags.verb === "diff") {
    if (!flags.against) return fail(1, "diff needs --against <path>");
    const other = readYaml(resolve(flags.against));
    if ("error" in other) return other.error;
    return ok({ verb: "diff", path: file, against: resolve(flags.against), changes: diffDocs(doc, other.doc) });
  }

  const pathArg = flags.positionals[0];
  const parts = pathArg ? partsOf(pathArg) : null;
  if (!parts) return fail(1, "path must be dotted keys, such as deployment.chrome.title");

  if (flags.verb === "get") {
    if (flags.positionals.length !== 1) return fail(1, "get takes one path");
    const found = lookup(doc, parts);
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
    const located = parentOf(doc, parts, true);
    if ("error" in located) return fail(1, located.error);
    const written = assign(located.parent, located.key, value);
    if (written.error) return fail(1, written.error);
    if (!written.changed) return ok({ verb: "set", path: pathArg, changed: false });
    const refused = persist(file, doc);
    if (refused) return refused;
    return ok({ verb: "set", path: pathArg, changed: true });
  }

  if (flags.positionals.length !== 1) return fail(1, "unset takes one path");
  const located = parentOf(doc, parts, false);
  if ("error" in located) return ok({ verb: "unset", path: pathArg, changed: false });
  const removed = remove(located.parent, located.key);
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
  const outcome = runStudioConfig(argv);
  process.stdout.write(formatStudioOutcome(outcome, compact));
  process.exit(outcome.exitCode);
}
