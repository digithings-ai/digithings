# Licence policy (shipped-closure compliance)

What this document is: the rules this project applies to every third-party
component it distributes. The dispositions in §5 are final; the tier semantics
in §1–§4 are encoded as data in `licence-policy.json` and read by
`licence_gate.py`. §6 states exactly what is enforced and what is still deferred
— deferred items gate release, they are not waived. This is compliance
documentation, not marketing (§7).

## 0. Scope and the shipped set

Scope: the **shipped dependency closure** of a release — the packages actually
distributed in published images and installed artifacts. Build-time tooling,
test-only dependencies and data are outside it only when **measured absent**
from every published artifact (§4).

What the gate covers, stated explicitly:

- **digisearch Python image** — the only artifact the gate covers
  (`images.json` `published-image`; extras server/ingestion/azure/minilm/
  web-search; rerank/all forbidden as published extras).
- **digichat and every other npm surface** — **not covered**. digichat is a
  shipped product and its npm closure scan is a release blocker (§6). The npm
  dispositions in §5 are recorded positions that nothing enforces today.
- **PyPI wheels/sdists of our own packages** — none published today. If a
  publish workflow is added, its outputs join the shipped set. A
  `role: excluded` row in `images.json` must never exempt an image the release
  workflow actually publishes.

## 1. The three tiers

### Tier A — Notice (permissive)

A **closed allowlist: exactly the SPDX ids in `licence-policy.json` `approved`**,
not an open-ended example list. Any id named here that is not in `approved` is a
defect in this document, not an open door — the gate fails closed on it.

- **Accept**, with the licence text shipped and a NOTICE entry.
- For Apache-2.0 the NOTICE duty is a separate gate: an allowed expression with
  unknown, missing or unverified NOTICE evidence does not pass. Accepted
  evidence kinds are a shipped NOTICE file, an attribution licence in NOTICE, or
  a verified absence bound to the exact distributed artifact with a complete
  member listing.
- An unverified absence, an incomplete listing or a missing licence copy is a
  gap, never a pass.
- The notice gate covers every id whose licence requires reproduction (MIT,
  MIT-CMU, HPND, BSD-*, ISC, Zlib, BSL-1.0, PSF, Python, CNRI, BlueOak, AFL,
  MPL, LGPL, CC-BY, Apache), scoped to the **shipped closure** — never the whole
  inventory. Evidence is a shipped licence file or a NOTICE entry carrying
  verbatim text; a wheel opened with no licence file blocks unless the NOTICE
  supplies the text (a verified-absence entry proves absence, it does not supply
  text).

**Tier A-attribution.** Permissive licences whose duty is attribution rather
than source reciprocity take the same accept-with-licence-text-and-NOTICE rule:
**CC-BY-4.0; OFL-1.1** (only unmodified and not sold standalone — OFL §1
forbids standalone sale, §2 permits bundling when copyright and licence ship,
§3 governs reserved font names); **Unicode-3.0 / Unicode-DFS; FTL; OLDAP-2.8;
PostgreSQL; OpenSSL; curl; HPND / MIT-CMU**. Bundled OpenLDAP, PostgreSQL,
OpenSSL, Unicode and FTL components accepted inside psycopg-binary and
pypdfium2 (§5) are therefore Tier A-attribution, not "unknown ⇒ Tier C".

### Tier B — Reciprocal-weak (MPL, LGPL, EPL)

- **Accept only when shipped unmodified.**
- **MPL** duties are file-level: record the exact version and upstream source
  URL in NOTICE; keep the affected source files unmodified.
- **LGPL** is accepted only when used as a dynamically loaded or imported
  library, never statically linked or copied into our code. Record the exact
  version and upstream source URL in NOTICE. The dynamic-link test applies
  **inside each wheel**, not only at the Python import boundary: record what is
  statically linked into every extension `.so` (e.g. `_psycopg*.so`) — §3 Q3.
- **Binary source route.** For LGPL/MPL *binaries* "version + upstream URL" is
  likely insufficient: record also a durable corresponding-source location we
  control (release asset or mirror) plus a written offer in NOTICE. Whether a
  third-party pointer suffices is a counsel question still open (§6). The
  combined work's terms must permit modification and reverse engineering for
  debugging (LGPL-2.1 §6 / LGPLv3 §4).
