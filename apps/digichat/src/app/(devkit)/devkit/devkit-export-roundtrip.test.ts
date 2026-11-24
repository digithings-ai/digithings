/**
 * REF-2962: the YAML export must round-trip, and (leaf S3) the Studio bundle
 * must round-trip byte for byte.
 *
 * The bundle half is the stronger claim and it is only honest because the tar
 * is deterministic: entries sorted by path, mtime 0, uid/gid 0, mode 0644, no
 * user or group names. Export -> import -> export is therefore compared as
 * bytes, not as "looks the same".
 *
 * "Round-trips" is bounded honestly. The export deliberately REPLACES every
 * secret scalar with a `${VAR}` placeholder and hands the values over in the
 * .env fragment, so a byte-identical round-trip of a SECRET-bearing config is
 * impossible by design. The true property, pinned here:
 *
 *   exported YAML  ->  parses  ->  satisfies the deployment schema
 *                  ->  projects to the SAME deployment as the source,
 *                     once the secret fields the export is allowed to blank
 *                     are stripped from both sides.
 *
 * Measured fact this file encodes: NO shipped config carries a live `token:` /
 * `consumeUrl:` scalar — the only matches in `apps/digichat/config` are two
 * explanatory comments. So over the six shipped configs the export IS
 * byte-identical, and the substitution arm is pinned on an injected fixture
 * instead. Asserting the shipped set alone would have made every assertion
 * pass over an unchanged document.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { gzipSync } from "node:zlib";
import { dump as dumpYaml } from "js-yaml";
import { describe, expect, it } from "vitest";
import {
  buildComposeBundle,
  buildStudioBundle,
  buildStudioTar,
  detectExportSecrets,
  importStudioBundle,
  STUDIO_BUNDLE_FORMAT,
  STUDIO_BUNDLE_MANIFEST,
  STUDIO_MAX_CONTENT_BYTES,
  STUDIO_MAX_FILES,
} from "./devkit-export";
import { stripDeploymentSecrets, validateDevkitDraftText } from "@/lib/devkit-configs";

const CONFIG_ROOT = resolve(__dirname, "../../../../config");

/**
 * Every digichat config that ships in this tree, with the scope
 * devkit-configs.ts parses it under. Client trial configs are not here: they
 * are deployment assets in a private repo, not public examples. The census is
 * scoped to the files that actually ship: a former seventh example was
 * deliberately dropped from the public release ("fix(split): drop the …
 * example from R0"), so it is not asserted here and no fixture is re-added.
 */
const SHIPPED: Array<{ slug: string; rel: string; scope: string[] }> = [
  { slug: "local-app", rel: "examples/local-app.yaml", scope: ["deployment"] },
  { slug: "local-app", rel: "examples/local-app-memory.yaml", scope: ["deployment"] },
  { slug: "local-cli", rel: "examples/local-cli.yaml", scope: ["deployment"] },
  { slug: "digiquant-dashboard", rel: "examples/dashboard-modal.yaml", scope: ["deployment"] },
  { slug: "operator", rel: "examples/operator-mcp.yaml", scope: ["deployment"] },
  { slug: "digithings-ai", rel: "examples/digithings-ai-embed.yaml", scope: ["hosts", "digithings.ai"] },
];

function read(rel: string): string {
  return readFileSync(resolve(CONFIG_ROOT, rel), "utf8");
}

/**
 * A shipped config with ONE secret scalar inserted. Exactly one, on purpose:
 * adding a second `gate:` beside the file's own would be a duplicate-key
 * document, so the `consumeUrl` arm gets its own minimal fixture below.
 */
function withInjectedToken(rel: string): string {
  const lines = read(rel).split("\n");
  const at = lines.findIndex((l) => /^deployment:\s*$/.test(l));
  if (at < 0) throw new Error(`no deployment: key in ${rel}`);
  lines.splice(at + 1, 0, "  token: fixture-deployment-token-value");
  return lines.join("\n");
}

const CONSUME_URL_FIXTURE = [
  "version: 1",
  "deployment:",
  "  slug: probe",
  "  backend:",
  "    type: digigraph",
  "  gate:",
  "    consumeUrl: https://example.invalid/consume?k=fixture",
].join("\n");

