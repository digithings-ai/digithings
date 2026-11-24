# Licence policy (shipped-closure compliance)

Status: **dispositions RATIFIED and FINAL; tier encoding IMPLEMENTED; document
pending re-review** (L1). The §5 package dispositions and the tier semantics
were ratified by Chris on 2026-11-19 and are final. The main-Claude critical
review of 2026-11-19 returned **reject as written** (blockers B1/B2; H1–H6).
This revision applies that review's prose items **and** the gate encoding:
B1 (tiers as data), H2 (NOTICE for every reproduction-required id in the
shipped closure), M5 (name@version + sha256 binding) and M6 (committed
evidence) are implemented in `licence_gate.py`, `licence-policy.json` and
`notices.json`, and §6 states exactly what the gate enforces and what remains
deferred. B2 (the OS/base-image layer) and H5/H6 remain deferred with named
owners. A re-requested critical review must pass before #149 merges; Chris
merges #149 himself. This document is licensing compliance, not marketing
(§7).

**Ratification (Chris, 2026-11-19, via Orchestrator 12:58):** Chris RATIFIED ALL
§5 package dispositions as recommended, and the §2 alternative-licence elections
(dompurify → Apache-2.0; tld → MPL-1.1 if kept). The tiers (§1) are to be encoded
as data per §6. Evidence-gated rows finalize when the §3 necessity leaves confirm
(the Go usage limit that blocked them has reset; the leaves run on the free-first
model). Replacements (tld → tldextract, pypdfium2 → pypdf) are separate small PRs.
The independent fresh-context critical review of this document is still required before #149
merges; Chris merges #149 himself. Ratification of the policy rows is not the
critical review and not a merge authorization.

**Ratification (Chris, 2026-11-19, via Orchestrator 13:55) — counsel + scope:**
Chris answered the counsel card **A**: he ENGAGES COUNSEL HIMSELF on all five items
(no agent contacts counsel) and RATIFIES A/B/C below. The counsel brief Chris sends
as-is is the licences counsel brief dated 2026-11-19, held outside this repository. Counsel answers gate RC1
(2026-12-18), not #149's gate code.
- **A) Base image = aggregate.** The OS/base-image layer (Debian GPL/LGPL binaries in
  `python:3.12-slim`, apt curl, pip/uv) is a mere aggregate (GPLv2 §2 / GPLv3 §5), NOT
  linked into or combined with our code. It is tracked by an image SBOM (syft/trivy)
  keyed by image digest, not by the Python licence gate (§1a). Pin the base by digest
  and pin pip/uv. Tier C is reworded to "never LINKED INTO OR COMBINED WITH our code in
  the shipped closure" (the base-layer GPL binaries are an aggregate, not a Tier C violation).
- **B) RC1 shipped-set scope is explicit.** #149 gates the **digisearch Python image only**.
  digichat (npm) and all other images are **NOT COVERED** by this gate — an RC1 blocker,
  owner PM/release. The shipped set (images / npm bundles / static exports / PyPI wheels)
  is stated explicitly in §0/§6.
- **C) Deferrals with named owners.** Image-SBOM gate + locked-hash install + CODEOWNERS
  on images.json/licence-policy.json (H5) → **release lane** (needs the RC1 publish workflow).
  npm closure scan (H6) → **PM/release** before digichat ships. These are deferred, not waived.

## 0. Scope and the RC1 shipped set (H6; Chris's ratified B)

Scope: the **shipped dependency closure** of a release — the set of packages
actually distributed in the published images and installed artifacts.
Build-time-only tooling, test-only dependencies and data are outside that
closure only when **measured absent** from every published artifact (§4).

The RC1 shipped set, stated explicitly:

- **digisearch Python image** — the ONLY artifact #149's gate covers
  (`images.json` `published-image`; extras server/ingestion/azure/minilm/
  web-search; rerank/all forbidden as published extras).
- **digichat (npm, node:22-alpine) and every other image** — **NOT COVERED** by
  this gate. digichat is a shipped commercial product; its npm closure scan is
  an **RC1 blocker, owner PM/release** (deferred, not waived — ratification C).
  The §5 npm dispositions (dompurify, caniuse-lite) are recorded policy
  positions; they are enforced nowhere today.
- **Static exports / npm bundles** — the same coverage gap as digichat;
  PM/release own the scan before they ship.
