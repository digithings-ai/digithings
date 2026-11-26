/**
 * Studio deploy verbs (leaf S4): preview and deploy.
 *
 * Wired through the studio entry in studio-config.ts, so `npm run studio`
 * still runs that one file. No TTY and no stdin: agents call this with a config
 * path (or DIGICHAT_CONFIG_PATH), and JSON goes to stdout. Exit 0 is ok, 1 is
 * invalid, 2 is an IO failure or a missing container engine. Every failure is
 * a JSON body with ok:false — never a stack trace.
 *
 * Both verbs generate a local compose file by extending buildComposeBundle:
 * the image is the pinned ghcr.io/digithings-ai/digichat tag from this app's
 * package.json version, the config is a read-only bind mount (mount-first),
 * and a skins directory is mounted the same way when one is found. Nothing is
 * baked or published by the CLI. A config that does not parse, or that still
 * holds a REPLACE- placeholder, is refused before any file is written.
 *
 * `preview` then starts that file with `docker compose up -d --no-build`.
 * `deploy` only writes it and does not need a container engine. The engine
 * probe and the up runner are injected: unit tests omit them and never touch
 * a container. The CLI entry passes both. A missing engine is exit 2 for
 * preview and writes nothing. A same-content compose file is left in place;
 * a different file still needs --force.
 */

import { spawnSync } from "node:child_process";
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
import { load as loadYaml } from "js-yaml";
import { buildStudioCompose } from "../app/(devkit)/devkit/devkit-export";
import pkg from "../../package.json";
import type { StudioExit, StudioOutcome } from "./studio-config";

export type { StudioExit, StudioOutcome } from "./studio-config";

export type StudioDeployDeps = {
  /** Injected only by the CLI entry; omitted in tests so no engine is touched. */
  engineAvailable?: () => boolean;
  /**
   * `preview` only. The CLI entry passes composeUp. Tests pass a fake.
   * Omitted, and with no engine probe, preview writes the file and does not boot.
   */
  composeUp?: (composeFile: string) => { status: number; error?: string };
  /** Working directory for the skins probe. Tests pass a fixture root. */
  cwd?: string;
};

const DEPLOY_USAGE = [
  "usage: studio preview|deploy [--config <path>] [--out <compose.yaml>] [--force] [--json]",
  "  --config defaults to DIGICHAT_CONFIG_PATH. --out defaults to <slug>.compose.yaml in the working directory.",
  "  preview writes the compose file and starts it. deploy only writes the file. No image is built or published.",
  "  A file that already matches is left as-is. A different file still needs --force.",
  "exit codes: 0 ok, 1 invalid, 2 IO failure, or a missing container engine on preview",
].join("\n");

type DeployFlags = {
  configPath: string | null;
  outPath: string | null;
  json: boolean;
  force: boolean;
  verb: string | null;
  error: string | null;
};

function fail(exitCode: StudioExit, error: string, extra: Record<string, unknown> = {}): StudioOutcome {
  return { exitCode, body: { ok: false, error, ...extra } };
}

function ok(body: Record<string, unknown>): StudioOutcome {
  return { exitCode: 0, body: { ok: true, ...body } };
}

