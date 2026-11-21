# pypdfium2 5.12.1 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/pypdfium2/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**REPLACE — swap `pdfplumber → pypdf` in digisearch[ingestion]** (its own small PR with tests, CI and different-family review; ratified direction 2026-11-19).

- Effective tier of the SHIPPED artifact: **A** (all components permissive). The gate records it as "not Tier A" only because the metadata is a non-expression.
- Verdict: SHIPPED-IN-DIGISEARCH — installed, but never imported at runtime.
- Path: `digisearch[ingestion] → pdfplumber 0.11.10 → pypdfium2 5.12.1`. The pdfplumber→pypdfium2 edge has no marker and is a hard `Requires-Dist: pypdfium2>=5.9.0`; the locked manylinux2014_x86_64 wheel matches the Linux x86_64 CPython 3.12 image, so it is installed.
- Runtime reachability: NONE for the shipped use. pdfplumber imports pypdfium2 only in `pdfplumber/display.py`, and display is imported only inside `Page.to_image()`. Repo-wide search for `to_image` in product code: 0 matches. The 7 MB `libpdfium.so` ships on disk but is never loaded.
- Only product call site is `digisearch/src/digisearch/ingestion/parsers/pdf.py` `_extract_pages_pdfplumber` — text extraction only, no rendering or rasterisation.
- Not build-only: it IS installed in the published image, so it must be tiered.

## Licence facts

- Inventory: version 5.12.1, `metadata_kind=non-expression`, `text=""`, `notice_status=licence-file-present-no-notice`.
- Measured wheel METADATA: `License: BSD-3-Clause, Apache-2.0, dependency licenses` — a comma list, hence non-expression.
- The Python bindings are Apache-2.0 OR BSD-3-Clause (sdist `REUSE.toml`, `LICENSES/Apache-2.0.txt`, `LICENSES/BSD-3-Clause.txt`).
- Wheel member count: 69 entries (`pypdfium2/`, `pypdfium2_cfg/`, `pypdfium2_cli/`, `pypdfium2_raw/` with `bindings.py` and `libpdfium.so`, plus dist-info). The existing notices entry records 69 members and a verified digest, sha256 prefix `e10cbf41…`.
- PDFium build measured in `pypdfium2_raw/version.json`: 152.0.7947.0, origin `pdfium-binaries`, flags `[]` — the standard bblanchon/pdfium-binaries prebuilt, no V8/XFA.
- Unmodified by digithings: normal PyPI wheel install; no pypdfium2 or pdfium source, patch, fork or vendoring anywhere in the repo.

## Bundled components (shipped wheel, all permissive)

- PDFium itself — BSD-3-Clause (repo LICENSE also carries Apache-2.0).
- abseil — Apache-2.0; llvm-libc — Apache-2.0 WITH LLVM-exception; pypdfium2 Python bindings — Apache-2.0 OR BSD-3-Clause.
- freetype — FTL (permissive; the GPL dual option is NOT elected, no GPL text in the file; election already recorded).
- icu — Unicode License V3; libpng — PNG Reference Library License v2; zlib — zlib.
- lcms — MIT; fast_float — MIT; simdutf — MIT text shipped (upstream Apache-2.0 OR MIT); pdfium-binaries build scripts — MIT (Benoît Blanchon).
- libjpeg-turbo — IJG plus BSD-style (plus zlib); libopenjpeg — BSD-2-Clause; libtiff — permissive (Leffler/SGI); agg23 — permissive notice-retention licence.
- The CC-BY-4.0 / LGPL-3.0 / MPL-2.0 texts named in the dispatcher note exist only in the sdist and git repo and cover test fixtures and repo data, not shipped code: `LGPL-3.0-or-later` only `tests/resources/images.pdf`, `MPL-2.0` only `tests/resources/toc.pdf`, CC-BY-4.0 only test PDFs, expectation files, req files, autorelease config, PR template, PLATFORMS.csv and docs placeholders. None of these files are in the wheel.

## Conditions / obligations (only if kept)

- Tier A attribution: ship the licence texts plus a NOTICE entry covering PDFium and every component above. The Apache-2.0 components (abseil, llvm-libc, the bindings election) trigger the notice-evidence gate.
- An attribution-license entry already exists, bound to the exact shipped wheel (69 members, digest verified) with the component hash list; its excerpt still reads "Disposition remains replace … missing notice is a release blocker until then".
- The replacement PR must also update gate assertions that currently pin pypdfium2 and the corresponding notices entry.

## Open items / caveats

- Replacement candidate: pypdf 7.1.1, BSD-3-Clause, latest upload 2026-11-18, 131 releases, Production/Stable, requires Python >=3.10, zero runtime dependencies on 3.12. Clean at the USE level, not the API level: digisearch never calls pypdfium2 directly, so the swap is `pdfplumber → pypdf` in the ingestion extra plus a rewrite of the per-page extraction.
- pypdf's extractor differs from pdfminer.six, so output on layout-heavy PDFs will differ and the replacement PR needs a regression pass over the ingestion PDF corpus. AES-encrypted PDFs need `pypdf[crypto]`; cryptography is already in the closure.
- Side benefit: removing pdfplumber also drops pdfminer-six and pillow from the shipped closure (pillow's only other consumer is matplotlib, which is not in the closure).
- pypdfium2 CANNOT be dropped while keeping pdfplumber — it is a hard, unconditional dependency.
- Fallback if extraction quality proves indispensable: accept as Tier A plus full bundled-component NOTICE. The CC-BY/LGPL/MPL concern is sdist test data only.
- Upstream pdfium-binaries applies build/portability patches (win resources, cross-compile, bigendian, clang-22 compat, toolchain), annotated in REUSE.toml; these are upstream build-system patches, not digithings modifications, and not every hunk was read.

## What this does not cover

- No extraction comparison of pypdf against pdfplumber on real PDFs; no corpus or test runs.
- No image build or pull to observe wheel selection at install time (inferred from lock wheel tags plus the closure export; the notices RECORD check independently binds the same manylinux wheel).
- Excluded consumers were not audited. Whether some other package keeps `cryptography` in the closure after pdfminer-six removal was not verified — the replacement PR should re-check.

## Status (2026-11-20)

**REPLACE landed** via digithings#239 (merge `88e045266a`, head `3e172d94`). pypdfium2 is out of the digisearch closure; interim acceptance removed.