- **PyPI wheels/sdists of our own packages** — none published today (this repo
  has no registry-push workflow). If a publish workflow is added, its outputs
  enter the shipped set and this policy. `role: excluded` in images.json must
  never exempt an image the release workflow actually publishes (H5 — deferred
  to the release lane, not yet enforced).

The gate (`ci/licence-gate/licence_gate.py` + `licence-policy.json`) is the
enforcement point for the digisearch Python closure. What it enforces, and what
remains deferred, is stated in §6 (B1).

## 1. The three tiers

### Tier A — Notice (permissive)
Tier A is a **closed allowlist: exactly the SPDX ids in `licence-policy.json`
`approved`** — not an open-ended example list (L3). MIT-CMU and HPND are in
`approved` (B1 fixed). Any id this section names that is not in `approved` is
a defect in this document, not an open door: the gate fails closed on it.

- **Accept**, with the licence text shipped and a NOTICE entry.
- For Apache-2.0 the NOTICE obligation is enforced as a separate notice gate:
  an allowed expression with unknown, missing or unverified NOTICE evidence
  does **not** pass. Accepted NOTICE evidence kinds are a shipped NOTICE file,
  an attribution licence in NOTICE, or a verified absence bound to the exact
  distributed artifact with a complete member listing (Chris's 2026-11-18
  ruling; see `NOTICE_EVIDENCE_KINDS` in the gate).
- An unverified absence, an incomplete listing or a missing licence copy is a
  gap, never a pass.
- **H2 (enforced):** the notice gate covers every id whose licence requires
  reproduction (MIT, MIT-CMU, HPND, BSD-*, ISC, Zlib, BSL-1.0, PSF, Python,
  CNRI, BlueOak, AFL, MPL, LGPL, CC-BY, Apache), scoped to the **shipped
  closure** — never the whole inventory. Evidence is a shipped licence file or
  a NOTICE entry carrying verbatim text; a wheel opened with no licence file
  blocks unless the NOTICE supplies the text (a verified-absence entry proves
  absence, it does not supply text).

**Tier A-attribution class (H4).** Permissive licences whose core duty is
attribution rather than source reciprocity are Tier A with the same
accept-with-licence-text-and-NOTICE rule: **CC-BY-4.0; OFL-1.1** (only when
unmodified and not sold standalone — OFL §1 forbids standalone sale, §2 permits
bundling with software if copyright + licence ship, §3 reserved-font-name
rules); **Unicode-3.0 / Unicode-DFS; FTL; OLDAP-2.8; PostgreSQL; OpenSSL; curl;
HPND / MIT-CMU**. This resolves the H4 inconsistency: the bundled OpenLDAP,
PostgreSQL, OpenSSL, Unicode and FTL components already accepted inside
psycopg-binary and pypdfium2 (§5) are Tier A-attribution, not "unknown ⇒ Tier C".

### Tier B — Reciprocal-weak (MPL, LGPL, EPL)
- **Accept only when shipped unmodified.**
- **MPL** obligations are file-level: record the exact version and an upstream
  source URL in NOTICE; keep the affected source files unmodified.
- **LGPL** is accepted only when used as a dynamically loaded or imported
  library (not statically linked or copied into our code). Record the exact
  version and upstream source URL in NOTICE. The dynamic-link test applies
  **inside each wheel**, not only at the Python import boundary: record what is
  statically linked into every extension `.so` (e.g. `_psycopg*.so`) — see §3
  Q3 (M4).
- **Binary source route (H1) [counsel].** For LGPL/MPL *binaries*, "version +
  upstream URL" is likely insufficient: record also a durable
  corresponding-source location we control (release asset or mirror) plus a
  written offer in NOTICE. Whether a third-party pointer suffices versus a
  self-hosted mirror is an open counsel question (Chris engages counsel
  himself — ratification A); not yet enforced. The combined work's terms must
  permit modification and reverse engineering for debugging (LGPL-2.1 §6 /
  LGPLv3 §4); our own licence must say so.
- **Any modification of a Tier B package moves it to Tier C. This is a POLICY
  CHOICE, stricter than the licences themselves** (M3): MPL and LGPL legally
  permit modification provided their source obligations are met; we choose not
  to ship modified reciprocal code. Edge cases:
  - Patched pins, forks, vendored source, rebuilt wheels and auditwheel-repaired
    wheels are **modified** (their bytes differ from the upstream artifact) →
    Tier C.
  - A `uv` constraint override that selects a different upstream version is not
    a byte modification, but it changes the bound artifact and invalidates the
    disposition (§3 re-trigger).
  - Configuration and normal API use are not modification.
  Each acceptance is bound to the exact upstream artifact sha256 and to the lock
  (M5): the gate fails `tier-binding-stale` on a mismatch. The `unmodified`
  condition is an attested record field, not a byte comparison against upstream;
  the gate checks the attestation, not the bytes.