- **Any modification of a Tier B package moves it to Tier C — a policy choice,
  stricter than the licences themselves.** MPL and LGPL legally permit
  modification provided their source duties are met; we choose not to ship
  modified reciprocal code. Edge cases:
  - Patched pins, forks, vendored source, rebuilt wheels and auditwheel-repaired
    wheels are **modified** (their bytes differ from upstream) → Tier C.
  - A `uv` constraint override that selects a different upstream version is not
    a byte modification, but it changes the bound artifact and invalidates the
    disposition (§3 re-trigger).
  - Configuration and normal API use are not modification.
  - Each acceptance binds to the exact upstream artifact sha256 and to the lock;
    the gate fails `tier-binding-stale` on a mismatch. The `unmodified`
    condition is an attested record field, not a byte comparison against
    upstream: the gate checks the attestation, not the bytes.

### Tier C — Restricted (GPL, AGPL, proprietary, unknown, field-of-use/NC, or any modified B)

- **Never linked into or combined with our code in the shipped closure**: no
  static or dynamic linking into our code, no copying into our source, no
  forming a single program with it.
- **Mere aggregation is not combination.** GPL-licensed OS and base-image
  packages that ship as separate programs alongside our code are an aggregate
  (GPLv2 §2 last paragraph / GPLv3 §5) governed by §1a, not a Tier C violation.
  The carve-out does not extend to AGPL (network-interaction trigger, §13) or to
  proprietary code: those never ship in a published image, even as aggregate,
  without a counsel-approved exception.
- **Field-of-use, non-commercial and behavioural-use restrictions are Tier C**
  however open the licence looks: CC-BY-NC, OpenRAIL use clauses, Llama-style
  community licences, "research only" terms. A non-commercial dataset or model
  may not ship in a commercial product.
- **Share-alike data licences (CC-BY-SA, ODbL) are Tier C-review**: they do not
  ship until counsel confirms the share-alike scope for our use.
- Make it optional and user-installed, or replace it with a permissive
  alternative. A restricted package may exist as a documented, user-opted extra;
  it is not redistributed in a default image or install.

## 1a. OS and base-image layer (mere aggregate)

The published digisearch image is `FROM python:3.12-slim` plus
`apt-get install curl`, pip and uv. These components are **redistributed** when
the image is pushed, but they are separate programs aggregated with our code on
the image filesystem — not linked into or combined with it.

1. **Aggregation position.** Under GPLv2 §2 (last paragraph) and GPLv3 §5,
   aggregation of separate, independent works on a distribution medium does not
   bring the other works under the GPL and does not make our code a derivative.
   The OS layer is an aggregate; the Python closure is a separate work. The
   position is untested for container images specifically and awaits counsel
   confirmation (§6).
2. **Tracked by image SBOM, not the Python gate.** The OS layer is inventoried
   by an image SBOM (syft/trivy) generated from the built image and keyed by
   image digest; the release record binds base-image digest + SBOM + Python
   closure. Non-extra installs (`apt-get install`, `COPY` of binaries) surface
   as SBOM-vs-inventory findings. The image-SBOM gate itself is deferred (§6).
3. **Corresponding source.** Aggregation does not remove our obligations for the
   GPL/LGPL programs we redistribute. The release must publish a
   corresponding-source route: Debian source-archive pointers with
   snapshot.debian.org timestamp pins for the exact shipped binary versions, or
   a mirrored source bundle we host. Whether a third-party pointer suffices, and
   whether container aggregation qualifies at all, is open counsel business
   (§6; GPLv3 §6(d), GPLv2 §3, LGPL-2.1 §6).
4. **NOTICE.** The release NOTICE carries a base-image section: base digest,
   Debian release, GPL/LGPL component list with versions and the source route,
   the curl licence text, pip/uv licences, and the ca-certificates MPL-2.0
   attribution.

## 2. Alternative-licence choices (elections)

