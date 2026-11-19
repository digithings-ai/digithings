# tld 0.13.2 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/tld/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**NOT-SHIPPED / optional user-installed extra — keep the status quo; no replacement PR needed for #149.**

- Verdict: NOT in the digisearch published image. Classification is optional user-installed extra (not build-only tooling, not test-only, not pure data): an optional runtime extra the release contract deliberately excludes.
- Exact path, all edges unconditional with no environment markers anywhere in the chain: `digisearch[web-extract] → trafilatura 2.2.0 → courlan 1.4.0 → tld 0.13.2`.
- Second entrance: `digisearch[all]` also lists trafilatura and folds in `[web-extract]`; `all` is not selected either.
- Why it does not ship: the image contract selects only server/ingestion/azure/minilm/web-search, with `selects_web_search=true`, `selects_rerank=false`, `selects_all=false`. web-extract is not in the list. The selected web-search extra is ddgs, digifetch, markdownify, readability-lxml only — no trafilatura/courlan/tld. The Dockerfile comment states trafilatura stays on web-extract, which this image does not install, and the pyproject documents the deliberate quarantine.
- Dispatcher closure: 0 matches for `tld|courlan|trafilatura`. The lock trace agrees; no discrepancy.
- The only gate is extra selection, not markers: the wheel is `py2.py3-none-any` and the chain would install fine on Linux x86_64 CPython 3.12 IF web-extract were selected.
- Earlier note "tld extra-only / web-search selected by both image contracts" conflated **web-search** with **web-extract**; web-search is selected but contains no tld.
- No other consumer: the only edge into tld is courlan; the only edge into courlan is trafilatura; the only edges into trafilatura are digisearch's web-extract/all extras. tld IS installed in the CI runner venvs (`uv sync --all-packages --all-extras`) — runner-download, not shipped. Users who opt into `digisearch[web-extract]` or `[all]` also get it.
- Runtime behaviour without tld: the shipped extractor imports trafilatura lazily inside `_via_trafilatura`, catches ImportError and returns None; `extract_markdown` falls back to readability-lxml plus markdownify, both in the shipped web-search extra. The image functions without tld.

## Licence facts

- Recorded in the inventory: expression `MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later`, `metadata_kind=expression`, `notice_status=licence-file-present-no-notice`.
- Verified against the artifact: the downloaded wheel's sha256 (`9b8fdbdb…f4e0c`) matches the lock pin. The wheel ships `LICENSE.rst` offering the three options at the user's choice, plus full texts `LICENSE_GPL2.0.txt`, `LICENSE_LGPL_2.1.txt`, `LICENSE_MPL_1.1.txt`.
- PyPI JSON `license_expression` for 0.13.2 is the identical triple expression.
- Tier: B (reciprocal-weak) **if MPL-1.1 is elected** (ratified election); the GPL/LGPL alternatives would be Tier C. Moot for the shipped image because tld is not shipped.
- Upstream source: https://github.com/barseghyanartur/tld/

## Bundled components

- Pure Python, 28 wheel members. Bundled: the three licence texts plus LICENSE.rst; PSL-derived suffix data (`effective_tld_names.dat.txt`, `effective_tld_names_public_only.dat.txt`); tld's own tests. No bundled C or native libraries.
- The upstream Public Suffix List is MPL-2.0; provenance of the `.dat` files is inferred from filenames, and the data-file header was NOT verified.
- None of this ships in the digisearch image.

## Conditions / obligations

- None today — nothing is shipped, so nothing needs accepting.
- Conditional case only: if web-extract is ever promoted into a published image, the recorded MPL-1.1 election (Tier B, unmodified) applies, with a NOTICE entry carrying exact version 0.13.2 and the upstream source URL. MPL-1.1 is file-level: keep tld's source files unmodified.
- The wheel already contains the MPL-1.1 text, so electing MPL-1.1 avoids the GPL-2.0/LGPL-2.1 alternatives.

## Open items / caveats

- tldextract 5.4.0 (BSD-3-Clause, maintained, uploaded 2026-10-03, requires Python >=3.10) is NOT a clean drop-in: digisearch has zero direct tld call sites, and the actual consumer is courlan, which calls `get_tld(url, as_object=True, fail_silently=True)` and uses `.domain` and `.fld`. tldextract has no `get_tld`, no `as_object`/`fail_silently`, no `.fld`, so replacing it inside courlan would require patching or forking courlan.
- Better upstream path, measured: courlan 1.5.0 (released 2026-11-16) dropped tld entirely — its only runtime requirement is now `urllib3<3,>=2.8.0`. trafilatura 2.2.0 requires `courlan>=1.4.0`, so a future lock refresh to 1.5.0 would remove tld from the chain with no replacement code. Runtime compatibility of 1.5.0 with trafilatura 2.2.0 was NOT tested (release 3 days old).
- Judged, not measured: the tldextract API incompatibility (from API shapes, no runtime test) and the "optional extra" classification rather than §4 build-only.

## What this does not cover

- No lock export/sync and no image build or inspection; verdict is from the Dockerfile text, the contract and the closure export.
- No runtime test of tldextract or courlan 1.5.0.
- Excluded images' real installed closures were not exported; only their install commands were read. Whether an artifact outside this workspace ships tld was not traced.
- The PSL data-file header and licence inside the `.dat` files were not read (provenance inferred).