### Tier C — Restricted (GPL, AGPL, proprietary, unknown, field-of-use/NC, or any modified B)
- **Never LINKED INTO OR COMBINED WITH our code in the shipped closure** (B2
  restatement): no static or dynamic linking into our code, no copying into our
  source, no forming a single program with it.
- **Mere aggregation is not combination.** GPL-licensed OS/base-image packages
  that ship as separate programs alongside our code are an aggregate (GPLv2 §2
  last paragraph / GPLv3 §5) governed by §1a, not a Tier C violation. This
  carve-out does **not** extend to AGPL (network-interaction trigger, §13) or to
  proprietary code: those never ship in a published image, even as aggregate,
  without a counsel-approved exception.
- **Field-of-use, non-commercial or behavioural-use restrictions are Tier C**
  (H4), however "open" the licence looks: CC-BY-NC, OpenRAIL use clauses,
  Llama-style community licences, "research only" terms. A non-commercial
  dataset or model may not ship in a commercial product.
- **Share-alike data licences (CC-BY-SA, ODbL) are Tier C-review** (H4): they
  may not ship until counsel confirms the share-alike scope for our use
  [counsel — Chris].
- Make it optional and user-installed, or replace it with a permissive
  alternative. A restricted package may exist as a documented, user-opted
  extra; it is not redistributed in a default image or install.

## 1a. OS / base-image layer (mere aggregate) — B2, ratified A

The published digisearch image is `FROM python:3.12-slim` (Debian trixie
userland) plus `apt-get install curl`, pip and uv. These components are
**redistributed** when we push the image, but they are separate programs
aggregated with our code on the image filesystem — not linked into or combined
with it.

1. **Aggregation position.** Under GPLv2 §2 (last paragraph) and GPLv3 §5, mere
   aggregation of separate, independent works on a volume of a storage or
   distribution medium does not bring the other works under the GPL and does
   not make our code a derivative work. The OS layer is an aggregate; the
   Python closure is a separate work. **This position is untested for container
   images specifically and is pending counsel confirmation [counsel] before
   RC1** (Chris engages counsel himself — ratification A).
2. **Tracked by image SBOM, not the Python gate.** The OS layer is inventoried
   by an image SBOM (syft/trivy) generated from the **built image, keyed by
   image digest**; the release record binds base-image digest + SBOM + Python
   closure. This also makes non-extras installs (`apt-get install`, `COPY` of
   binaries, …) visible as SBOM-vs-inventory findings. The image-SBOM gate
   itself is **deferred to the release lane (H5), not yet enforced**.
3. **What ships there** (base-image leaf, verified against Debian trixie
   copyright files): **12 GPL packages** (bash, coreutils, dpkg, apt, tar, sed,
   grep, gzip, findutils, diffutils, debianutils, readline) **+ 1 LGPL**
   (glibc); ca-certificates = **MPL-2.0** (Mozilla certdata) + GPL-2+ scripts;
   xz-utils GPL tools; curl (curl licence, MIT/X-derived). **pip 26.3 vendors
   18 packages**, including a **second MPL-2.0 certifi copy** outside the
   Python inventory and **5 Apache-2.0 components** with NOTICE obligations.
   These versions are the current Debian archive, not a measured image
   manifest — with a floating base tag and unpinned apt/pip, the exact shipped
   set is only knowable per-build via SBOM.
4. **Corresponding source.** Aggregation does not remove our obligations for
   the GPL/LGPL programs we ourselves redistribute. The release must publish a
   corresponding-source route: Debian source-archive pointers with
   snapshot.debian.org timestamp pins for the exact shipped binary versions,
   or a mirrored source bundle we host. **Open counsel question: is a
   third-party pointer enough for a public container image, or must we mirror
   — and does container aggregation qualify at all?** (GPLv3 §6(d) availability
   duty for the GPL-3+ packages; GPLv2 §3 accompanying-source / written-offer
   rules for the GPL-2+ ones; LGPL-2.1 §6 for glibc.) Undecided; Chris's
   counsel card carries it.