Where a package offers a choice of licence, the recorded election is applied as
data (`elections` in the policy JSON). Default until an election is recorded:
**every side of the expression must be allowed**. Elections are per-version and
are re-checked on any bump.

- **dompurify → Apache-2.0** (Tier A). The upstream expression is
  **MPL-2.0 OR Apache-2.0** — OR, not AND. Under Apache-2.0 the duty is the
  licence text plus retained copyright headers in the minified bundle:
  DOMPurify ships no NOTICE file, so the bundler must not strip
  `/*! @license */` headers. npm package, not in the digisearch Python closure;
  enforcement waits on the npm scan (§6).
- **tld → MPL-1.1 — conditional and dormant, not shipped.** Applies only if
  web-extract is ever promoted to a published image. Of the three options
  (MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later), GPL-2.0-only is Tier C,
  LGPL-2.1+ would impose combined-work source and relink duties, and MPL-1.1 is
  the weakest reciprocal option — file-level copyleft confined to tld's own
  files. MPL-1.1 is GPL-incompatible and, unlike MPL-2.0, carries source and
  notice duties for executable distribution plus a 12-month availability rule
  for electronic distribution; those attach if the election ever goes live.
- **pillow bundled components.** FreeType → **FTL** (of FTL OR GPL-2.0-or-later)
  with the required credit: "Portions of this software are copyright © 2026 The
  FreeType Project (www.freetype.org). All rights reserved."; zstd →
  **BSD-3-Clause** (of BSD-3-Clause OR GPL-2.0-only). Plus the IJG
  acknowledgement for libjpeg-turbo: "This software is based in part on the work
  of the Independent JPEG Group." Re-check on any pillow bump — component
  versions move with it.

## 3. Necessity check

Acceptance of a Tier B or Tier C row, and of any wheel carrying a compiled
extension, a `*.libs/` directory or bundled native libraries, requires a
recorded answer to:

1. Is it **direct or transitive**, and who pulls it in?
2. Is there a **maintained permissive alternative that drops in cleanly**?
3. If it is B, is it **unmodified**, and is the MPL/LGPL condition met? The LGPL
   dynamic-link test applies inside each wheel: record what is statically linked
   into every extension `.so` (e.g. `_psycopg*.so`), not only at the Python
   import boundary.
4. If no drop-in exists, is it genuinely required, or can it be made optional
   or build-only?

The written result of that investigation is attached to the disposition and
committed under `ci/licence-gate/evidence/`.

**Binding and re-trigger.** Each disposition binds to `name@version + artifact
sha256` plus its necessity record and attested conditions. A version bump, a new
extra in a published image, or a lock change that alters a Tier B/C package's
dependency path **invalidates** the record and re-triggers the check. The gate
fails when the bound version changes, when the bound sha256 is no longer among
the lock's artifacts for that `name@version` (`tier-binding-stale`), or when the
evidence file is missing.

## 4. Build-only and data classification

**Build-only means measured absent from every published artifact, with the
measurement evidence attached** — not "pure data", not "build-time tooling" by
assertion. A package cannot be labelled build-only to avoid its obligations: if
it is in a published image or a default install, it is in the closure and must
be tiered. caniuse-lite is build-only because it was measured absent, not
because it is data.

**Data and models that ship are tiered like code.** Attribution-style licences
are Tier A-attribution (§1); field-of-use, non-commercial and behavioural-use
restrictions are Tier C; share-alike data is Tier C-review. A seeds dataset or
bundled embeddings model under a non-commercial licence may not ship in a
commercial product.

**Runtime-fetched assets.** Assets a deployer fetches at runtime (for example
the minilm model via Hugging Face) are not redistributed by us, but their terms
bind the deployer. They are documented in a runtime-fetched-assets list (model,
source, licence, who fetches) kept with the release docs — pending (§6).

## 5. Recorded package dispositions

Ratified and final. Per-component licence expressions and artifact digests live
in `inventory.json` and `notices.json`; the rows below carry only what those
records cannot: the obligation that follows from the disposition.

