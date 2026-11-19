# certifi 2026.10.23 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/certifi/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**ACCEPT Tier B (MPL-2.0) + NOTICE** — matches the ratified provisional direction (keep if transitive and unmodified; both conditions verified).

- Tier B (POLICY §1): MPL-2.0, reciprocal-weak; accepted only unmodified, with a file-level obligation of exact version + upstream source URL in NOTICE.
- Verdict: SHIPPED in the digisearch published-image closure — transitive, unconditional.
- Primary path (no extra needed, digisearch base dependency): `digisearch 0.1.0 → httpx 0.28.1 → certifi 2026.10.23`; the httpx→certifi edge carries no marker.
- Parallel paths, all marker-free on every edge: `digisearch → httpx → httpcore 1.0.9 → certifi`; `digisearch[azure] → azure-core 1.41.0 → requests 2.34.2 → certifi`.
- Workspace httpx consumers (digibase, digibot, digikey, digifetch, chonkie, mcp) are editable and omitted from the closure export by `--no-emit-project`; their absence is expected, not a discrepancy.
- Locked artifact is `certifi-2026.10.23-py3-none-any.whl` (pure Python); every edge is unmarked, so reachability is platform-independent. certifi itself has zero runtime dependencies.

## Licence facts

- Recorded in the inventory: `metadata_kind=expression`, `text=MPL-2.0`, `notice_status=licence-file-present-no-notice`.
- Upstream (PyPI JSON for the exact version): `license: "MPL-2.0"`, classifier "Mozilla Public License 2.0", `license_files: ["LICENSE"]`, `requires_dist: null`, Source/Homepage https://github.com/certifi/python-certifi.
- Unmodified, measured: the lock pins the exact upstream PyPI wheel with sha256 `e9b54de76e530bb6cf0ccd036787103acb58fd42ba930ea8bf948ddbaa2f61d1`, and the PyPI JSON for 2026.10.23 reports the identical sha256 (and the identical sdist hash). The locked artifact is byte-for-byte the upstream release, not a fork or rebuild.
- No vendored copy: a repo-wide `**/cacert.pem` search returns 0 files; product code never imports, vendors or patches certifi. No `certifi|cacert|SSL_CERT|REQUESTS_CA|CURL_CA` reference in any pyproject.toml or Dockerfile.

## Bundled components

- The wheel's payload is Mozilla's curated root-CA bundle (`cacert.pem`), distributed under the package's own MPL-2.0. Upstream README: the bundle was extracted from the Requests project, sourced from Mozilla's CA certificate programme.
- No separate native libraries and no compiled code (`py3-none-any` wheel).
- NOT independently verified: the licence header of Mozilla's underlying `certdata.txt`, from which the bundle is generated.

## Conditions / obligations

- MPL file-level condition: satisfied by shipping the package unmodified (it is) plus a NOTICE entry recording exact version 2026.10.23 and the upstream source URL.
- NOTICE entry: `certifi 2026.10.23 — MPL-2.0 — upstream source: https://github.com/certifi/python-certifi (tag 2026.10.23); https://pypi.org/project/certifi/2026.10.23/`.
- The inventory's `licence-file-present-no-notice` means the outstanding item is the NOTICE entry, not a licence-file gap — the wheel already carries its own MPL-2.0 LICENSE.
- Keep the package unmodified across future lockfile bumps; any patch, fork or vendoring moves it to Tier C.
- Normal use is httpx/httpcore/requests calling `certifi.where()` to load the bundle — normal API use, not modification, consistent with the upstream README's no-modification statement about the trust store.

## Open items / caveats

- No clean drop-in removes certifi from the closure: httpx 0.28.1, httpcore 1.0.9 and requests 2.34.2 each declare it as a required, unmarked dependency and import it by name; removing it means patching or forking all three.
- Closest permissive option is truststore 0.10.5 (MIT), which injects OS trust stores into `ssl.SSLContext`. It is an adjunct, not a replacement: it does not satisfy the hard certifi dependency.
- certifi cannot be made optional, and it is not build-only or test-only in the §4 sense: it is installed and imported at runtime in the published image. The "mostly data" character does not qualify for the data carve-out, because POLICY §4 forbids labelling shipped packages build-only to dodge obligations.
- Not independently verified: the licence of Mozilla's underlying `certdata.txt`. This does not change the disposition, because NOTICE points at the certifi upstream.
- Other certifi referrers in the lock are NOT in this shipped closure: `curl-cffi` (via yfinance, digiquant), `kubernetes` (chromadb only), `trafilatura` (web-extract/all extras, not selected).

## What this does not cover

- No built or published image layers were inspected; reachability comes from the lock and the dispatcher's closure export.
- httpx/httpcore/requests source was not read to confirm exactly how they consume certifi.
- No gate run and no lock export/sync was performed for this leaf; product and gate files were untouched.