5. **Pins (required; Dockerfile changes owned by the release lane, not yet
   applied).** The base image is pinned **by digest**
   (`python:3.12-slim@sha256:…`), not a floating tag; re-pinning is a
   deliberate, SBOM-diffed change. The unpinned `pip install --upgrade pip` is
   **pinned or dropped**; uv is already pinned (`uv==0.12.24`). pip and uv are
   inventoried as shipped Python packages **including pip's vendored bundle**.
   The apt curl version is recorded from the per-build SBOM (optionally pinned
   against a snapshot source).
6. **NOTICE.** The release NOTICE carries a base-image section: base digest,
   Debian release, GPL/LGPL component list with versions and the source route,
   the curl licence text, pip/uv licences, and the ca-certificates MPL-2.0
   (Mozilla certdata) attribution.

## 2. Alternative-licence choices (elections)

Where a package offers a choice of licence, the recorded election is applied as
data (B1: an `elections` mechanism in the policy JSON, owned by the encoding
child). Default until an election is recorded: **every side of the expression
must be allowed**. Elections are per-version and must be re-checked on any bump.

- **dompurify → Apache-2.0** (Tier A). The upstream expression is
  **MPL-2.0 OR Apache-2.0** — OR, not AND (M1 corrects the earlier row). Under
  Apache-2.0 the obligation is the licence text plus retained copyright headers
  in the minified bundle: DOMPurify ships no NOTICE file, so the bundler must
  not strip `/*! @license */` headers. npm package — not in the digisearch
  Python closure; enforcement waits on the npm scan (H6, PM/release).
- **tld → MPL-1.1 — CONDITIONAL / DORMANT (NOT SHIPPED)** (M2). Applies only if
  web-extract is ever promoted to a published image. Rationale: of the three
  options (MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later), GPL-2.0-only is Tier C
  (strong copyleft), LGPL-2.1+ would impose combined-work source/relink duties,
  and MPL-1.1 is the weakest reciprocal option — file-level copyleft confined
  to tld's own files. Note: MPL-1.1 is GPL-incompatible and, unlike MPL-2.0,
  carries §3.2/§3.6 source + notice duties for "Executable" distribution and a
  12-month availability rule for Electronic Distribution Mechanisms; those
  duties attach if the election ever goes live. Re-check the election on any
  tld version bump.
- **pillow 13.0.0 bundled components** (H3): FreeType 2.14.3 → **FTL** (of
  FTL OR GPL-2.0-or-later), with the required documentation credit:
  "Portions of this software are copyright © 2026 The FreeType Project
  (www.freetype.org). All rights reserved."; zstd 1.5.7 → **BSD-3-Clause** (of
  BSD-3-Clause OR GPL-2.0-only). Plus the IJG acknowledgement for libjpeg-turbo:
  "This software is based in part on the work of the Independent JPEG Group."
  Re-check on any pillow bump (component versions move with it).

## 3. Necessity check (before accepting any Tier B or Tier C row, and any bundled-component wheel)

Acceptance of a reciprocal or restricted row requires a recorded answer to:

1. Is it **direct or transitive**, and who pulls it in (the dependency path)?
2. Is there a **maintained permissive alternative that drops in cleanly**?
3. If it is B, is it **unmodified**, and is the MPL/LGPL condition above met?
   **The LGPL dynamic-link test applies inside each wheel: record what is
   statically linked into every extension `.so` (e.g. `_psycopg*.so`), not only
   at the Python import boundary (M4).** The psycopg leaf checked the `.libs/`
   shared objects but did not record static linkage into the extension; that
   check is required.
4. If no drop-in alternative exists, is it genuinely required for the shipped
   use, or can it be made optional / build-only?

**Triggers (H3/H5):** a necessity leaf is required for every Tier B/C row AND
for any wheel that contains a compiled extension, a `*.libs/` directory or
bundled native libraries — whatever its tier. Pillow is the precedent: a Tier A
wheel whose bundled components still needed elections and measured-absence
checks.

One bounded read-only investigation (a necessity leaf) is run per package. Its
written result is attached to the disposition.

**Binding and re-trigger (M5):** each disposition binds to
`name@version + artifact sha256` (plus the necessity-record path and attested
conditions). A version bump, a new extra in a published image, or a lock change
that alters a Tier B/C package's dependency path **invalidates** the recorded
disposition and re-triggers the leaf. The gate fails when a bound version
changes (the record no longer matches and the row reverts to its expression
decision) or when the bound sha256 is no longer among the lock's artifacts for
that `name@version` (`tier-binding-stale`); `assert_policy` also refuses a
disposition whose evidence file is missing.

