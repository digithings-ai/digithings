/**
 * Devkit export generators (P2) and the Studio bundle (S3). Pure transforms,
 * client-safe: no node imports, no fetches, no filesystem. Everything builds
 * from text the caller hands in, and the caller does the reading and writing.
 *
 * Secrets in draft text are either redacted sentinels or operator-typed
 * values on `token:` / `consumeUrl:` lines (mirroring SECRET_LINE_KEYS in
 * lib/devkit-configs.ts). Export never emits those values: compose bundles
 * substitute `${VAR}` placeholders and list every var on a setup checklist.
 * The Studio bundle adds a fail-closed refusal path: a secret value that also
 * appears outside a secret key cannot be replaced, so the export is refused
 * instead of shipped. The scan covers block-scalar values line by line, short
 * registered values on exact token boundaries, spaced copies that straddle a
 * YAML fold, and percent-encoded, base64 (standard and URL-safe) and hex
 * (upper- and lower-case) copies.
 *
 * Accepted limits — these evasions ship; everything else is fail-closed:
 * case-changed copies, reversed copies, a zero-width character inserted in the
 * value, HTML-entity copies, form `+`-encoded spaces, a separator inserted
 * mid-value, a secret split across two keys (undetectable by any substring
 * scan), and any transformation not listed here.
 *
 * Short registered values (1-3 chars) are not real secrets and are kept under
 * the same refuse decision: one refuses only on an exact standalone token match
 * elsewhere, so e.g. `token: '1'` refuses any bundle because `version: 1` is
 * always present. That false positive is accepted, and the error names the
 * colliding line so the operator can see why.
 */

import { dump as dumpYaml, load as loadYaml } from "js-yaml";
import { expandExtendsDocument, isPlainObject } from "../../../lib/deploy-config/extends-merge";
import { LATEST_SCHEMA_VERSION } from "../../../lib/deploy-config/migrations";
import { parseDigichatConfig } from "../../../lib/deploy-config/schema";

export interface ExportSecret {
  /** 0-based line index in the source text. */
  line: number;
  key: "token" | "consumeUrl";
  variable: string;
  /** Human context, e.g. `deployment token` or `mcp server 'zammad'`. */
  context: string;
}

export interface ComposeBundle {
  slug: string;
  /** Draft text with secret lines replaced by `${VAR}` placeholders. */
  configYaml: string;
  envFragment: string;
  upCommand: string;
  checklist: string[];
  secrets: ExportSecret[];
  /** True when the draft still holds redaction sentinels (unsaved secrets). */
  hasSentinel: boolean;
}

const SENTINEL = "__DEVKIT_PRESERVED__";

/** Deliberately unresolvable https placeholder for consumeUrl (RFC 2606 .invalid). */
const CONSUME_URL_PLACEHOLDER = "https://replace-me.invalid/consume";
/** A whole secret value that is just a `${VAR}` placeholder — it holds no real secret. */
const PLACEHOLDER_VALUE_RE = /^\$\{[A-Za-z_][A-Za-z0-9_]*\}$/;