| Package | Disposition | Obligation / open item |
|---|---|---|
| psycopg, psycopg-binary (LGPL-3.0-only) | ACCEPT Tier B unmodified + NOTICE | Shipped server→digikey→psycopg[binary]; verbatim PyPI wheels, dynamic import; no permissive drop-in (asyncpg is asyncio-only, pg8000 needs a dialect change). NOTICE carries version + URL plus bundled libpq (PostgreSQL), OpenSSL 3.5.4 (Apache-2.0), OpenLDAP, Cyrus SASL, krb5 (MIT) and the two LGPL-2+ libraries (keyutils-libs, libcrypt); no GPL code ships. Open: a durable corresponding-source route for the bundled LGPL binaries (§6, counsel), and the static-linkage record for `_psycopg*.so` — the acceptance rests on the `unmodified` and `dynamic_link` attestations until that record exists. |
| certifi (MPL-2.0) | ACCEPT Tier B + NOTICE | Shipped transitively via httpx; unmodified; no drop-in. NOTICE carries version and upstream URL. |
| tqdm (MIT AND MPL-2.0) | ACCEPT Tier B + NOTICE | Shipped transitively; conjunctive expression treated conservatively as Tier B; unmodified; huggingface-hub subclasses it. NOTICE carries the MPL and MIT attributions. |
| pypdfium2 (bundled components) | REPLACE pdfplumber → pypdf | Shipped via ingestion→pdfplumber, but the binary is dormant (text-only extraction), and pypdf is clean at use level. The shipped icu notice carries GPL grant boilerplate covering ICU build scripts that are not wheel members — licence text, not distributed code, so not Tier C. Until the replacement lands the row ships under an interim Tier A acceptance bound to the wheel sha256, and the gate lists it under `pending_replacements`. |
| pillow (MIT-CMU + bundled components) | ACCEPT Tier A + NOTICE + elections — time-boxed | All bundled native components are permissive or public domain once the FTL and BSD-3 elections are recorded (§2); libimagequant (GPL-3.0+) and FriBiDi (LGPL-2.1+) are measured absent. The wheel carries its third-party licence texts. NOTICE must add the IJG acknowledgement, the FreeType credit and the component attributions. pillow drops out of the closure once pdfplumber→pypdf lands; re-measure then and re-tier if it disappears. |

Not in the released closure, and why (record: `licence-policy.json`
`not_shipped`): **tld** — rides the unselected web-extract extra, election
dormant; **caniuse-lite** — build-only by measurement; **cuda-bindings** — only
the forbidden rerank/all extras reach it, so GPU stays an optional user-installed
extra, and install docs must say that rerank installs NVIDIA proprietary
components under NVIDIA's licence; **matplotlib** — reached only by excluded
roles, and if ever shipped needs its own leaf for a PSF-derived prose licence
plus font attribution (DejaVu, BaKoMa/AMS, and STIX whose upstream
OTF→TTF modification triggers OFL §3 reserved-name rules); **pandas** — only
excluded extras, and it carries no GPL-covered files.
**dompurify** — npm, elected Apache-2.0 per §2, enforced nowhere until the npm
scan exists.

## 6. Enforcement — what is built, what is not

**Enforced today.** The tier semantics in §1–§4 are data in
`licence-policy.json`, **read** by `licence_gate.py` at runtime; a malformed
record is a structured input error, never a silent edit.

- **Tier A** is the closed allowlist in `approved` (18 ids, including MIT-CMU
  and HPND) plus the whole-string Apache aliases and the listed exceptions on
  permissive ids.
- **Tier B** is data, not a licence-id allowance. Each record in
  `tier_b_acceptances` binds name@version + artifact sha256 + necessity-record
  path + attested conditions (unmodified, dynamic-link, NOTICE entry). The gate
  fails the row with `tier-conditions-unmet`, `tier-notice-missing`,
  `tier-binding-stale` or `tier-record-invalid` rather than accepting a bare
  MPL/LGPL/EPL id; those ids are not in `approved`.
- **OR-elections** are data, applied by the parser; without an election every
  side of an AND/OR must still be allowed.
- **Tier C** is the restricted id list with a sharp `tier-c-restricted` reason;
  every unknown id fails closed.
- **Build-only / not-shipped** entries suppress the inventory finding and fail
  closed (`not-shipped-in-closure`) if such a row appears in a published
  closure.