## 4. Build-only and data classification (H4 rewrite)

**Build-only = MEASURED ABSENT from every published artifact, with the
measurement evidence attached.** Not "pure data", not "build-time tooling" by
assertion. A package cannot be labelled build-only merely to avoid its
obligations: if it is present in a published image or a default install, it is
in the closure and must be tiered. Precedent: caniuse-lite is build-only
because it was measured absent from the digichat standalone runner tree, the
static export and the digisearch closure — not because it is data.

**Data and models that ship are tiered like code.** Attribution-style licences
(CC-BY-4.0, OFL-1.1, Unicode, FTL, …) fall in Tier A-attribution (§1);
field-of-use / non-commercial / behavioural-use restrictions (CC-BY-NC,
OpenRAIL, Llama-style, research-only) are Tier C; share-alike data (CC-BY-SA,
ODbL) is Tier C-review [counsel]. A future seeds dataset or bundled embeddings
model under a non-commercial licence may not ship in a commercial product.

**Runtime-fetched assets.** Assets fetched at runtime by the deployer (e.g. the
minilm model via Hugging Face) are **not redistributed by us**, but their terms
still bind the deployer. They must be documented in a runtime-fetched-assets
list (model, source, licence, who fetches) kept with the release docs — pending,
not yet built. The minilm extra itself ships only permissive Python deps
(onnxruntime MIT, model2vec MIT).

## 5. Recorded package dispositions (FINAL — ratified 2026-11-19; necessity evidence + cross-check)

Chris ratified the provisional directions on 2026-11-19 (see ratification notes).
The necessity leaves (§3) ran as independent read-only children — the original
eight, plus pillow and base-image leaves added after the critical review
(H3/B2/M7); a fresh-context cross-check independently re-derived every
reachability and licence headline for the original eight (no disposition
flipped). Evidence: the scrubbed summaries are committed at
`ci/licence-gate/evidence/<pkg>.md` (M6) and every tier record's
`necessity_record` points at its committed file; the raw leaves remain in the
lane's `.agent-tmp/necessity/` scratch, with the cross-check at
`.agent-tmp/necessity/crosscheck/review.md` (licence-ci worktree @96a0c70f,
uv.lock blob 081fa250). Shipped closure = the digisearch published image (extras
server/ingestion/azure/minilm/web-search; rerank/all forbidden) — the full RC1
shipped set is stated in §0.