// Group 2 is the optional list-item dash: js-yaml re-dumps a server whose first
// key is `token` as `- token: …`, and that line is just as secret-bearing as a
// plain `token:` line. Groups: 1 indent, 2 dash (optional), 3 quote, 4 key,
// 5 colon, 6 value.
const SECRET_LINE_RE = /^(\s*)(-\s+)?(["']?)(token|consumeUrl)\3(\s*:)(.*)$/;
const SERVER_ID_RE = /^(\s*)-\s*id:\s*(\S+)\s*$/;
// A token-first server lists `id:` as a continuation line (no dash) after the
// dash-prefixed secret line; this fills the entry the dash opened.
const SERVER_ID_CONT_RE = /^(\s*)id:\s*(\S+)\s*$/;
const TOKEN_ENV_RE = /^(\s*)tokenEnv:\s*(\S+)\s*$/;
function isYamlSpace(ch: string | undefined): boolean {
  return ch === " " || ch === "\t" || ch === "\n" || ch === "\r" || ch === "\f" || ch === "\v";
}

/** YAML block scalar (`|`, `>`, optional chomp) then only a comment. Linear scan. */
function isBlockScalar(value: string): boolean {
  for (let i = 0; i < value.length; i++) {
    const marker = value[i];
    if (marker !== "|" && marker !== ">") continue;
    let j = i + 1;
    if (value[j] === "+" || value[j] === "-") j++;
    while (isYamlSpace(value[j])) j++;
    if (j >= value.length || value[j] === "#") return true;
  }
  return false;
}

function indentOf(line: string): number {
  return /^(\s*)/.exec(line)?.[1].length ?? 0;
}

function isBlank(line: string): boolean {
  return line.trim() === "";
}

function derivedServerVar(id: string): string {
  const clean = id
    .toUpperCase()
    .replace(/[^A-Z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return `${clean || "MCP_SERVER"}_TOKEN`;
}

/**
 * Scan the draft for secret-bearing lines and resolve each to an env var:
 * deployment `token:` → DIGICHAT_EMBED_TOKEN (loader convention),
 * `consumeUrl:` → DIGICHAT_CONSUME_URL, mcp server `token:` → the server's
 * `tokenEnv` when present, else a derived `<ID>_TOKEN`.
 */
interface ServerEntry {
  id: string | null;
  tokenEnv: string | null;
  dashIndent: number;
}

export function detectExportSecrets(text: string): ExportSecret[] {
  const lines = text.split("\n");
  // Variables are resolved after the scan: a token-first server (`- token: …`
  // then `id:` / `tokenEnv:`) names its id and tokenEnv only AFTER the secret
  // line, so the entry is collected by reference and resolved once complete.
  const found: Array<{ line: number; key: "token" | "consumeUrl"; server: ServerEntry | null }> = [];
  let serversIndent: number | null = null;
  let server: ServerEntry | null = null;

  const endServerIfDedented = (indent: number) => {
    if (server && indent <= server.dashIndent) server = null;
  };

  lines.forEach((line, i) => {
    if (isBlank(line)) return;
    const indent = indentOf(line);
    const trimmed = line.trim();

    if (/^servers:\s*(#.*)?$/.test(trimmed)) {
      serversIndent = indent;
      server = null;
      return;
    }
    if (serversIndent !== null && indent <= serversIndent) {
      serversIndent = null;
      server = null;
    }

    if (serversIndent !== null) {
      const idMatch = SERVER_ID_RE.exec(line);
      if (idMatch && indent > serversIndent) {
        server = { id: idMatch[2], tokenEnv: null, dashIndent: indent };
        return;
      }
      endServerIfDedented(indent);
      const idCont = SERVER_ID_CONT_RE.exec(line);
      if (idCont && server && server.id === null && indent > server.dashIndent) {
        server.id = idCont[2];
        return;
      }
      const envMatch = TOKEN_ENV_RE.exec(line);
      if (envMatch && server && indent > server.dashIndent) {
        server.tokenEnv = envMatch[2].replace(/^["']|["']$/g, "");
        return;
      }
    } else {
      endServerIfDedented(indent);
    }

    const secret = SECRET_LINE_RE.exec(line);
    if (!secret) return;
    const key = secret[4] as "token" | "consumeUrl";
    // A dash-prefixed secret line opens a new server entry (token-first key
    // order). The dash sits at the entry's own indent, so this line belongs to
    // the entry it just opened even though it is not deeper than the dash.
    let openedHere = false;
    if (serversIndent !== null && secret[2] && indent > serversIndent) {
      server = { id: null, tokenEnv: null, dashIndent: indent };
      openedHere = true;
    }
    if (server && (openedHere || indent > server.dashIndent)) {
      found.push({ line: i, key, server });
    } else {
      found.push({ line: i, key, server: null });
    }
  });

  return found.map(({ line, key, server }) => ({
    line,
    key,
    variable: server
      ? (server.tokenEnv ?? derivedServerVar(server.id ?? ""))
      : key === "token"
        ? "DIGICHAT_EMBED_TOKEN"
        : "DIGICHAT_CONSUME_URL",
    context: server
      ? `mcp server '${server.id ?? "?"}'`
      : key === "token"
        ? "deployment token"
        : "quota consume URL",
  }));
}

/** Replace secret lines with `${VAR}` placeholders; drop block continuations. */
function substituteSecrets(text: string, secrets: ExportSecret[]): string {
  const lines = text.split("\n");
  const byLine = new Map(secrets.map((s) => [s.line, s]));
  const out: string[] = [];
  let skipIndent: number | null = null;
  lines.forEach((line, i) => {
    if (skipIndent !== null) {
      if (isBlank(line) || indentOf(line) > skipIndent) return;
      skipIndent = null;
    }
    const hit = byLine.get(i);
    if (!hit) {
      out.push(line);
      return;
    }
    const m = SECRET_LINE_RE.exec(line);
    if (!m) {
      out.push(line);
      return;
    }
    // consumeUrl is schema-validated as an https URL, so a `${VAR}` string
    // would make the exported document fail its own validator — the export
    // would not round-trip. Emit a valid, deliberately unresolvable https
    // placeholder instead (.invalid is reserved by RFC 2606, so it can never
    // point at a live quota endpoint). Tokens carry no URL constraint and keep
    // the `${VAR}` convention.
    const dash = m[2] ?? "";
    const value =
      hit.key === "consumeUrl"
        ? `${m[1]}${dash}${m[3]}consumeUrl${m[3]}${m[5]} ${CONSUME_URL_PLACEHOLDER}`
        : `${m[1]}${dash}${m[3]}${hit.key}${m[3]}${m[5]} \${${hit.variable}}`;
    out.push(value);
    // Block continuations are deeper than the KEY, not the line: on a dash line
    // (`- token: >-`) the sibling keys sit at dash-indent + dash-width, so the
    // skip threshold is the key indent or the id/url rows would be dropped too.
    if (isBlockScalar(m[6])) skipIndent = m[1].length + dash.length;
  });
  return out.join("\n");
}

const UP_COMMAND = "docker compose --profile digichat up --build";

/**
 * Build the local-launch bundle: placeholder-substituted config YAML, a
 * ready-to-fill `.env` fragment, the compose up command, and a checklist.
 * Grounded in the root compose `digichat` profile (config mounted at
 * /app/config:ro, selected via DIGICHAT_CONFIG_PATH, AUTH_SECRET fail-closed).
 */
export function buildComposeBundle(slug: string, text: string): ComposeBundle {
  const secrets = detectExportSecrets(text);
  const configYaml = substituteSecrets(text, secrets);
  const vars = [...new Set(secrets.map((s) => s.variable))];
  const envLines = [
    `# generated by digichat devkit export for '${slug}' — fill values, keep out of git`,
    "AUTH_SECRET= # required: openssl rand -base64 32 (compose fails fast without it)",
    "AUTH_URL=http://127.0.0.1:3005",
    "DIGICHAT_PUBLISH_PORT=3005",
    `DIGICHAT_CONFIG_PATH=/app/config/${slug}.yaml`,
    ...vars.map((v) => `${v}=`),
  ];
  const checklist = [
    `Save the config above to apps/digichat/config/${slug}.yaml (or point DIGICHAT_CONFIG_PATH at it).`,
    "Fill every empty value in the .env fragment (never commit real secrets).",
    `From the repo root: ${UP_COMMAND}`,
    "Open http://127.0.0.1:3005 and smoke-test, then /api/health.",
  ];
  if (secrets.length > 0) {
    checklist.push(
      `Set in env: ${vars.join(", ")} (${secrets.length} secret line${secrets.length === 1 ? "" : "s"} replaced by placeholders).`,
    );
  }
  return {
    slug,
    configYaml,
    envFragment: envLines.join("\n"),
    upCommand: UP_COMMAND,
    checklist,
    secrets,
    hasSentinel: text.includes(SENTINEL),
  };
}

/* ---------------------------------------------------------------------------
 * Studio local compose (S4)
 *
 * Extends buildComposeBundle into a runnable compose file for `studio preview`
 * and `studio deploy`. Mount-first by design: the pinned published image is
 * referenced, never built, and the config is a read-only bind mount. When
 * `skinsPath` is set, that directory is mounted at /app/config/examples/skins.
 * The CLI neither bakes an image nor publishes one.
 *
 * Fail-closed before any file is written: a REPLACE- template placeholder is
 * refused (same token rule as deploy-config/loader.ts), and the document must
 * parse and validate. buildStudioBundle does the parse, extends expansion,
 * secret substitution, leak scan and schema validation, so an invalid config
 * never reaches the compose writer.
 * ------------------------------------------------------------------------ */

/** Template token a shipped config carries: uppercase only, like loader.ts. */
const REPLACE_PLACEHOLDER = /REPLACE-[A-Z][A-Z0-9-]*/;

export interface StudioComposeSpec {
  slug: string;
  /** Pinned image reference. Never built or pulled by the studio CLI. */
  image: string;
  /** Local URL printed in the JSON body by `studio preview`. */
  url: string;
  /** Self-contained config text (secrets substituted). */
  configYaml: string;
  /** Env fragment from buildComposeBundle. */
  envFragment: string;
  /** Generated compose file text. */
  composeYaml: string;
  secrets: ExportSecret[];
  hasSentinel: boolean;
}

export interface StudioComposeInput {
  /** Raw config text, as read from --config. */
  text: string;
  /** Source label for error messages. */
  source: string;
  /** apps/digichat/package.json version — the pinned image tag. */
  version: string;
  /** Absolute host path of the config file, mounted read-only. */
  configPath: string;
  /** Host skins directory, mounted read-only when the CLI found one. */
  skinsPath?: string;
  /** Local publish port; defaults to 3005. */
  port?: number;
  /** Resolve an `extends:` base; a self-contained config needs none. */
  readBase?: (name: string) => unknown;
}

export function buildStudioCompose(
  input: StudioComposeInput,
): { ok: true; compose: StudioComposeSpec } | { ok: false; error: string } {
  try {
    const lines = input.text.split("\n");
    const placeholderAt = lines.findIndex((line) => REPLACE_PLACEHOLDER.test(line));
    if (placeholderAt >= 0) {
      return refuse(
        `${input.source}:${placeholderAt + 1}: still holds a REPLACE- placeholder — render the config before deploying`,
      );
    }
    const built = buildStudioBundle({
      text: input.text,
      source: input.source,
      readBase: input.readBase,
    });
    if (!built.ok) return refuse(built.error);

    const slug = built.bundle.slug;
    const bundle = buildComposeBundle(slug, built.bundle.configYaml);
    const image = `ghcr.io/digithings-ai/digichat:v${input.version.replace(/^v/, "")}`;
    const port = input.port ?? 3005;
    const url = `http://127.0.0.1:${port}`;
    const containerConfig = `/app/config/${slug}.yaml`;
    const vars = [...new Set(bundle.secrets.map((secret) => secret.variable))].sort();
    const envLines = [
      "      AUTH_SECRET: ${AUTH_SECRET:?set AUTH_SECRET (openssl rand -base64 32)}",
      `      AUTH_URL: ${url}`,
      `      DIGICHAT_CONFIG_PATH: ${containerConfig}`,
      ...vars.map((v) => `      ${v}: \${${v}:-}`),
    ];
    const composeYaml =
      [
        "# generated by digichat studio — mount-first, pinned image, no build, no pull",
        "services:",
        "  digichat:",
        `    image: ${image}`,
        "    # mount-first: the config is a read-only bind mount, never baked into the image",
        "    volumes:",
        `      - ${JSON.stringify(`${input.configPath}:${containerConfig}:ro`)}`,
        ...(input.skinsPath
          ? [`      - ${JSON.stringify(`${input.skinsPath}:/app/config/examples/skins:ro`)}`]
          : []),
        "    environment:",
        ...envLines,
        "    ports:",
        `      - ${JSON.stringify(`127.0.0.1:${port}:3000`)}`,
      ].join("\n") + "\n";

    return {
      ok: true,
      compose: {
        slug,
        image,
        url,
        configYaml: built.bundle.configYaml,
        envFragment: bundle.envFragment,
        composeYaml,
        secrets: bundle.secrets,
        hasSentinel: bundle.hasSentinel,
      },
    };
  } catch (err) {
    return refuse(`${input.source}: ${(err as Error).message}`);
  }
}

export interface EmbedBundle {
  snippet: string;
  envLines: string;
  notes: string[];
}

/**
 * Build the parent-site embed snippet. Host defaults to the hosts-scope key
 * when the entry is one; otherwise the operator fills `<parent-host>`.
 * Token passes as `&token=…` unless the host is first-party registered.
 */
export function buildEmbedBundle(slug: string, host: string | null): EmbedBundle {
  const parentHost = host ?? "<parent-host>";
  const snippet = [
    `<iframe`,
    `  src="<chat-origin>/embed?host=${parentHost}&token=<embed-token>"`,
    `  width="100%"`,
    `  height="640"`,
    `  allow="clipboard-write; microphone"`,
    `  title="chat"></iframe>`,
  ].join("\n");
  const envLines = [
    `# parent-site embedding for '${slug}'`,
    `DIGICHAT_EMBED_HOSTS=${parentHost}`,
    `# token/backend live here, never in a build-arg:`,
    `# DIGICHAT_EMBED_TENANTS={"${parentHost}":{"slug":"${slug}","backend":{...}}}`,
  ].join("\n");
  const notes = [
    "Replace <chat-origin> with the public digichat origin and <embed-token> with the tenant token (first-party registered hosts may skip it).",
    "digichat sets frame-ancestors at runtime from DIGICHAT_EMBED_HOSTS (or host keys) — never `*`.",
    "Smoke: /api/health, then open /embed?host=<parent-host>&token=…",
  ];
  return { snippet, envLines, notes };
}

/* ---------------------------------------------------------------------------
 * Studio bundle (S3)
 *
 * One self-contained artifact: the single config YAML as a `schema_version: 2`
 * document, the embed snippet and env fragment, an MCP catalog snippet when
 * the document has one, and the skin files the document references — all in a
 * deterministic ustar archive the caller gzips to `bundle.tar.gz`.
 *
 * Determinism is the contract, not a nicety: entries sorted by path, mtime 0,
 * uid/gid 0, mode 0644, no user or group names. So export -> import -> export
 * is byte-equal, and the roundtrip test can assert equality rather than
 * sameness-of-shape.
 *
 * Import is the inverse and the gate: it reads the tar, checks the manifest,
 * then validates the bundled document through the deploy-config schema — the
 * same parse every load path uses, so the migration ladder runs and a document
 * written for a newer schema is refused with a message naming its source.
 * ------------------------------------------------------------------------ */

/** Manifest file name inside the tar. */
export const STUDIO_BUNDLE_MANIFEST = "studio.json";
/** Manifest format marker: a future format is refused, never guessed at. */
export const STUDIO_BUNDLE_FORMAT = "digichat-studio-bundle";
/** Manifest format version. */
export const STUDIO_BUNDLE_VERSION = 1;

/** A file the caller resolved (a skin example, say) to carry in the bundle. */
export interface StudioAsset {
  /** Bundle-internal posix path, such as `skins/claude.yaml`. */
  path: string;
  content: string;
}

export type StudioBundleFile = StudioAsset;

export interface StudioBundleManifest {
  bundle: typeof STUDIO_BUNDLE_FORMAT;
  bundle_version: number;
  schema_version: number;
  slug: string;
  config: string;
  /** Every payload path in the tar, sorted. Never includes the manifest. */
  files: string[];
  /** Skins the document references and the bundle carries. */
  skins: string[];
  /** Env var names the placeholders resolve to. Never a value. */
  secrets: string[];
  checklist: string[];
}

export interface StudioBundle {
  slug: string;
  configPath: string;
  /** The canonical document: `schema_version: 2`, secrets substituted. */
  configYaml: string;
  manifest: StudioBundleManifest;
  manifestJson: string;
  files: StudioBundleFile[];
  /**
   * Deterministic ustar bytes. Gzip is the caller's step (`node:zlib`), which
   * keeps this module free of node imports and usable from the client pane.
   */
  tar: Uint8Array;
  secrets: string[];
  skins: string[];
}

export type StudioExportResult = { ok: true; bundle: StudioBundle } | { ok: false; error: string };

export type StudioImportResult =
  | {
      ok: true;
      slug: string;
      schemaVersion: number;
      configPath: string;
      configYaml: string;
      manifest: StudioBundleManifest;
      /** Every payload path in the tar, sorted. */
      files: StudioBundleFile[];
      /** Non-generated files (skins), ready to hand back to `buildStudioBundle`. */
      assets: StudioAsset[];
    }
  | { ok: false; error: string };

export interface StudioBundleInput {
  /** Raw YAML the caller read from disk (or from an editor draft). */
  text: string;
  /** Where the text came from, for error messages: a path or a label. */
  source: string;
  /**
   * Resolve an `extends:` base by name. The caller reads the file; this stays
   * pure. Omit it and a document with `extends` is refused, because a bundle
   * must not point at a file the recipient does not have.
   */
  readBase?: (name: string) => unknown;
  /** Files the caller resolved — the skin examples the document references. */
  assets?: StudioAsset[];
}

const TAR_BLOCK = 512;
const TAR_MODE = 0o644;
/**
 * Leak-scan matching threshold, NOT an exemption: every registered secret is
 * scanned. Values (and block-scalar lines) at least this long match as raw
 * substrings; shorter ones match only on exact token boundaries (no letter,
 * digit, hyphen or underscore on either side) so a short secret does not
 * refuse clean configs that merely contain it inside a longer word.
 */
const MIN_LEAK_VALUE = 8;
/**
 * Bundle size limits (import is fail-closed). A config + skins bundle is a
 * handful of small YAML files; these caps are generous for that shape and
 * refuse gzip bombs and entry floods before they can exhaust memory.
 * - STUDIO_MAX_FILES: tar entries, manifest included.
 * - STUDIO_MAX_CONTENT_BYTES: summed uncompressed entry content.
 * The CLI additionally caps the compressed input file (8 MiB) and the gunzip
 * output (32 MiB) — see cli/studio-config.ts.
 */
export const STUDIO_MAX_FILES = 256;
export const STUDIO_MAX_CONTENT_BYTES = 16 * 1024 * 1024;
/**
 * Slug length cap. The longest generated bundle path is `mcp/<slug>.mcp.yaml`
 * (13 bytes + slug); 64 keeps every path inside the 100-byte ustar name field
 * with room to spare. The deploy-config schema enforces the same cap on
 * `deployment.slug`; this constant also guards hosts-key-derived slugs, which
 * the schema does not length-check.
 */
export const STUDIO_MAX_SLUG = 64;

function refuse(error: string): { ok: false; error: string } {
  return { ok: false, error };
}

function ensureNewline(text: string): string {
  return text.endsWith("\n") ? text : `${text}\n`;
}

function parseYamlDocument(
  text: string,
  source: string,
): { doc: Record<string, unknown> } | { error: string } {
  let doc: unknown;
  try {
    doc = loadYaml(text);
  } catch (err) {
    return { error: `${source}: invalid YAML: ${(err as Error).message.split("\n")[0]}` };
  }
  if (doc == null) return { error: `${source}: empty document` };
  if (!isPlainObject(doc)) return { error: `${source}: config root must be a mapping` };
  return { doc };
}

/**
 * The document as the bundle carries it: `version`, the current
 * `schema_version`, then every other key in document order. `extends` is
 * dropped because expansion already happened — a bundle is self-contained.
 */
function studioDocument(doc: Record<string, unknown>): Record<string, unknown> {
  const ordered: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(doc)) {
    if (key === "version" || key === "schema_version" || key === "extends") continue;
    ordered[key] = value;
  }
  return { version: doc.version ?? 1, schema_version: LATEST_SCHEMA_VERSION, ...ordered };
}

/** Deployment slug, or the single host key for a hosts-only document. */
function studioSlug(doc: Record<string, unknown>): string | null {
  if (isPlainObject(doc.deployment) && typeof doc.deployment.slug === "string") {
    return doc.deployment.slug;
  }
  if (isPlainObject(doc.hosts)) {
    const keys = Object.keys(doc.hosts).sort();
    if (keys.length === 1) return keys[0];
  }
  return null;
}

/** The deployment an MCP snippet and the embed host are read from. */
function primaryDeployment(
  doc: Record<string, unknown>,
): { key: string; deployment: Record<string, unknown> } | null {
  if (isPlainObject(doc.deployment)) return { key: "deployment", deployment: doc.deployment };
  if (isPlainObject(doc.hosts)) {
    const key = Object.keys(doc.hosts).sort()[0];
    const row = key ? doc.hosts[key] : undefined;
    if (key && isPlainObject(row)) return { key: `hosts.${key}`, deployment: row };
  }
  return null;
}

/** Skin ids the document references, sorted and unique. */
function referencedSkins(doc: Record<string, unknown>): string[] {
  const ids = new Set<string>();
  const push = (deployment: unknown) => {
    if (!isPlainObject(deployment) || !isPlainObject(deployment.chrome)) return;
    const skin = deployment.chrome.skin;
    if (typeof skin === "string" && skin !== "") ids.add(skin);
  };
  push(doc.deployment);
  if (isPlainObject(doc.hosts)) {
    for (const key of Object.keys(doc.hosts).sort()) push(doc.hosts[key]);
  }
  return [...ids].sort();
}

/**
 * Skin ids a config text references. Empty when the text does not parse: the
 * export reports the parse error itself, so the caller can resolve files
 * first without swallowing the failure.
 */
export function referencedStudioSkins(text: string): string[] {
  const parsed = parseYamlDocument(text, "config");
  return "error" in parsed ? [] : referencedSkins(parsed.doc);
}

/** The parent host the embed snippet should name, when the document names one. */
function embedHost(doc: Record<string, unknown>): string | null {
  if (Array.isArray(doc.embedHosts)) {
    const first = doc.embedHosts.find((host) => typeof host === "string" && host !== "");
    if (typeof first === "string") return first;
  }
  if (!isPlainObject(doc.deployment) && isPlainObject(doc.hosts)) {
    const keys = Object.keys(doc.hosts).sort();
    if (keys.length === 1) return keys[0];
  }
  return null;
}

/**
 * Value a secret line carries, so the export can prove it left the value
 * behind. Block scalars keep their continuation lines.
 */
function secretValueAt(lines: string[], line: number): string | null {
  const match = SECRET_LINE_RE.exec(lines[line] ?? "");
  if (!match) return null;
  if (isBlockScalar(match[6])) {
    const indent = indentOf(lines[line]) + (match[2]?.length ?? 0);
    const body: string[] = [];
    for (let i = line + 1; i < lines.length; i += 1) {
      if (isBlank(lines[i]) || indentOf(lines[i]) <= indent) break;
      body.push(lines[i].trim());
    }
    return body.join("\n") || null;
  }
  const value = match[6].trim().replace(/^["']|["']$/g, "");
  return value === "" ? null : value;
}

/** The placeholder substituteSecrets emits for this secret's own line. */
function secretPlaceholder(secret: ExportSecret): string {
  return secret.key === "consumeUrl" ? CONSUME_URL_PLACEHOLDER : `\${${secret.variable}}`;
}

/**
 * True when a substituted line is this secret's OWN placeholder line, matched
 * by content (same secret key, value exactly the placeholder) — never by line
 * index, which desyncs after block-scalar folds drop continuation lines.
 */
function isOwnPlaceholderLine(line: string, secret: ExportSecret): boolean {
  const m = SECRET_LINE_RE.exec(line);
  if (!m || m[4] !== secret.key) return false;
  return m[6].trim().replace(/^["']|["']$/g, "") === secretPlaceholder(secret);
}

/**
 * A value that is itself a clean placeholder — an operator-written `${VAR}` or
 * the re-imported consumeUrl placeholder — carries no real secret, so it can
 * never leak and is not leak-checked at all.
 */
function isCleanPlaceholder(value: string): boolean {
  return PLACEHOLDER_VALUE_RE.test(value) || value === CONSUME_URL_PLACEHOLDER;
}

/** A fold-collapsed text plus, per character, the 0-based line it came from. */
interface FoldedView {
  text: string;
  lineOf: number[];
}

/**
 * Collapse YAML fold newlines to single spaces — exactly
 * `text.replace(/\n\s+/g, " ")` — while recording the source line each
 * resulting character came from. js-yaml folds a long plain scalar across
 * lines (`title: >-`), so a spaced secret straddling the fold is invisible to
 * a per-line scan but reappears here (N1). A synthetic fold space is attributed
 * to the continuation line it leads into.
 */
function foldCollapsedView(text: string): FoldedView {
  const chars: string[] = [];
  const lineOf: number[] = [];
  let line = 0;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "\n") {
      let j = i + 1;
      while (j < text.length && /\s/.test(text[j])) j += 1;
      if (j > i + 1) {
        // A fold: newline + following whitespace becomes one space.
        for (let k = i; k < j; k += 1) if (text[k] === "\n") line += 1;
        chars.push(" ");
        lineOf.push(line);
        i = j - 1;
        continue;
      }
      line += 1;
    }
    chars.push(ch);
    lineOf.push(line);
  }
  return { text: chars.join(""), lineOf };
}

/** True when a collapsed-text match touches the secret's own placeholder line. */
function spansOwnLine(
  folded: FoldedView,
  idx: number,
  length: number,
  out: string[],
  isOwn: (line: string) => boolean,
): boolean {
  const start = folded.lineOf[idx];
  const end = folded.lineOf[idx + length - 1];
  for (let l = start; l <= end; l += 1) if (isOwn(out[l] ?? "")) return true;
  return false;
}

/**
 * First needle that matches outside the secret's own placeholder line: per
 * line first, then across the fold-collapsed text (N1). Returns the matching
 * needle (so the copy can be located by its actual form, N4) and a 0-based line
 * in `out` for the message fallback.
 */
function matchOutsideOwn(
  out: string[],
  folded: FoldedView,
  needles: string[],
  secret: ExportSecret,
): { needle: string; at: number } | null {
  const isOwn = (line: string) => isOwnPlaceholderLine(line, secret);
  for (let i = 0; i < out.length; i += 1) {
    if (isOwn(out[i])) continue;
    const needle = needles.find((n) => matchesNeedle(out[i], n));
    if (needle !== undefined) return { needle, at: i };
  }
  for (const needle of needles) {
    let idx = needleIndexIn(folded.text, needle);
    while (idx >= 0 && spansOwnLine(folded, idx, needle.length, out, isOwn)) {
      idx = needleIndexIn(folded.text, needle, idx + 1);
    }
    if (idx >= 0) return { needle, at: folded.lineOf[idx] };
  }
  return null;
}

/**
 * A secret value that survives substitution outside its own line is a leak the
 * export cannot fix: it is the same string the operator typed, and it is
 * legitimate config elsewhere. Refusing names both lines so the operator can
 * break the tie.
 *
 * Fail-closed coverage (every registered secret is scanned):
 * - block-scalar values are scanned line by line, plus the literal and folded
 *   whole-value forms, so a copy of any continuation line refuses the export;
 * - values under MIN_LEAK_VALUE are scanned with exact token-boundary matching
 *   (never skipped);
 * - spaced copies that straddle a YAML fold are caught by the collapsed scan;
 * - percent-encoded (encodeURIComponent and full byte-encoding), base64
 *   (standard and URL-safe, padded and unpadded) and hex (upper- and lower-case)
 *   copies of every form are scanned too.
 * Accepted limits are documented in the CLI header (case-changed, reversed,
 * zero-width, HTML-entity, form `+`-encoded, mid-value separator, split-key and
 * any unlisted transformation).
 */
function findSecretLeak(
  substituted: string,
  secrets: ExportSecret[],
  serialisedLines: string[],
  sourceLines: string[],
): { line: number; other: number; context: string } | null {
  const out = substituted.split("\n");
  const folded = foldCollapsedView(substituted);
  for (const secret of secrets) {
    const value = secretValueAt(serialisedLines, secret.line);
    if (!value) continue;
    // A value that is itself a clean placeholder (the operator already wrote
    // `token: ${VAR}`, or a re-imported bundle's consumeUrl placeholder) holds
    // no real secret, so it cannot leak. Skip it entirely: otherwise it matches
    // its own substituted line and a clean re-export is refused with a
    // self-referential "also appears on line N" message pointing at itself.
    if (isCleanPlaceholder(value)) continue;
    const needles = leakNeedles(value);
    // Scan EVERY substituted line except this secret's OWN placeholder line,
    // identified by content (its variable / .invalid placeholder), not by line
    // index — indices desync after block-scalar folds drop continuation lines.
    // A spaced copy straddling a fold is caught by the collapsed view (N1).
    const found = matchOutsideOwn(out, folded, needles, secret);
    if (!found) continue;
    const { needle, at } = found;
    // Name the operator's own lines, not the re-serialised document's: locate
    // the value in the source text. The secret's own line is the source line
    // that parses as this secret key (else the first hit); the copy is another
    // hit, preferring one outside a secret key. Both are returned 1-based.
    const rawParts = value.split("\n").map((part) => part.trim()).filter((part) => part !== "");
    const hits: number[] = [];
    sourceLines.forEach((line, index) => {
      if (rawParts.some((part) => matchesNeedle(line, part))) hits.push(index);
    });
    const isOwnKeyLine = (index: number) => {
      const m = SECRET_LINE_RE.exec(sourceLines[index] ?? "");
      return !!m && m[4] === secret.key;
    };
    let own = hits.find(isOwnKeyLine) ?? hits[0];
    // A block scalar's key line (`token: |`) carries no value text, so it never
    // appears in `hits`. Find it by re-reading the source block, and exclude
    // its continuation lines from the copy candidates — they are the secret
    // itself, not a leak.
    let blockEnd = -1;
    if (value.includes("\n")) {
      for (let i = 0; i < sourceLines.length; i += 1) {
        const m = SECRET_LINE_RE.exec(sourceLines[i]);
        if (!m || m[4] !== secret.key || secretValueAt(sourceLines, i) !== value) continue;
        own = i;
        blockEnd = i + 1;
        const indent = indentOf(sourceLines[i]) + (m[2]?.length ?? 0);
        while (
          blockEnd < sourceLines.length &&
          (isBlank(sourceLines[blockEnd]) || indentOf(sourceLines[blockEnd]) > indent)
        ) {
          blockEnd += 1;
        }
        break;
      }
    }
    // Locate the copy by the needle that actually matched — raw OR encoded —
    // so an encoded copy names its own line instead of falling back to the
    // secret's line (N4). A copy that itself straddles a fold in the source is
    // found through the collapsed view too (N1).
    const copyHits: number[] = [];
    sourceLines.forEach((line, index) => {
      if (matchesNeedle(line, needle)) copyHits.push(index);
    });
    if (copyHits.length === 0) {
      const sourceFolded = foldCollapsedView(sourceLines.join("\n"));
      let idx = needleIndexIn(sourceFolded.text, needle);
      while (idx >= 0) {
        copyHits.push(sourceFolded.lineOf[idx]);
        idx = needleIndexIn(sourceFolded.text, needle, idx + 1);
      }
    }
    const candidates = copyHits.filter(
      (index) => index !== own && (blockEnd < 0 || own === undefined || index < own || index >= blockEnd),
    );
    const other =
      candidates.find((index) => !isOwnKeyLine(index)) ?? candidates[0];
    return {
      line: (own ?? secret.line) + 1,
      other: (other ?? own ?? at) + 1,
      context: secret.context,
    };
  }
  return null;
}

const B64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

/** Standard base64 over UTF-8 bytes, without node imports (client-safe). */
function base64FromBytes(bytes: Uint8Array): string {
  let out = "";
  for (let i = 0; i < bytes.length; i += 3) {
    const b0 = bytes[i];
    const b1 = bytes[i + 1];
    const b2 = bytes[i + 2];
    out += B64_ALPHABET[b0 >> 2];
    out += B64_ALPHABET[((b0 & 3) << 4) | ((b1 ?? 0) >> 4)];
    out += b1 === undefined ? "=" : B64_ALPHABET[((b1 & 15) << 2) | ((b2 ?? 0) >> 6)];
    out += b2 === undefined ? "=" : B64_ALPHABET[b2 & 63];
  }
  return out;
}

/** Every byte percent-encoded, uppercase hex (the encodeURIComponent shape). */
function percentEncodeBytes(text: string): string {
  return [...new TextEncoder().encode(text)]
    .map((byte) => `%${byte.toString(16).padStart(2, "0").toUpperCase()}`)
    .join("");
}

/** Every byte as two hex digits, in the requested case (no node imports). */
function hexFromBytes(bytes: Uint8Array, upper: boolean): string {
  let out = "";
  for (const byte of bytes) {
    const hex = byte.toString(16).padStart(2, "0");
    out += upper ? hex.toUpperCase() : hex;
  }
  return out;
}

/**
 * Every form of a secret value the leak scan compares against a line: the raw
 * value, each block-scalar line, the folded (space-joined) form, and the
 * percent-encoded, base64 (standard and URL-safe) and hex (upper- and
 * lower-case) copies of each. Encoded copies are how a value smuggled past a
 * raw substring scan would ship.
 */
function leakNeedles(value: string): string[] {
  const parts = value.split("\n").map((part) => part.trim()).filter((part) => part !== "");
  const forms = new Set<string>([value, ...parts]);
  if (parts.length > 1) forms.add(parts.join(" "));
  const needles = new Set<string>();
  for (const form of forms) {
    if (form === "") continue;
    needles.add(form);
    needles.add(encodeURIComponent(form));
    const bytes = percentEncodeBytes(form);
    needles.add(bytes);
    needles.add(bytes.toLowerCase());
    const raw = new TextEncoder().encode(form);
    const b64 = base64FromBytes(raw);
    needles.add(b64);
    needles.add(b64.replace(/=+$/, ""));
    // URL-safe base64 (RFC 4648 §5): `-`/`_` for `+`/`/`, padded and unpadded.
    const b64url = b64.replace(/\+/g, "-").replace(/\//g, "_");
    needles.add(b64url);
    needles.add(b64url.replace(/=+$/, ""));
    needles.add(hexFromBytes(raw, false));
    needles.add(hexFromBytes(raw, true));
  }
  return [...needles];
}

const NEEDLE_WORD_CHAR = /[A-Za-z0-9_-]/;

/**
 * Index of the first boundary-respecting match of `needle` in `text`, or -1.
 * Raw substring match for long needles; exact token-boundary match for short
 * ones, so a registered 4-char secret refuses `title: ab12` but not
 * `title: xab12y`. Shared by the per-line scan and the fold-collapsed scan so
 * both apply the same short-value rule.
 */
function needleIndexIn(text: string, needle: string, from = 0): number {
  if (needle === "") return -1;
  if (needle.length >= MIN_LEAK_VALUE) return text.indexOf(needle, from);
  let at = text.indexOf(needle, from);
  while (at >= 0) {
    const before = at === 0 ? "" : text[at - 1];
    const after = text[at + needle.length] ?? "";
    if (!NEEDLE_WORD_CHAR.test(before) && !NEEDLE_WORD_CHAR.test(after)) return at;
    at = text.indexOf(needle, at + 1);
  }
  return -1;
}

function matchesNeedle(line: string, needle: string): boolean {
  return needleIndexIn(line, needle) >= 0;
}

/** True when a bundle asset carries any form of a registered secret value. */
function assetCarriesSecret(
  content: string,
  secrets: ExportSecret[],
  serialisedLines: string[],
): boolean {
  const lines = content.split("\n");
  for (const secret of secrets) {
    const value = secretValueAt(serialisedLines, secret.line);
    if (!value || isCleanPlaceholder(value)) continue;
    const needles = leakNeedles(value);
    if (lines.some((line) => needles.some((needle) => matchesNeedle(line, needle)))) return true;
  }
  return false;
}

/** Validate a config text at a labeled source; the message keeps the label. */
function validateStudioConfig(
  text: string,
  source: string,
): { doc: Record<string, unknown> } | { error: string } {
  const parsed = parseYamlDocument(text, source);
  if ("error" in parsed) return parsed;
  if (typeof parsed.doc.extends === "string") {
    return {
      error: `${source}: a bundle config must be self-contained, but this document extends '${parsed.doc.extends}'`,
    };
  }
  try {
    parseDigichatConfig(parsed.doc, source);
  } catch (err) {
    return { error: (err as Error).message };
  }
  return { doc: parsed.doc };
}

/** MCP servers + tool catalog as a paste-ready snippet, or null when empty. */
function mcpSnippet(
  primary: { key: string; deployment: Record<string, unknown> },
  slug: string,
): string | null {
  const mcp = isPlainObject(primary.deployment.mcp) ? primary.deployment.mcp : {};
  const servers = Array.isArray(mcp.servers) ? mcp.servers : [];
  const tools = isPlainObject(primary.deployment.tools) ? primary.deployment.tools : {};
  const catalog = Array.isArray(tools.catalog) ? tools.catalog : [];
  if (servers.length === 0 && catalog.length === 0) return null;
  const snippet: Record<string, unknown> = {};
  if (servers.length > 0) snippet.mcp = { servers };
  if (catalog.length > 0) snippet.tools = { catalog };
  const body = dumpYaml(snippet, { lineWidth: 120, noRefs: true });
  return (
    ensureNewline(
      `# MCP catalog snippet exported from '${slug}' (${primary.key}) — paste under deployment: in another config.`,
    ) + ensureNewline(body)
  );
}

/** Bundle-internal paths only: relative, no traversal, no absolute roots, no Windows drive letters. */
function safeBundlePath(path: string): boolean {
  if (path === "" || path.startsWith("/") || path.includes("\\")) return false;
  if (/^[A-Za-z]:/.test(path)) return false;
  if (path.split("/").some((part) => part === "" || part === "." || part === "..")) return false;
  return !/[^\x20-\x7e]/.test(path);
}

function writeOctal(out: Uint8Array, offset: number, length: number, value: number): void {
  const text = Math.max(0, value)
    .toString(8)
    .padStart(length - 1, "0")
    .slice(-(length - 1));
  for (let i = 0; i < text.length; i += 1) out[offset + i] = text.charCodeAt(i);
  out[offset + length - 1] = 0;
}

/**
 * A clean octal field, or null. Only `0`–`7` digits are accepted, optionally
 * led by spaces and terminated by NUL/space (nothing but padding after). A
 * base-256 size (high bit set on the first byte), a negative sign, or any
 * other garbage returns null so the caller can refuse the entry by name —
 * never a NaN that quietly ends the read loop.
 */
function readOctal(block: Uint8Array, offset: number, length: number): number | null {
  if ((block[offset] & 0x80) !== 0) return null; // base-256 encoding
  let text = "";
  let ended = false;
  for (let i = 0; i < length; i += 1) {
    const byte = block[offset + i];
    if (ended) {
      if (byte !== 0 && byte !== 0x20) return null;
      continue;
    }
    if (byte === 0 || byte === 0x20) {
      if (text !== "") {
        ended = true;
        continue;
      }
      if (byte === 0) return null; // NUL before any digit is not a clean field
      continue; // leading space
    }
    if (byte < 0x30 || byte > 0x37) return null; // not '0'–'7'
    text += String.fromCharCode(byte);
  }
  if (text === "") return 0;
  const value = parseInt(text, 8);
  return Number.isSafeInteger(value) ? value : null;
}

function cString(block: Uint8Array, offset: number, length: number): string {
  let end = offset;
  while (end < offset + length && block[end] !== 0) end += 1;
  return new TextDecoder().decode(block.subarray(offset, end));
}

/**
 * Deterministic ustar archive: entries sorted by path, mtime 0, uid/gid 0,
 * mode 0644, no user or group names, two zero blocks at the end.
 */
export function buildStudioTar(files: StudioBundleFile[]): Uint8Array {
  const encoder = new TextEncoder();
  const entries = [...files].sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));
  const chunks: Uint8Array[] = [];
  for (const entry of entries) {
    const name = encoder.encode(entry.path);
    if (name.length > 100) throw new Error(`bundle path too long for tar: ${entry.path}`);
    const body = encoder.encode(entry.content);
    const header = new Uint8Array(TAR_BLOCK);
    header.set(name, 0);
    writeOctal(header, 100, 8, TAR_MODE);
    writeOctal(header, 108, 8, 0);
    writeOctal(header, 116, 8, 0);
    writeOctal(header, 124, 12, body.length);
    writeOctal(header, 136, 12, 0);
    header[156] = 0x30; // regular file
    header.set(encoder.encode("ustar"), 257);
    header[262] = 0;
    header.set(encoder.encode("00"), 263);
    for (let i = 148; i < 156; i += 1) header[i] = 0x20;
    let sum = 0;
    for (let i = 0; i < TAR_BLOCK; i += 1) sum += header[i];
    const checksum = sum.toString(8).padStart(6, "0").slice(-6);
    for (let i = 0; i < 6; i += 1) header[148 + i] = checksum.charCodeAt(i);
    header[154] = 0;
    header[155] = 0x20;
    chunks.push(header, body);
    const pad = (TAR_BLOCK - (body.length % TAR_BLOCK)) % TAR_BLOCK;
    if (pad > 0) chunks.push(new Uint8Array(pad));
  }
  chunks.push(new Uint8Array(TAR_BLOCK * 2));
  const total = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const out = new Uint8Array(total);
  let at = 0;
  for (const chunk of chunks) {
    out.set(chunk, at);
    at += chunk.length;
  }
  return out;
}

/** Read a ustar archive back. Checksums, paths and the two-block end marker are checked, not assumed. */
export function readStudioTar(
  bytes: Uint8Array,
  source: string,
): { files: StudioBundleFile[] } | { error: string } {
  const files: StudioBundleFile[] = [];
  const seen = new Set<string>();
  const decoder = new TextDecoder();
  let offset = 0;
  let sawEndMarker = false;
  let contentBytes = 0;
  while (offset < bytes.length) {
    // A header cut short is a refusal, never a silent end of the loop.
    if (bytes.length - offset < TAR_BLOCK) {
      return {
        error: `${source}: truncated tar header at offset ${offset} (${bytes.length - offset} bytes remaining, need ${TAR_BLOCK})`,
      };
    }
    const header = bytes.subarray(offset, offset + TAR_BLOCK);
    if (header.every((byte) => byte === 0)) {
      // The end-of-archive marker is TWO consecutive zero blocks; the writer
      // always emits both. A lone zero block — or an archive that simply runs
      // out of entries with no marker — is truncated or hostile: refuse it.
      const second = offset + TAR_BLOCK;
      if (
        bytes.length - second < TAR_BLOCK ||
        !bytes.subarray(second, second + TAR_BLOCK).every((byte) => byte === 0)
      ) {
        return { error: `${source}: end-of-archive marker at offset ${offset} needs two zero blocks` };
      }
      sawEndMarker = true;
      break;
    }
    const name = cString(header, 0, 100);
    const label = name || `offset ${offset}`;
    const stored = readOctal(header, 148, 8);
    let sum = 0;
    for (let i = 0; i < TAR_BLOCK; i += 1) sum += i >= 148 && i < 156 ? 0x20 : header[i];
    if (stored === null || sum !== stored) {
      return { error: `${source}: tar header checksum mismatch at ${label}` };
    }
    // The ustar prefix field (bytes 345–500) must be empty: a populated prefix
    // builds a longer path than `name` alone, so import and `tar -xzf` would
    // disagree about where the file lands. Refuse it instead of guessing.
    if (header.subarray(345, 500).some((byte) => byte !== 0)) {
      return {
        error: `${source}: tar entry ${label} has a non-empty ustar prefix field — only short paths are accepted`,
      };
    }
    const size = readOctal(header, 124, 12);
    if (size === null) {
      return {
        error: `${source}: tar entry ${label} has a non-octal size field (base-256, negative or garbage sizes are refused)`,
      };
    }
    const type = header[156];
    if (type !== 0x30 && type !== 0x00) {
      return {
        error: `${source}: unsupported tar entry type '${String.fromCharCode(type)}' at ${name} — only regular files are accepted`,
      };
    }
    if (!safeBundlePath(name)) {
      return { error: `${source}: unsafe path ${JSON.stringify(name)} inside the bundle` };
    }
    // Duplicate paths are refused, never last-wins: a second entry with the
    // same name would silently shadow the first (and `tar -xzf` extracts it).
    if (seen.has(name)) {
      return { error: `${source}: duplicate tar entry ${name} — every path may appear only once` };
    }
    if (files.length >= STUDIO_MAX_FILES) {
      return {
        error: `${source}: too many tar entries (limit ${STUDIO_MAX_FILES}) — a config bundle carries a handful of files`,
      };
    }
    if (contentBytes + size > STUDIO_MAX_CONTENT_BYTES) {
      return {
        error: `${source}: tar entry ${name} pushes the bundle past the ${STUDIO_MAX_CONTENT_BYTES}-byte total uncompressed size limit`,
      };
    }
    const start = offset + TAR_BLOCK;
    if (start + size > bytes.length) return { error: `${source}: truncated entry ${name}` };
    seen.add(name);
    contentBytes += size;
    files.push({ path: name, content: decoder.decode(bytes.subarray(start, start + size)) });
    offset = start + Math.ceil(size / TAR_BLOCK) * TAR_BLOCK;
  }
  if (!sawEndMarker) {
    return { error: `${source}: missing end-of-archive marker (two zero blocks)` };
  }
  if (files.length === 0) return { error: `${source}: bundle holds no files` };
  return { files };
}

/**
 * Build the Studio bundle from the source text.
 *
 * Order matters and is the whole guarantee: expand `extends`, write the
 * canonical `schema_version: 2` document, substitute every secret line, prove
 * no secret value survived (refuse otherwise), then validate the result
 * through the deploy-config schema before it becomes a bundle.
 *
 * The wrapper is the exit contract: EVERY failure — including a throw from
 * the tar writer on an over-long path — comes back as `{ok:false}` JSON, so
 * the CLI never leaks a stack trace.
 */
export function buildStudioBundle(input: StudioBundleInput): StudioExportResult {
  try {
    return buildStudioBundleChecked(input);
  } catch (err) {
    return refuse(`${input.source}: ${(err as Error).message}`);
  }
}

function buildStudioBundleChecked(input: StudioBundleInput): StudioExportResult {
  const { text, source, assets = [] } = input;
  const lines = text.split("\n");
  const sentinelAt = lines.findIndex((line) => line.includes(SENTINEL));
  if (sentinelAt >= 0) {
    return refuse(
      `${source}:${sentinelAt + 1}: still holds the devkit sentinel ${SENTINEL} (an unsaved secret) — save the deployment before exporting`,
    );
  }
  const parsed = parseYamlDocument(text, source);
  if ("error" in parsed) return refuse(parsed.error);

  let doc = parsed.doc;
  if (typeof doc.extends === "string") {
    if (!input.readBase) {
      return refuse(
        `${source}: extends '${doc.extends}' — export needs the base resolved; the caller must pass readBase so the bundle is self-contained`,
      );
    }
    try {
      doc = expandExtendsDocument(doc, input.readBase) as Record<string, unknown>;
    } catch (err) {
      return refuse(
        `${source}: extends '${String(parsed.doc.extends)}': ${(err as Error).message}`,
      );
    }
    if (!isPlainObject(doc)) return refuse(`${source}: extends did not resolve to a mapping`);
  }

  let serialised: string;
  try {
    serialised = dumpYaml(studioDocument(doc), { lineWidth: 120, noRefs: true });
  } catch (err) {
    return refuse(`${source}: cannot serialise the document: ${(err as Error).message}`);
  }
  const secrets = detectExportSecrets(serialised);
  const substituted = substituteSecrets(serialised, secrets);
  const serialisedLines = serialised.split("\n");
  const leak = findSecretLeak(substituted, secrets, serialisedLines, lines);
  if (leak) {
    return refuse(
      `${source}:${leak.line}: the value of the ${leak.context} also appears on line ${leak.other} outside a secret key, so the export cannot remove it — move that copy out of the config and export again`,
    );
  }
  // Assets ship verbatim, so they get the same fail-closed scan: a secret
  // copied into a skin file is just as much a leak as one copied in the config.
  for (const asset of assets) {
    if (assetCarriesSecret(asset.content, secrets, serialisedLines)) {
      return refuse(
        `${source}: asset ${asset.path} carries a secret value — remove it from the asset and export again`,
      );
    }
  }
  const configYaml = ensureNewline(substituted);

  const validated = validateStudioConfig(configYaml, `${source} (exported)`);
  if ("error" in validated) return refuse(validated.error);

  const slug = studioSlug(validated.doc);
  if (!slug) {
    return refuse(`${source}: needs a deployment.slug or a single hosts key to name the bundle`);
  }
  if (slug.length > STUDIO_MAX_SLUG) {
    return refuse(
      `${source}: slug is ${slug.length} characters — the bundle allows at most ${STUDIO_MAX_SLUG} so every generated path fits the 100-byte tar name field`,
    );
  }
  const configPath = `config/${slug}.yaml`;
  const generated = new Set([STUDIO_BUNDLE_MANIFEST, configPath]);
  const embed = buildEmbedBundle(slug, embedHost(validated.doc));
  const compose = buildComposeBundle(slug, configYaml);

  const files: StudioBundleFile[] = [
    { path: configPath, content: configYaml },
    { path: `embed/${slug}.env`, content: ensureNewline(compose.envFragment) },
    { path: `embed/${slug}.html`, content: ensureNewline(embed.snippet) },
  ];

  const primary = primaryDeployment(validated.doc);
  const snippet = primary ? mcpSnippet(primary, slug) : null;
  if (snippet) files.push({ path: `mcp/${slug}.mcp.yaml`, content: snippet });

  const skins = referencedSkins(validated.doc);
  const seen = new Set(files.map((file) => file.path));
  const carriedSkins = new Set<string>();
  for (const asset of assets) {
    if (!safeBundlePath(asset.path))
      return refuse(`${source}: asset path ${JSON.stringify(asset.path)} is not a bundle path`);
    if (generated.has(asset.path) || seen.has(asset.path)) {
      return refuse(`${source}: asset ${asset.path} collides with a generated bundle file`);
    }
    seen.add(asset.path);
    files.push({ path: asset.path, content: ensureNewline(asset.content) });
    const skin = /^skins\/([^/]+)\.yaml$/.exec(asset.path)?.[1];
    if (skin) carriedSkins.add(skin);
  }

  const vars = [...new Set(secrets.map((secret) => secret.variable))].sort();
  const manifest: StudioBundleManifest = {
    bundle: STUDIO_BUNDLE_FORMAT,
    bundle_version: STUDIO_BUNDLE_VERSION,
    schema_version: LATEST_SCHEMA_VERSION,
    slug,
    config: configPath,
    files: files.map((file) => file.path).sort(),
    skins: skins.filter((skin) => carriedSkins.has(skin)),
    secrets: vars,
    checklist: [
      `Unpack: tar -xzf <bundle>.tar.gz`,
      `Point DIGICHAT_CONFIG_PATH at ${configPath} (the document is schema_version ${LATEST_SCHEMA_VERSION} and self-contained).`,
      vars.length > 0
        ? `Fill ${vars.join(", ")} in embed/${slug}.env — the bundle carries placeholders, never the values.`
        : `No secret values: embed/${slug}.env needs only AUTH_SECRET.`,
      `Mount embed/${slug}.html on the parent site once the chat origin is live.`,
    ],
  };
  const manifestJson = ensureNewline(JSON.stringify(manifest, null, 2));
  const tarFiles = [...files, { path: STUDIO_BUNDLE_MANIFEST, content: manifestJson }];

  return {
    ok: true,
    bundle: {
      slug,
      configPath,
      configYaml,
      manifest,
      manifestJson,
      files: tarFiles,
      tar: buildStudioTar(tarFiles),
      secrets: vars,
      skins: manifest.skins,
    },
  };
}

/**
 * Read and validate a Studio bundle. The manifest is checked first, then the
 * bundled document goes through `parseDigichatConfig` — so the migration
 * ladder runs and an unknown `schema_version` is refused with a message that
 * names the file inside the bundle. Like the export, every failure comes back
 * as `{ok:false}`, never a throw.
 */
export function importStudioBundle(tar: Uint8Array, source: string): StudioImportResult {
  try {
    return importStudioBundleChecked(tar, source);
  } catch (err) {
    return { ok: false, error: `${source}: ${(err as Error).message}` };
  }
}

function importStudioBundleChecked(tar: Uint8Array, source: string): StudioImportResult {
  const read = readStudioTar(tar, source);
  if ("error" in read) return { ok: false, error: read.error };
  const byPath = new Map(read.files.map((file) => [file.path, file]));

  const manifestFile = byPath.get(STUDIO_BUNDLE_MANIFEST);
  if (!manifestFile)
    return {
      ok: false,
      error: `${source}: missing ${STUDIO_BUNDLE_MANIFEST} — not a Studio bundle`,
    };
  let manifest: unknown;
  try {
    manifest = JSON.parse(manifestFile.content);
  } catch (err) {
    return {
      ok: false,
      error: `${source}:${STUDIO_BUNDLE_MANIFEST}: invalid JSON: ${(err as Error).message}`,
    };
  }
  if (!isPlainObject(manifest) || manifest.bundle !== STUDIO_BUNDLE_FORMAT) {
    return {
      ok: false,
      error: `${source}:${STUDIO_BUNDLE_MANIFEST}: not a ${STUDIO_BUNDLE_FORMAT} manifest`,
    };
  }
  if (manifest.bundle_version !== STUDIO_BUNDLE_VERSION) {
    return {
      ok: false,
      error: `${source}: unsupported bundle_version ${JSON.stringify(manifest.bundle_version)} — this digichat reads ${STUDIO_BUNDLE_VERSION}`,
    };
  }
  // Cross-check the manifest listing against the tar BOTH ways: every payload
  // entry must be declared, and every declared entry must be present. An
  // undeclared entry (a smuggled skin, say) is refused, never returned as an
  // asset; a declared-but-absent entry means the manifest lies about the
  // bundle's contents.
  const declared = manifest.files;
  if (!Array.isArray(declared) || declared.some((path) => typeof path !== "string" || !safeBundlePath(path))) {
    return {
      ok: false,
      error: `${source}:${STUDIO_BUNDLE_MANIFEST}: files must be a list of bundle paths`,
    };
  }
  const declaredSet = new Set(declared as string[]);
  if (declaredSet.size !== declared.length) {
    return {
      ok: false,
      error: `${source}:${STUDIO_BUNDLE_MANIFEST}: files lists the same path more than once`,
    };
  }
  for (const file of read.files) {
    if (file.path === STUDIO_BUNDLE_MANIFEST) continue;
    if (!declaredSet.has(file.path)) {
      return {
        ok: false,
        error: `${source}: undeclared tar entry ${file.path} — every entry must be listed in ${STUDIO_BUNDLE_MANIFEST} files`,
      };
    }
  }
  for (const path of declaredSet) {
    if (!byPath.has(path)) {
      return {
        ok: false,
        error: `${source}:${STUDIO_BUNDLE_MANIFEST} lists ${path} but the tar does not carry it`,
      };
    }
  }
  const configPath = typeof manifest.config === "string" ? manifest.config : "";
  if (!safeBundlePath(configPath)) {
    return {
      ok: false,
      error: `${source}:${STUDIO_BUNDLE_MANIFEST}: config ${JSON.stringify(manifest.config)} is not a bundle path`,
    };
  }
  const configFile = byPath.get(configPath);
  if (!configFile) {
    return {
      ok: false,
      error: `${source}: missing ${configPath} named by ${STUDIO_BUNDLE_MANIFEST}`,
    };
  }

  const labelled = `${source}:${configPath}`;
  const validated = validateStudioConfig(configFile.content, labelled);
  if ("error" in validated) return { ok: false, error: validated.error };

  const slug = studioSlug(validated.doc);
  if (!slug)
    return { ok: false, error: `${labelled}: needs a deployment.slug or a single hosts key` };
  if (typeof manifest.slug === "string" && manifest.slug !== slug) {
    return {
      ok: false,
      error: `${labelled}: deployment slug '${slug}' does not match the manifest slug '${manifest.slug}'`,
    };
  }

  const assets = read.files
    .filter((file) => file.path !== STUDIO_BUNDLE_MANIFEST && file.path !== configPath)
    .filter((file) => !file.path.startsWith("embed/") && !file.path.startsWith("mcp/"))
    .sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0));

  return {
    ok: true,
    slug,
    schemaVersion: LATEST_SCHEMA_VERSION,
    configPath,
    configYaml: configFile.content,
    manifest: manifest as unknown as StudioBundleManifest,
    files: read.files,
    assets,
  };
}