- **NOTICE** is enforced on the shipped closure for every reproduction-required
  id. Evidence is a shipped licence file or a NOTICE entry carrying verbatim
  text; a wheel opened with no licence file blocks unless the NOTICE supplies
  the text.
- **Binding** fails `tier-binding-stale` on a version or sha256 mismatch;
  **evidence** requires every disposition's necessity record to be a committed
  file under `ci/licence-gate/evidence/` — a scratch or deleted path is an
  input error.
- **NOTICE generation and shipping (#135), with caveat.**
  `ci/licence-gate/generate_notice.py` (stdlib; `--check` exits 1 on drift)
  writes the Python-package section of `digisearch/NOTICE` between the BEGIN and
  END marker lines, from the same closure the gate evaluates. The hand-written
  base-image section above BEGIN is never read for content or rewritten. The
  Dockerfile copies that one file into the image.
  - *Shape decision (Chris):* extend `digisearch/NOTICE` with the generated
    block rather than shipping a separate file.
  - *Platform scope (Chris):* linux. Uv has no `--python-platform` flag on the
    pinned versions (0.10.2, 0.12.24), so the scope is a marker filter:
    `RELEASE_TARGET` (sys_platform linux, posix, cpython, python 3.12) drops only
    rows whose markers are provably false on that target. Unparseable or
    undeclared markers keep the row (fail closed).
  - *Binding:* each evidenced row needs its exact line (name, version, kind,
    `artifact_sha256`, `text_sha256` or `-`). Otherwise the gate fails
    `shipped-notice-evidence-missing`. The obligation covers published images
    that declare `notice_path` or have evidenced rows.
  - *Caveat, not done:* `notices.json` holds digests and kinds, not verbatim
    licence or copyright text, so the shipped NOTICE binds each row by digest
    only. The text itself still has to be reproduced from upstream and
    checked by counsel. Until then this item is not fully complete.

An interim acceptance that still ships is listed under `pending_replacements` in
the gate report. A replacement (pdfplumber→pypdf, and any future one) is its own
change with tests and an independent review.

**Server-side coverage gaps, deliberately stated:** the gate covers the
digisearch Python image only. digichat and the other npm surfaces are not
covered (§0). For the digisearch image the gate also checks that the shipped
NOTICE carries each evidenced row's line (see the NOTICE bullet above). It does
not check verbatim licence text, which the repo does not hold.

**Deferred — deferred, not waived.** Each item gates release:

| Item | Status |
|---|---|
| Image-SBOM gate (SBOM package set ⊆ inventory closure and §1a OS layer), locked-hash install, CODEOWNERS on `images.json` / `licence-policy.json`, `published-image` derived from the release workflow's push targets | deferred; needs the publish workflow |
| npm closure scan for digichat (standalone `node_modules` + client bundle) | deferred; blocks digichat shipping |
| §1a pins: base-image digest pin, pip pin or drop, curl version record; pip/uv and vendored-bundle inventory rows | required, not yet applied |
| Counsel questions: LGPL binary source route (pointer vs mirror); container aggregation and the OS-layer source route; share-alike shipped-data scope; NVIDIA optional-extra declaration | open; answers gate release, not the gate code |
| NOTICE generation and shipping for digisearch (generated Python section, gate check, linux scope) | done with caveat (§6 NOTICE bullet, #135); verbatim licence text still missing from the repo, so not fully complete |
| GPU-chain inventory rows, the install-docs NVIDIA note (§5), and the check that no published wheel/sdist of ours vendors NVIDIA files | pending; `inventory.json` and `uv.lock` are untouched by it |
| Runtime-fetched-assets list (§4) | pending |

## 7. Embargo (scoped to our prose)

This is compliance documentation. **Our prose** makes no open-source or MIT
claims beyond compliance facts, and records no vendor name, private-client name
or retired codename. Exact strings, where required, live only in an off-repo
local file. **This embargo does not apply to required third-party notices:**
NOTICE must reproduce upstream copyright and attribution lines verbatim,
including organisation names. Scrubbing applies to our commentary, never to
licence-required text.