describe("YAML export round-trips", () => {
  it("covers every shipped config (control: the census is not empty)", () => {
    expect(SHIPPED.length).toBe(6);
    for (const cfg of SHIPPED) expect(read(cfg.rel).length).toBeGreaterThan(0);
  });

  describe("shipped configs", () => {
    for (const cfg of SHIPPED) {
      it(`${cfg.rel} exports a document that re-validates to the same deployment`, () => {
        const source = read(cfg.rel);
        const before = validateDevkitDraftText(source, cfg.scope);
        expect(before.ok, before.issues.join(" ")).toBe(true);
        expect(before.deployment).not.toBeNull();

        const exported = buildComposeBundle(cfg.slug, source);
        const after = validateDevkitDraftText(exported.configYaml, cfg.scope);
        expect(after.ok, after.issues.join(" ")).toBe(true);
        expect(stripDeploymentSecrets(after.deployment!)).toEqual(
          stripDeploymentSecrets(before.deployment!),
        );
      });
    }

    it("ships no live secret scalar, so the export is byte-identical there", () => {
      // This is the fact that makes the seven cases above honest rather than
      // vacuous — and it is pinned so a future secret-bearing config is a
      // deliberate change, not a silent drift away from this assertion.
      for (const cfg of SHIPPED) {
        expect(detectExportSecrets(read(cfg.rel))).toEqual([]);
        expect(buildComposeBundle(cfg.slug, read(cfg.rel)).configYaml).toBe(read(cfg.rel));
      }
    });
  });

  describe("a config carrying secrets", () => {
    it("re-validates to the same deployment with every secret blanked", () => {
      const source = withInjectedToken("examples/local-app.yaml");
      const before = validateDevkitDraftText(source, ["deployment"]);
      expect(before.ok, before.issues.join(" ")).toBe(true);

      const bundle = buildComposeBundle("local-app", source);
      expect(bundle.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");
      expect(bundle.configYaml).not.toContain("fixture-deployment-token-value");
      expect(bundle.envFragment).toContain("DIGICHAT_EMBED_TOKEN=");

      const after = validateDevkitDraftText(bundle.configYaml, ["deployment"]);
      expect(after.ok, after.issues.join(" ")).toBe(true);
      expect(stripDeploymentSecrets(after.deployment!)).toEqual(
        stripDeploymentSecrets(before.deployment!),
      );
      // Non-vacuity: the equality above is over a POPULATED deployment, not an
      // empty-vs-empty pair — validateDevkitDraftText returns the secret-
      // stripped scoped deployment, so the stripped comparison is what proves
      // NON-secret fidelity, and the text assertions above prove no secret
      // value leaked. Assert both halves so neither can pass on its own.
      expect(before.deployment!.chrome).toBeDefined();
      expect(Object.keys(after.deployment!).length).toBeGreaterThan(3);
      expect(after.deployment!.token).toBeUndefined();
    });

    it("derives an MCP server variable from its id, or from its tokenEnv", () => {
      const yaml = [
        "version: 1",
        "deployment:",
        "  slug: probe",
        "  mcp:",
        "    servers:",
        "      - id: zammad",
        "        url: https://zammad.invalid/mcp",
        "        token: value-one",
        "      - id: vault",
        "        url: https://vault.invalid/mcp",
        "        tokenEnv: MCP_VAULT_TOKEN",
        "        token: value-two",
      ].join("\n");
      expect(detectExportSecrets(yaml).map((s) => [s.variable, s.context])).toEqual([
        ["ZAMMAD_TOKEN", "mcp server 'zammad'"],
        ["MCP_VAULT_TOKEN", "mcp server 'vault'"],
      ]);
      const bundle = buildComposeBundle("probe", yaml);
      expect(bundle.configYaml).toContain("token: ${ZAMMAD_TOKEN}");
      expect(bundle.configYaml).toContain("token: ${MCP_VAULT_TOKEN}");
      expect(bundle.envFragment).toContain("ZAMMAD_TOKEN=");
      expect(bundle.envFragment).toContain("MCP_VAULT_TOKEN=");
      expect(bundle.secrets).toHaveLength(2);
    });

    it("drops block-scalar continuation lines rather than emitting them", () => {
      const yaml = [
        "version: 1",
        "deployment:",
        "  slug: probe",
        "  token: |",
        "    line-one-of-a-block-scalar",
        "    line-two-of-a-block-scalar",
      ].join("\n");
      const bundle = buildComposeBundle("probe", yaml);
      expect(bundle.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");
      expect(bundle.configYaml).not.toContain("line-one-of-a-block-scalar");
      expect(bundle.configYaml).not.toContain("line-two-of-a-block-scalar");
    });
  });
});

  describe("the consumeUrl arm", () => {
    it("blanks the quota URL into its own env var and round-trips", () => {
      const before = validateDevkitDraftText(CONSUME_URL_FIXTURE, ["deployment"]);
      expect(before.ok, before.issues.join(" ")).toBe(true);

      const bundle = buildComposeBundle("probe", CONSUME_URL_FIXTURE);
      expect(bundle.configYaml).toContain("consumeUrl: https://replace-me.invalid/consume");
      expect(bundle.configYaml).not.toContain("example.invalid/consume");
      expect(bundle.envFragment).toContain("DIGICHAT_CONSUME_URL=");

      const after = validateDevkitDraftText(bundle.configYaml, ["deployment"]);
      expect(after.ok, after.issues.join(" ")).toBe(true);
      expect(stripDeploymentSecrets(after.deployment!)).toEqual(
        stripDeploymentSecrets(before.deployment!),
      );
    });
  });

describe("Studio bundle byte equality", () => {
  const text = [
    "version: 1",
    "schema_version: 2",
    "deployment:",
    "  slug: acme",
    "  backend:",
    "    type: digigraph",
    "  chrome:",
    "    title: Acme desk",
    "    skin: base",
  ].join("\n");
  const assets = [{ path: "skins/base.yaml", content: "id: base\nname: Base\n" }];

  it("export -> import -> export matches the deterministic ustar bytes", () => {
    const first = buildStudioBundle({ text, source: "acme.yaml", assets });
    expect(first.ok, first.ok ? "" : first.error).toBe(true);
    if (!first.ok) return;

    expect(first.bundle.manifest.bundle).toBe(STUDIO_BUNDLE_FORMAT);
    expect(first.bundle.slug).toBe("acme");
    expect(buildStudioTar(first.bundle.files)).toEqual(first.bundle.tar);
    expect(buildStudioTar(first.bundle.files)).toEqual(
      buildStudioTar([...first.bundle.files].reverse()),
    );

    const imported = importStudioBundle(first.bundle.tar, "acme.tar");
    expect(imported.ok, imported.ok ? "" : imported.error).toBe(true);
    if (!imported.ok) return;
    expect(imported.assets.map((asset) => asset.path)).toEqual(["skins/base.yaml"]);

    const second = buildStudioBundle({
      text: imported.configYaml,
      source: "reimport",
      assets: imported.assets,
    });
    expect(second.ok, second.ok ? "" : second.error).toBe(true);
    if (!second.ok) return;

    expect(Buffer.from(second.bundle.tar)).toEqual(Buffer.from(first.bundle.tar));
    expect(gzipSync(Buffer.from(second.bundle.tar), { level: 9 })).toEqual(
      gzipSync(Buffer.from(first.bundle.tar), { level: 9 }),
    );
  });
});

describe("Studio bundle secret detection (review fixes)", () => {
  // A server written with `token` as its FIRST key re-dumps as `- token: …`
  // then `id:` / `tokenEnv:`. Before the fix the leading dash hid the line from
  // SECRET_LINE_RE, so the token shipped in clear in config AND the mcp snippet.
  const TOKEN_FIRST = [
    "version: 1",
    "schema_version: 2",
    "deployment:",
    "  slug: token-first",
    "  backend:",
    "    type: digigraph",
    "  mcp:",
    "    servers:",
    "      - token: mcp-token-first-secret-value",
    "        id: zammad",
    "        url: https://zammad.invalid/mcp",
    "      - token: second-secret-value-xyz",
    "        id: vault",
    "        tokenEnv: MCP_VAULT_TOKEN",
    "        url: https://vault.invalid/mcp",
  ].join("\n");

  it("HIGH1: detectExportSecrets resolves a token-first server (shared S2 path)", () => {
    expect(detectExportSecrets(TOKEN_FIRST).map((s) => [s.variable, s.context])).toEqual([
      ["ZAMMAD_TOKEN", "mcp server 'zammad'"],
      ["MCP_VAULT_TOKEN", "mcp server 'vault'"],
    ]);
    const compose = buildComposeBundle("token-first", TOKEN_FIRST);
    expect(compose.configYaml).toContain("- token: ${ZAMMAD_TOKEN}");
    expect(compose.configYaml).toContain("- token: ${MCP_VAULT_TOKEN}");
    expect(compose.configYaml).not.toContain("mcp-token-first-secret-value");
    expect(compose.configYaml).not.toContain("second-secret-value-xyz");
  });

  it("HIGH1: a token-first server exports with the clear value absent from every payload", () => {
    const res = buildStudioBundle({ text: TOKEN_FIRST, source: "token-first.yaml" });
    expect(res.ok, res.ok ? "" : res.error).toBe(true);
    if (!res.ok) return;
    expect(res.bundle.configYaml).toContain("- token: ${ZAMMAD_TOKEN}");
    expect(res.bundle.configYaml).toContain("- token: ${MCP_VAULT_TOKEN}");
    const mcp = res.bundle.files.find((f) => f.path === "mcp/token-first.mcp.yaml");
    expect(mcp?.content).toContain("${ZAMMAD_TOKEN}");
    expect(mcp?.content).toContain("${MCP_VAULT_TOKEN}");
    for (const value of ["mcp-token-first-secret-value", "second-secret-value-xyz"]) {
      // Every bundle payload: config, embed env/html, mcp snippet, manifest.
      for (const file of res.bundle.files) expect(file.content).not.toContain(value);
      expect(res.bundle.manifestJson).not.toContain(value);
      // And the raw tar bytes themselves, headers included.
      expect(Buffer.from(res.bundle.tar).toString("binary")).not.toContain(value);
    }
  });

  it("HIGH1: a token-first block-scalar server keeps its sibling id/url rows", () => {
    const text = dumpYaml(
      {
        version: 1,
        schema_version: 2,
        deployment: {
          slug: "tf-block",
          backend: { type: "digigraph" },
          mcp: {
            servers: [
              {
                token: "block-secret-line-one\nblock-secret-line-two",
                id: "zammad",
                url: "https://zammad.invalid/mcp",
              },
            ],
          },
        },
      },
      { lineWidth: 120, noRefs: true },
    );
    const res = buildStudioBundle({ text, source: "tf-block.yaml" });
    expect(res.ok, res.ok ? "" : res.error).toBe(true);
    if (!res.ok) return;
    expect(res.bundle.configYaml).toContain("- token: ${ZAMMAD_TOKEN}");
    expect(res.bundle.configYaml).toContain("id: zammad");
    expect(res.bundle.configYaml).toContain("url: https://zammad.invalid/mcp");
    expect(res.bundle.configYaml).not.toContain("block-secret-line-one");
    expect(Buffer.from(res.bundle.tar).toString("binary")).not.toContain("block-secret-line-one");
  });

  it("HIGH2: folded tokens plus a copied value refuse the export (removed-filter desync)", () => {
    // This exact shape exported OK with the token in the bundle before the fix:
    // a 130-char deployment token (folded `>-`), two folded server tokens, and
    // the deployment token copied into a non-secret field. The multi-line folds
    // dropped continuation lines, so the serialised-index `removed` set skipped
    // the copy in the shorter substituted text.
    const dep = "D".repeat(130);
    const srv = ("zzzz yyyy xxxx wwww vvvv uu").repeat(5).slice(0, 130);
    const text = dumpYaml(
      {
        version: 1,
        schema_version: 2,
        deployment: {
          slug: "probe",
          backend: { type: "digigraph" },
          token: dep,
          mcp: {
            servers: [
              { id: "zammad", url: "https://zammad.invalid/mcp", token: srv },
              { id: "vault", url: "https://vault.invalid/mcp", token: srv },
            ],
          },
          chrome: { title: dep },
        },
      },
      { lineWidth: 120, noRefs: true },
    );
    const res = buildStudioBundle({ text, source: "folded.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("deployment token");
    expect(res.error).toContain("outside a secret key");
  });

  it("LOW3: the leak refusal names honest operator-file lines, incremented once", () => {
    const dep = "D".repeat(130);
    const text = [
      "version: 1", // line 1
      "schema_version: 2", // line 2
      "deployment:", // line 3
      "  slug: probe", // line 4
      "  backend:", // line 5
      "    type: digigraph", // line 6
      `  token: ${dep}`, // line 7 — the secret's own line
      "  chrome:", // line 8
      `    title: ${dep}`, // line 9 — the copy
    ].join("\n");
    const res = buildStudioBundle({ text, source: "op.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("op.yaml:7:");
    expect(res.error).toContain("also appears on line 9 ");
  });
});

describe("Studio bundle placeholder re-export (round-2 regression)", () => {
  // Re-exporting an imported bundle must not refuse. Import writes each secret
  // back as a placeholder, so on re-export that placeholder IS the secret value
  // (>= 8 chars). Before the fix it matched its own substituted line and the
  // export refused with a self-referential "also appears on line N" pointing at
  // itself. The own-line skip + clean-placeholder skip must let these through
  // while the HIGH2 true-leak fixture above still refuses.
  it("a real token exports, imports, then re-exports without a self-match refusal", () => {
    const text = [
      "version: 1",
      "schema_version: 2",
      "deployment:",
      "  slug: reexport-token",
      "  backend:",
      "    type: digigraph",
      "  token: real-deployment-token-value-123",
    ].join("\n");
    const first = buildStudioBundle({ text, source: "reexport-token.yaml" });
    expect(first.ok, first.ok ? "" : first.error).toBe(true);
    if (!first.ok) return;
    expect(first.bundle.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");
    expect(first.bundle.configYaml).not.toContain("real-deployment-token-value-123");

    const imported = importStudioBundle(first.bundle.tar, "reexport-token.tar");
    expect(imported.ok, imported.ok ? "" : imported.error).toBe(true);
    if (!imported.ok) return;
    expect(imported.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");

    const second = buildStudioBundle({
      text: imported.configYaml,
      source: "reimport",
      assets: imported.assets,
    });
    expect(second.ok, second.ok ? "" : second.error).toBe(true);
    if (!second.ok) return;
    expect(second.bundle.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");
    expect(second.bundle.configYaml).not.toContain("real-deployment-token-value-123");
  });

  it("a consumeUrl secret exports, imports, then re-exports without a self-match refusal", () => {
    const text = [
      "version: 1",
      "schema_version: 2",
      "deployment:",
      "  slug: reexport-consume",
      "  backend:",
      "    type: digigraph",
      "  gate:",
      "    consumeUrl: https://example.invalid/consume?k=fixture-value",
    ].join("\n");
    const first = buildStudioBundle({ text, source: "reexport-consume.yaml" });
    expect(first.ok, first.ok ? "" : first.error).toBe(true);
    if (!first.ok) return;
    expect(first.bundle.configYaml).toContain("consumeUrl: https://replace-me.invalid/consume");
    expect(first.bundle.configYaml).not.toContain("example.invalid/consume");

    const imported = importStudioBundle(first.bundle.tar, "reexport-consume.tar");
    expect(imported.ok, imported.ok ? "" : imported.error).toBe(true);
    if (!imported.ok) return;
    expect(imported.configYaml).toContain("consumeUrl: https://replace-me.invalid/consume");

    const second = buildStudioBundle({
      text: imported.configYaml,
      source: "reimport",
      assets: imported.assets,
    });
    expect(second.ok, second.ok ? "" : second.error).toBe(true);
    if (!second.ok) return;
    expect(second.bundle.configYaml).toContain("consumeUrl: https://replace-me.invalid/consume");
  });
});

describe("Studio bundle tar integrity (review round 3)", () => {
  function probeBundle() {
    const text = [
      "version: 1",
      "schema_version: 2",
      "deployment:",
      "  slug: probe",
      "  backend:",
      "    type: digigraph",
    ].join("\n");
    const res = buildStudioBundle({ text, source: "probe.yaml" });
    if (!res.ok) throw new Error(res.error);
    return res.bundle;
  }

  it("refuses a duplicate tar entry even when both copies carry the same slug", () => {
    const bundle = probeBundle();
    const tar = Buffer.from(bundle.tar);
    // A second config/probe.yaml with identical content (same slug): the old
    // last-wins Map accepted it, and `tar -xzf` would extract the shadow copy.
    const dup = Buffer.from(
      buildStudioTar([{ path: bundle.configPath, content: bundle.configYaml }]),
    );
    const hostile = Buffer.concat([tar.subarray(0, tar.length - 1024), dup]);
    const res = importStudioBundle(hostile, "dup.tar");
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("duplicate tar entry");
    expect(res.error).toContain(bundle.configPath);
  });

  it("refuses a tar entry the manifest does not declare", () => {
    const bundle = probeBundle();
    const tar = Buffer.from(bundle.tar);
    const extra = Buffer.from(buildStudioTar([{ path: "skins/zzz.yaml", content: "id: zzz\n" }]));
    const hostile = Buffer.concat([tar.subarray(0, tar.length - 1024), extra]);
    const res = importStudioBundle(hostile, "undeclared.tar");
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("undeclared tar entry skins/zzz.yaml");
  });

  it("refuses a manifest entry the tar does not carry", () => {
    const bundle = probeBundle();
    const manifest = JSON.parse(bundle.manifestJson) as { files: string[] };
    manifest.files = [...manifest.files, "skins/ghost.yaml"].sort();
    const files = bundle.files.map((file) =>
      file.path === STUDIO_BUNDLE_MANIFEST
        ? { path: file.path, content: `${JSON.stringify(manifest, null, 2)}\n` }
        : file,
    );
    const res = importStudioBundle(buildStudioTar(files), "missing.tar");
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("lists skins/ghost.yaml but the tar does not carry it");
  });

  it("refuses an entry flood past the entry-count cap", () => {
    const entries = Array.from({ length: STUDIO_MAX_FILES + 1 }, (_, i) => ({
      path: `f${i}.yaml`,
      content: "x: 1\n",
    }));
    const res = importStudioBundle(buildStudioTar(entries), "flood.tar");
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("too many tar entries");
  });

  it("refuses a bundle past the total uncompressed size cap", () => {
    const res = importStudioBundle(
      buildStudioTar([{ path: "big.yaml", content: "x".repeat(STUDIO_MAX_CONTENT_BYTES + 1) }]),
      "big.tar",
    );
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("total uncompressed size limit");
  });
});

describe("Studio bundle leak refusal is fail-closed (review round 3)", () => {
  const base = ["version: 1", "schema_version: 2", "deployment:", "  slug: leakprobe", "  backend:", "    type: digigraph"];

  it("refuses a short registered secret copied elsewhere, on exact boundaries", () => {
    const text = [...base, "  token: ab12", "  chrome:", "    title: ab12"].join("\n");
    const res = buildStudioBundle({ text, source: "short.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("deployment token");
    expect(res.error).toContain("outside a secret key");
  });

  it("does not refuse a short secret embedded inside a longer word (boundary control)", () => {
    const text = [...base, "  token: ab12", "  chrome:", "    title: xab12y"].join("\n");
    const res = buildStudioBundle({ text, source: "short-clean.yaml" });
    expect(res.ok, res.ok ? "" : res.error).toBe(true);
    if (!res.ok) return;
    // The secret's own line is substituted; the longer word is legitimate
    // config and stays — that is exactly what the boundary match protects.
    expect(res.bundle.configYaml).toContain("token: ${DIGICHAT_EMBED_TOKEN}");
    expect(res.bundle.configYaml).toContain("title: xab12y");
  });

  it("refuses a block-scalar secret whose continuation line is copied elsewhere", () => {
    const text = [
      ...base,
      "  token: |",
      "    block-secret-line-one",
      "    block-secret-line-two",
      "  chrome:",
      "    title: block-secret-line-one",
    ].join("\n");
    const res = buildStudioBundle({ text, source: "block.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("deployment token");
    expect(res.error).toContain("outside a secret key");
    // Honest operator lines: the `token: |` key line (7) and the copy (11).
    expect(res.error).toContain("block.yaml:7:");
    expect(res.error).toContain("also appears on line 11 ");
  });

  it("refuses a percent-encoded copy of a secret", () => {
    const value = "leak value with spaces";
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${encodeURIComponent(value)}`].join("\n");
    const res = buildStudioBundle({ text, source: "pct.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("outside a secret key");
  });

  it("refuses a base64 copy of a secret", () => {
    const value = "base64-leak-secret-value";
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${Buffer.from(value).toString("base64")}`].join("\n");
    const res = buildStudioBundle({ text, source: "b64.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("outside a secret key");
  });

  it("refuses an asset that carries a secret value", () => {
    const value = "asset-leak-secret-value-123";
    const text = [...base, `  token: ${value}`].join("\n");
    const res = buildStudioBundle({
      text,
      source: "asset.yaml",
      assets: [{ path: "skins/base.yaml", content: `id: base\nnote: ${value}\n` }],
    });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("asset skins/base.yaml carries a secret value");
  });
});

describe("Studio bundle leak refusal follow-up (fold straddle, hex, base64url, copy line)", () => {
  const base = ["version: 1", "schema_version: 2", "deployment:", "  slug: leakprobe", "  backend:", "    type: digigraph"];

  it("N1: refuses a spaced secret straddling a YAML fold (the 18-21-filler case that slipped)", () => {
    // js-yaml folds the long `chrome.title` across lines (`title: >-`), so the
    // phrase sits on two lines and a per-line scan never saw it. 22+ filler
    // words happened to land the phrase on one line and were already refused;
    // 18-21 straddled the fold and shipped. All must now refuse.
    const secret = "correct horse battery staple";
    for (const n of [18, 19, 20, 21, 22]) {
      const filler = "word ".repeat(n);
      const text = [...base, `  token: ${secret}`, "  chrome:", `    title: ${filler}${secret} tail`].join("\n");
      const res = buildStudioBundle({ text, source: "foldstraddle.yaml" });
      expect(res.ok, `filler=${n} must refuse`).toBe(false);
      if (res.ok) continue;
      expect(res.error).toContain("outside a secret key");
      expect(res.error).toContain("also appears on line 9 ");
    }
  });

  it("N1 control: the same long folded title without the secret phrase still ships", () => {
    const secret = "correct horse battery staple";
    const filler = "word ".repeat(19);
    const text = [...base, `  token: ${secret}`, "  chrome:", `    title: ${filler}a harmless tail`].join("\n");
    const res = buildStudioBundle({ text, source: "foldclean.yaml" });
    expect(res.ok, res.ok ? "" : res.error).toBe(true);
  });

  it("refuses a lower-case hex copy of a secret", () => {
    const value = "hex-copy-leak-secret";
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${Buffer.from(value).toString("hex")}`].join("\n");
    const res = buildStudioBundle({ text, source: "hexlower.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("outside a secret key");
  });

  it("refuses an upper-case hex copy of a secret", () => {
    const value = "hex-copy-leak-secret";
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${Buffer.from(value).toString("hex").toUpperCase()}`].join("\n");
    const res = buildStudioBundle({ text, source: "hexupper.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("outside a secret key");
  });

  it("refuses a URL-safe base64 copy (secret whose standard base64 contains +)", () => {
    const value = "urlsafe-leak-O1rn~2";
    const b64 = Buffer.from(value).toString("base64");
    const b64url = b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
    expect(b64).toContain("+"); // so the URL-safe form genuinely differs
    expect(b64url).not.toBe(b64);
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${b64url}`].join("\n");
    const res = buildStudioBundle({ text, source: "b64url.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("outside a secret key");
  });

  it("N4: an encoded copy's refusal names the copy's line, not the secret's own line", () => {
    // The base64 copy is on line 9; the secret key is on line 7. Before the fix
    // the location lookup only matched raw text, so it fell back to the secret's
    // own line and said "also appears on line 7".
    const value = "base64-leak-secret-value";
    const text = [...base, `  token: ${value}`, "  chrome:", `    title: ${Buffer.from(value).toString("base64")}`].join("\n");
    const res = buildStudioBundle({ text, source: "p3.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("p3.yaml:7:");
    expect(res.error).toContain("also appears on line 9 ");
    expect(res.error).not.toContain("also appears on line 7 ");
  });
});

describe("Studio bundle slug cap (review round 3)", () => {
  it("a 120-character deployment slug is {ok:false}, never a throw", () => {
    const text = [
      "version: 1",
      "schema_version: 2",
      "deployment:",
      `  slug: ${"s".repeat(120)}`,
      "  backend:",
      "    type: digigraph",
    ].join("\n");
    const res = buildStudioBundle({ text, source: "long.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("slug");
    expect(res.error).toContain("64");
  });

  it("a 120-character hosts key used as the bundle slug is refused too", () => {
    const text = [
      "version: 1",
      "schema_version: 2",
      "hosts:",
      `  ${"h".repeat(120)}:`,
      "    slug: short",
      "    backend:",
      "      type: digigraph",
    ].join("\n");
    const res = buildStudioBundle({ text, source: "longhost.yaml" });
    expect(res.ok).toBe(false);
    if (res.ok) return;
    expect(res.error).toContain("at most 64");
  });
});