export function parseDeployArgs(argv: string[], env: NodeJS.ProcessEnv): DeployFlags {
  const flags: DeployFlags = {
    configPath: env.DIGICHAT_CONFIG_PATH?.trim() || null,
    outPath: null,
    json: false,
    force: false,
    verb: null,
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
    if (token === "--config" || token === "--out") {
      const value = rest[i + 1];
      if (!value || value.startsWith("--")) {
        flags.error = `${token} needs a path`;
        return flags;
      }
      if (token === "--config") flags.configPath = value;
      else flags.outPath = value;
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
    flags.error = `unexpected argument ${token}`;
    return flags;
  }
  return flags;
}

/** Resolve an `extends:` base from the config's own directory, then cwd/config and cwd. */
function readBaseReader(configPath: string, cwd: string): (name: string) => unknown {
  const dirs = [dirname(resolve(configPath)), join(cwd, "config"), cwd];
  const unique = [...new Set(dirs)];
  return (name) => {
    if (name.includes("..") || name.startsWith("/") || name.includes("\\") || /^[A-Za-z]:/.test(name)) {
      throw new Error(`extends name '${name}' must stay inside the config directory`);
    }
    const file = name.endsWith(".yaml") || name.endsWith(".yml") ? name : `${name}.yaml`;
    for (const dir of unique) {
      const candidate = join(dir, file);
      if (!existsSync(candidate)) continue;
      try {
        return loadYaml(readFileSync(candidate, "utf8"));
      } catch (err) {
        throw new Error(`${candidate}: invalid YAML: ${(err as Error).message.split("\n")[0]}`);
      }
    }
    throw new Error(`not found (looked in ${unique.join(", ")})`);
  };
}

function writeAtomic(file: string, text: string): StudioOutcome | null {
  const body = text.endsWith("\n") ? text : `${text}\n`;
  let mode = 0o644;
  try {
    mode = statSync(file).mode & 0o777;
  } catch {
    // A new file keeps the default mode.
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

/** Atomic, guarded write: never follows a symlink, never clobbers without --force. */
function writeComposeOutput(
  out: string,
  text: string,
  force: boolean,
  inputPath: string,
): StudioOutcome | null {
  if (resolve(out) === resolve(inputPath)) {
    return fail(1, `refusing to write ${out}: --out equals the config path`, { path: out });
  }
  let existing;
  try {
    existing = lstatSync(out);
  } catch (err) {
    const code = (err as NodeJS.ErrnoException).code;
    if (code !== "ENOENT") return fail(2, `cannot access ${out}`, { path: out });
    return writeAtomic(out, text);
  }
  if (existing.isSymbolicLink()) {
    return fail(1, `refusing to write through a symlink: ${out}`, { path: out });
  }
  if (!existing.isFile()) {
    return fail(1, `refusing to overwrite a non-file destination: ${out}`, { path: out });
  }
  try {
    if (realpathSync(out) === realpathSync(inputPath)) {
      return fail(1, `refusing to write ${out}: --out is the config path`, { path: out });
    }
  } catch {
    // Either path vanished between checks; the rename decides.
  }
  const body = text.endsWith("\n") ? text : `${text}\n`;
  let current: string;
  try {
    current = readFileSync(out, "utf8");
  } catch {
    return fail(2, `cannot read ${out}`, { path: out });
  }
  if (current === body) return null;
  if (!force) {
    return fail(1, `refusing to overwrite ${out} — pass --force to replace it`, { path: out });
  }
  return writeAtomic(out, text);
}

/**
 * Skins directory for the compose mount, same probe order as studio export:
 * `<cwd>/config/examples/skins`, then `<config-dir>/skins`. Null when neither
 * is a directory, so a catalog skin id with no yaml sibling still deploys.
 */
export function resolveStudioSkinsDir(configPath: string, cwd = process.cwd()): string | null {
  const dirs = [join(cwd, "config/examples/skins"), join(dirname(resolve(configPath)), "skins")];
  const seen = new Set<string>();
  for (const dir of dirs) {
    if (seen.has(dir)) continue;
    seen.add(dir);
    try {
      if (statSync(dir).isDirectory()) return dir;
    } catch {
      // That candidate is absent. The next one may exist.
    }
  }
  return null;
}

/** Arguments `composeUp` passes to docker. Tests assert this list and do not run it. */
export function composeUpArgs(composeFile: string): string[] {
  return ["compose", "-f", composeFile, "up", "-d", "--no-build"];
}

/**
 * Start the compose file. `--no-build` keeps the pinned image: this does not
 * bake or publish. Called by the CLI entry for preview, never by unit tests.
 */
export function composeUp(composeFile: string): { status: number; error?: string } {
  try {
    const result = spawnSync("docker", composeUpArgs(composeFile), {
      encoding: "utf8",
      stdio: ["ignore", "ignore", "pipe"],
    });
    if (result.error) return { status: 2, error: result.error.message };
    if (result.status === 0) return { status: 0 };
    const detail =
      (result.stderr || "").trim().split("\n").filter(Boolean).at(-1) || "docker compose up failed";
    return { status: 2, error: detail };
  } catch (err) {
    return { status: 2, error: (err as Error).message };
  }
}

/**
 * Real-runtime probe. It checks the compose plugin only — no container is
 * started, no image is pulled. Called by the CLI entry, never by unit tests.
 */
export function hasComposeEngine(): boolean {
  try {
    const probe = spawnSync("docker", ["compose", "version"], { stdio: "ignore" });
    return !probe.error && probe.status === 0;
  } catch {
    return false;
  }
}

export function runStudioDeploy(
  argv: string[],
  env: NodeJS.ProcessEnv = process.env,
  deps: StudioDeployDeps = {},
): StudioOutcome {
  const flags = parseDeployArgs(argv, env);
  if (flags.error) return fail(1, flags.error);
  if (flags.verb === "help") return ok({ verb: "help", usage: DEPLOY_USAGE });
  if (flags.verb !== "deploy" && flags.verb !== "preview") return fail(1, DEPLOY_USAGE);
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
  const skinsDir = resolveStudioSkinsDir(file, deps.cwd ?? process.cwd());
  const built = buildStudioCompose({
    text,
    source: file,
    version: pkg.version,
    configPath: file,
    skinsPath: skinsDir ?? undefined,
    readBase: readBaseReader(file, deps.cwd ?? process.cwd()),
  });
  if (!built.ok) return fail(1, built.error, { path: file });
  if (flags.verb === "preview" && deps.engineAvailable && !deps.engineAvailable()) {
    return fail(
      2,
      "no container engine available: install docker with the compose plugin to run studio preview",
      { path: file },
    );
  }

  const out = flags.outPath ? resolve(flags.outPath) : join(deps.cwd ?? process.cwd(), `${built.compose.slug}.compose.yaml`);
  const written = writeComposeOutput(out, built.compose.composeYaml, flags.force, file);
  if (written) return written;
  let booted = false;
  if (flags.verb === "preview" && (deps.composeUp || deps.engineAvailable)) {
    const started = (deps.composeUp ?? composeUp)(out);
    if (started.status !== 0) {
      return fail(2, started.error || "docker compose up failed", { path: out });
    }
    booted = true;
  }
  return ok({
    verb: flags.verb,
    path: out,
    config: file,
    image: built.compose.image,
    compose: built.compose.composeYaml,
    url: built.compose.url,
    slug: built.compose.slug,
    secrets: built.compose.secrets.map((secret) => secret.variable),
    ...(flags.verb === "preview" ? { booted } : {}),
  });
}