| Package | Final disposition | Evidence / obligations |
|---|---|---|
| psycopg, psycopg-binary (LGPL-3.0-only) | ACCEPT Tier B unmodified + NOTICE | Shipped server→digikey→psycopg[binary]; verbatim PyPI wheels, dynamic import (LGPL met); no permissive drop-in (asyncpg asyncio-only, pg8000 needs dialect change). NOTICE: version+URL plus bundled libpq (PostgreSQL), OpenSSL 3.5.4 (Apache-2.0), OpenLDAP, Cyrus SASL, krb5 (MIT) and the two LGPL-2+ libs (keyutils-libs, glibc libcrypt); no GPL code ships. Post-review: durable corresponding-source route for the bundled LGPL binaries pending counsel (H1); the M4 static-linkage check for `_psycopg*.so` is PENDING attestation: the gate does not check it, and the acceptance rests on the `unmodified` and `dynamic_link` attestations until the leaf records it. |
| certifi (MPL-2.0) | ACCEPT Tier B + NOTICE | Shipped transitive httpx→certifi (marker-free); wheel byte-identical to PyPI (unmodified); no drop-in (httpx/httpcore/requests hard-require it). NOTICE: 2026.10.23 + github.com/certifi/python-certifi. |
| tqdm (MIT AND MPL-2.0) | ACCEPT Tier B + NOTICE | Shipped transitive chonkie/model2vec/huggingface-hub; conjunctive licence (conservative Tier B); unmodified; huggingface-hub subclasses tqdm (no drop-in). NOTICE: 4.70.0 + URL + MPL (Casper da Costa-Luis) and MIT (Google Inc., Noam Yorav-Raphael) attributions. |
| tld (MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later) | NOT SHIPPED — no #149 action; election conditional/dormant (§2, M2) | Rides web-extract (NOT selected; #134 quarantine in pyproject + Dockerfile); the selected web-search extra carries no tld. tldextract is NOT a clean drop-in (courlan API differs); courlan 1.5.0 dropped tld (future lock bump). MPL-1.1 election + NOTICE apply only if web-extract is ever promoted to a published image; re-check per version. |
| pypdfium2 (bundled components) | REPLACE pdfplumber→pypdf (own small PR) | Shipped ingestion→pdfplumber→pypdfium2 but the binary is DORMANT (text-only extract_text; 0 to_image sites); pypdf (BSD-3) is clean at use-level. Cross-check HIGH (L2): the shipped icu.txt is headed Unicode License V3 but ALSO carries GPL-2+/GPL-3+ grant boilerplate under the Autoconf special exception, covering ICU build scripts (aclocal.m4, config.guess) — copyleft TEXT ships in the wheel's licence data; no GPL-covered CODE ships (69-member listing verified; the covered build scripts are not wheel members). `notices.json` now carries the corrected icu entry (L2, 2026-11-19) with the explicit false-positive carve-out (pandas precedent: build-script licence text is not distributed code, so it is not Tier C). The ratified fallback is an interim Tier A acceptance bound to the wheel sha256 + NOTICE entry; the gate reports it in `pending_replacements` until the replacement lands. Replacement resolves it cleanly and must update test_product_gate.py:170,245-261. |
| caniuse-lite (CC-BY-4.0, npm) | BUILD-ONLY — no NOTICE for #149 | Measured absent from the digichat standalone runner tree, the static export and the digisearch closure (§4: build-only by measurement, H4); build-time browserslist data (next/browserslist). If ever shipped: a CC-BY-4.0 attribution line (Tier A-attribution). |
| cuda-bindings (Apache-2.0, since the 13.4.1 floor) | NOT SHIPPED — Tier A, optional extra | Only rerank/all (forbidden published extras)→sentence-transformers→torch(CUDA)→cuda-bindings. CPU default holds by construction (minilm→onnxruntime MIT, chonkie→model2vec MIT). Apache-2.0 since 13.4.1 (#245; PyPI license_expression, wheel bundles the Apache-2.0 LICENSE), so redistribution would be permitted with attribution — it still does not happen: GPU is an optional user-installed extra. M7: the rerank extra still DECLARES the NVIDIA chain in published metadata even though nothing is redistributed — install docs must state "rerank installs NVIDIA proprietary components under NVIDIA's licence" (docs change pending; that refers to the proprietary members of the chain, not to cuda-bindings, which is Apache-2.0); no published wheel/sdist of ours may vendor NVIDIA files. Inventory is missing 15 GPU-chain rows (base-image leaf lists them; the review's count of 5 corrected to 15 — rows owned by the encoding child); nvidia-nvshmem-cu13's locked wheel URL 404s (same sha256, re-published under a manylinux-alias filename) — a lock refresh fixes it; affects the forbidden extra only. |
| pillow (MIT-CMU + bundled components) | ACCEPT Tier A + NOTICE + elections — TIME-BOXED to pdfplumber's presence (H3/L2) | Bundled-component leaf ran (H3): all bundled native components permissive/public-domain once the FTL + BSD-3 elections are recorded (§2); libimagequant (GPL-3.0+) and FriBiDi (LGPL-2.1+) measured ABSENT (SBOM over-list; fribidi-shim is MIT-CMU and dlopens only). Shipped Linux wheel sha256-bound to uv.lock (42d63be3…); all third-party licence texts already ship inside the wheel (1,574-line LICENSE). NOTICE must add the IJG acknowledgement, the FTL credit line and the component attributions (§2; draft in the leaf). MIT-CMU is in `approved` (B1 fixed), so the row accepts on its expression; the closure NOTICE gate is satisfied by the licence texts that ship inside the wheel. L2: pillow's only lock parents are pdfplumber and excluded matplotlib, so pillow DROPS from the closure once pdfplumber→pypdf lands — re-measure after the replacement PR; if absent, mark NOT SHIPPED and keep the leaf on file for any re-introduction. |
| matplotlib (PSF-derived prose licence + bundled fonts) | NOT SHIPPED for #149 (H3 row split) | Not in the digisearch closure: its only parents are digigraph and digiquant[visualization], both `role: excluded`; CI runner-download contracts install it on runners only, not distribution. If ever shipped it needs its own leaf: the licence is PSF-derived prose (LicenseRef, not an SPDX expression) and the bundled fonts need attribution — DejaVu (Bitstream Vera/Arev), STIX (OFL-1.1, modified upstream OTF→TTF so OFL §3 reserved-name rules apply), BaKoMa/AMS. OFL-1.1 was untiered; it is now Tier A-attribution (H4) with the unmodified/not-sold-standalone condition. |
| pandas (BSD-3 + bundled components) | NOT SHIPPED — Tier A + NOTICE conditional | Only edgar-corpus/all/lightrag extras + excluded digiquant + runner. CORRECTION: no GPL-covered files exist — the wheel is BSD-3 + 13 permissive bundled components (musl is MIT); the "GPL" strings are 9 PSF/CNRI historical prose lines. The earlier "bundled GPL texts" premise was false. If ever shipped: Tier A + combined licence + NOTICE (Apache components need attribution). |
| dompurify (MPL-2.0 OR Apache-2.0, npm) | ELECT Apache-2.0 (§2) | Ratified election; Tier A under Apache-2.0. M1: the expression is OR (the earlier AND was wrong). Apache obligation: licence text + retained copyright headers in the minified bundle (no upstream NOTICE file; bundler must keep `/*! @license */`). npm package, not in the digisearch Python closure; enforcement waits on the npm scan (H6, PM/release). |

Cross-check objections resolved: HIGH pypdfium2 icu.txt caveat recorded above (REPLACE
stands); MEDIUM the dispatcher closure file is not the exact image set (the export
included 6 dev-group + 3 win32 pins the Dockerfile omits; a marker-filtered recompute
agrees on every relevant package — no verdict affected); LOW cosmetic count/wording
items in the leaf results (pandas member count, tqdm licence header, tld wheel not
kept) flip no disposition. The post-review pillow and base-image leaves address
H3/B2/M7; their results are cited in the rows above and in §1a.

## 6. Enforcement — what is built, what is not (B1 honesty)

**Enforced today.** The tier semantics in §1–§4 are encoded as data in
`licence-policy.json` and **read** by `licence_gate.py` at runtime
(`set_tier_policy`); a malformed record is a structured input error (exit 2),
never a silent edit. On the ratified digisearch closure the gate exits 0:
1,687 inventory rows (1,682 allowed by expression or a bound tier record, 5
`not-shipped`, 0 notice-blocking, 0 findings), the digisearch notice gate is
`evidenced`, the release acceptance is `pass`, and `pending_replacements` lists
pypdfium2 until its replacement lands. Of the 1,682 allowed rows, 1,677 are allowed by
expression, 4 by bound Tier B records and 1 by the pypdfium2 interim record.

- **Tier A** is a closed allowlist — exactly the ids in `approved` (18 ids,
  including MIT-CMU and HPND) — plus the two whole-string Apache aliases and
  listed exceptions on permissive ids.
- **Tier B** is data, not a licence-id allowance. Each record in
  `tier_b_acceptances` binds package name@version + artifact sha256 +
  necessity-record path + attested conditions (unmodified, dynamic-link,
  NOTICE entry id). The gate fails the row with `tier-conditions-unmet`,
  `tier-notice-missing`, `tier-binding-stale` or `tier-record-invalid` rather
  than accepting a bare MPL/LGPL id. MPL-1.1/MPL-2.0/LGPL/EPL are **not** in
  `approved`.
- **OR-elections** are data (`elections`), applied by the parser; without an
  election every side of an AND/OR must still be allowed.
- **Tier C** is the restricted list (`tier_c_restricted`: GPL/AGPL ids) with a
  sharp `tier-c-restricted` reason; every unknown id still fails closed.
- **Build-only / not-shipped** (`not_shipped`: tld, pandas, caniuse-lite,
  cuda-bindings, matplotlib) suppresses the inventory finding and fails closed
  (`not-shipped-in-closure`) if such a row ever appears in a published closure.
- **NOTICE (H2)** is enforced on the shipped closure for every
  reproduction-required id (`closure_notice_required`: MIT, MIT-CMU, HPND,
  BSD-2/3-Clause, ISC, Zlib, BSL-1.0, PSF-2.0, Python-2.0, CNRI-Python,
  BlueOak-1.0.0, AFL-2.1, MPL-1.1/2.0, LGPL-2.1/3.0, CC-BY-4.0, Apache-2.0).
  Evidence is a shipped licence file or a NOTICE entry carrying verbatim text;
  `artifact-opened-no-licence-file` blocks unless the NOTICE supplies the text
  (a verified-absence entry proves absence, it does not supply text).
- **M5 binding**: a version bump drops the record (the row reverts to its
  expression decision); a sha256 outside the lock's artifacts for that
  name@version is `tier-binding-stale`.
- **M6 evidence**: every disposition's `necessity_record` must be a committed
  file under `ci/licence-gate/evidence/`; a scratch or deleted path is exit 2.

**Tier B acceptance is a per-row record** (B1 concession): it binds package
name + version + artifact sha256 + necessity-record path + attested conditions
(unmodified, dynamic, NOTICE entry id) — not a licence id. "No per-row
exceptions" holds for Tier A only; §3 requires a per-package necessity answer
for B/C.

- The tier encoding, `notices.json` corrections and the gate tests are in this
  change; `inventory.json` and `uv.lock` are untouched (the inventory is bound
  to the lock blob).
- Provenance: commits for this change are authored with the machine's configured
  git identity (Chris) and carry a `Co-Authored-By` trailer naming the implementing
  model. The machine identity is a local convenience, not an approval: no commit
  here is a PR, push or merge.
- A replacement (tld→tldextract, pdfplumber→pypdf, etc.) is its **own small PR**
  with tests, CI and a different-family review. While an interim acceptance
  still ships, the gate report lists it under `pending_replacements`.
- The independent fresh-context critical review of this document ran 2026-11-19:
  **reject as written**. This revision is the remediation; a **re-requested
  critical review** must pass before #149 merges. Do not merge #149 on the
  strength of CI alone.

**Deferrals — named owners, deferred not waived (Chris's ratified C):**

| Item | Owner | Status |
|---|---|---|
| H5: image-SBOM gate (SBOM package set ⊆ inventory closure + §1a OS layer), locked-hash install (no unconstrained re-resolve, no editable re-resolve), CODEOWNERS on images.json/licence-policy.json, `published-image` derived from the release workflow's push targets | **release lane** | deferred — needs the RC1 publish workflow; not yet enforced |
| H6: npm closure scan for digichat (standalone node_modules + client bundle licence scan) | **PM/release** | deferred — RC1 blocker before digichat ships |
| §1a pins: base-image digest pin, pip pin/drop, curl version record; pip/uv + vendored-bundle inventory rows | **release lane** (Dockerfile) / encoding child (inventory) | required, not yet applied |
| H1, B2, H4 counsel questions (LGPL binary source route; container aggregation + pointer-vs-mirror; CC-BY/OFL shipped-data terms; NVIDIA optional-extra declaration) | **Chris** (engages counsel himself — ratification A; brief: the 2026-11-19 licences counsel brief (outside this repository)) | answers gate RC1 (2026-12-18), not #149's gate code |
| H2: notice gate extended to every reproduction-required id, scoped to the shipped closure | tier-encoding child | gate evidence check only — the gate checks NOTICE evidence on the shipped closure (§6); the four shipped rows whose wheels carry no licence file are evidenced by verbatim NOTICE text in `notices.json`. The gate does not generate or ship the NOTICE file (next row) |
| NOTICE file generation and shipping: generate the release NOTICE file from `notices.json` and copy it into the published digisearch image, so the notice text ships with the artifact | **release lane** | deferred — **RC1 blocker**; not implemented. The gate verifies evidence, not the shipped file |
| M7: 15 missing GPU-chain inventory rows; install-docs NVIDIA note; no-NVIDIA-vendoring check on any future published wheel/sdist | release lane (inventory is lock-bound) / release docs (note) | pending — not in this change; `inventory.json` and `uv.lock` are untouched |
| M6: publish the evidence — move scrubbed leaf summaries into tracked `ci/licence-gate/evidence/<pkg>.md` and commit POLICY.md | this change | **DONE** — evidence is committed and referenced by every disposition; a missing path is exit 2 |

Forgejo issue numbers: none is verified for any row above. Each row needs its issue before RC1; until one is recorded the issue is unknown, not assumed.

## 7. Embargo (scoped to our prose — L4)

This is compliance documentation. **Our prose** makes no open-source or MIT
claims beyond compliance facts, and records no vendor name, private-client name
or retired codename. Exact strings, where required, live only in an off-repo
local file. **This embargo does not apply to required third-party notices:**
NOTICE must reproduce upstream copyright and attribution lines verbatim,
including organisation names (e.g. the pillow bundled-component attributions in
the leaf's NOTICE draft). Scrubbing applies to our commentary, never to
licence-required text.
