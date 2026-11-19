# pillow 13.0.0 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/pillow/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**ACCEPT Tier A (MIT-CMU + bundled permissive components) with NOTICE and recorded elections — conditional/dormant pending the pdfplumber→pypdf replacement.**

- Verdict today: SHIPPED in digisearch, via `digisearch[ingestion] → pdfplumber 0.11.10 → pillow 13.0.0` (all edges unconditional, no markers). The ingestion extra is selected by the published contract.
- Projection: once pdfplumber is replaced by pypdf (see the pypdfium2 leaf), no package in the closure depends on pillow, so pillow drops out and this NOTICE scope becomes conditional/dormant. Mark the row "ships only while pdfplumber is in ingestion; re-measure after replacement". Do not delete this leaf — it is the evidence for any future re-introduction.
- Only two parents of pillow exist in the whole lock: pdfplumber and matplotlib (matplotlib is an excluded consumer). pdfplumber's only parent is digisearch.
- Not build-only, not optional today. Required only as long as pdfplumber is the ingestion PDF parser.

## Licence facts

- Inventory: `metadata_kind=expression`, `text="MIT-CMU"`, `notice_status="licence-file-present-no-notice"`. Wheel METADATA carries `License-Expression: MIT-CMU` and `License-File: LICENSE`.
- **MIT-CMU is NOT in the policy's `approved` list**, so the gate rejects pillow today as `package-not-accepted`. Tier A by intent, but unencoded — adding MIT-CMU to `approved` is a gate-side action.
- Shipped artifact: `pillow-13.0.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl`, sha256 `42d63be3af4f9b951b199b0a9d23365d37ab14687e6d77b74940432c8515c4ca`, size 7,144,542 — both verified against the lock. This is the Linux x86_64 CPython 3.12 wheel the image installs; it was unpacked and inspected directly.
- The wheel already ships all third-party licence texts: `pillow-13.0.0.dist-info/licenses/LICENSE` is 1,574 lines — Pillow MIT-CMU plus 22 appended dependency sections (AOM, BROTLI, BZIP2, DAV1D, FREETYPE2, HARFBUZZ, LCMS2, LIBAVIF, LIBJPEG, LIBLZMA, LIBPNG, LIBTIFF, LIBWEBP, LIBYUV, OPENJPEG, RAQM, TCL_TK, XAU, XCB, XDMCP, ZLIB, ZSTD). The licence copy is therefore satisfied inside the artifact.

## Bundled components (measured from the shipped wheel)

`pillow.libs/` holds 18 shared objects covering 14 upstream projects, plus 2 components statically linked into C extensions and 3 more static inside libavif.

- libjpeg-turbo 3.2.0 — IJG AND BSD-3-Clause (dual-cover, not OR). Requires the documentation acknowledgement: "This software is based in part on the work of the Independent JPEG Group."
- libpng 1.6.58 — libpng-2.0; libtiff 4.7.2 — libtiff (HPND-style permissive); libwebp 1.6.0 (demux/mux/sharpyuv) — BSD-3-Clause.
- FreeType 2.14.3 — FTL OR GPL-2.0-or-later, **FTL ELECTED**; required credit clause applies (year 2026 = release year of 2.14.3).
- HarfBuzz 14.5.0 — Old MIT; Little CMS 2.19.1 — MIT; OpenJPEG 2.5.4 — BSD-2-Clause; libavif 1.4.2 — BSD-2-Clause.
- XZ Utils liblzma 5.8.4 — 0BSD / public domain (the GPL/LGPL parts of XZ Utils are CLI tools and build files, not the library).
- Brotli 1.2.0 (common/dec) — MIT; libxcb 1.17.0 and libXau 1.0.9 — X11 (MIT-style); zstd 1.5.7 — BSD-3-Clause OR GPL-2.0-only, **BSD-3-Clause ELECTED**.
- Static inside libavif: dav1d (BSD-2-Clause), libaom 3.14.1 (BSD-2-Clause), libyuv (BSD-3-Clause). Static in `PIL/_imagingft.so`: raqm 0.11.0 (MIT) and a fribidi-shim (MIT-CMU) that only dlopens a system libfribidi if present.
- zlib is NOT bundled: `libz.so.1` is a manylinux-whitelisted system library and resolves to the base image's zlib (OS layer, Zlib licence).

## Measured absences (SBOM and LICENSE over-list)

- **libimagequant 4.4.1 — GPL-3.0-or-later — NOT SHIPPED**: zero `liq_*` symbols in any wheel binary, no libimagequant `.so`, only feature-flag strings. No GPL-3 code ships.
- **FriBiDi 1.0.17 — LGPL-2.1-or-later — NOT SHIPPED** (the MIT-CMU shim is used instead). No LGPL code ships.
- bzip2, Tcl/Tk, XDMCP and giflib are likewise absent. Verdict: no GPL/LGPL/AGPL code and no field-of-use restriction ships; residual obligations are attribution-only.

## Conditions / obligations

- Record the elections as data, per version (re-check on any pillow bump): `pillow@13.0.0 (FreeType 2.14.3): FTL` over GPL-2.0-or-later; `pillow@13.0.0 (zstd 1.5.7): BSD-3-Clause` over GPL-2.0-only.
- NOTICE must carry, beyond MIT-CMU: the FreeType credit line, the IJG acknowledgement, and copyright reproductions for libjpeg-turbo, libpng, libtiff, libwebp, HarfBuzz, Little CMS, OpenJPEG, libavif with dav1d/libaom/libyuv, liblzma, Brotli, libxcb, libXau, zstd and raqm. These are documentation obligations and are not satisfied by merely shipping the texts.
- The third-party names are required verbatim in the NOTICE; a "names no vendor" embargo on our prose does not apply to it.
- Gate-side actions (owned by the policy change, not this leaf): add MIT-CMU to `approved`, add the NOTICE entry, record the elections, add a "wheel with `*.libs/` implies a leaf" trigger, and split the matplotlib row to NOT SHIPPED.

## Open items / caveats

- Must re-measure after the replacement PR lands (new lock blob plus new closure export): confirm pillow is absent; if any future extra or image re-adds pdfplumber or matplotlib, pillow returns and the NOTICE plus elections become live again. CI runner-download contracts still install pillow — not distribution, no action.
- pdfminer-six also drops with pdfplumber (its only parent).
- Judged or inferred: several versions come from the wheel's own SBOM where no version string was found in the binary (FreeType 2.14.3, HarfBuzz 14.5.0, libtiff 4.7.2, lcms2 2.19.1, libavif 1.4.2, libxcb 1.17.0, zlib-ng 2.3.3). dav1d and libyuv presence is inferred from symbols and error strings; their versions are not extractable. Runtime zlib is inferred to be the Debian package.

## What this does not cover

- No image build or pull, and no lock export/sync; the post-replacement closure is a projection, because the replacement has not landed.
- The exact dav1d/libyuv versions and whether pybind11 or pythoncapi_compat are present in the binaries were not confirmed.
- Upstream licence texts were not fetched individually (relied on the wheel's appended sections plus five fetched texts); pdfplumber's runtime PIL usage was not checked (irrelevant — the hard dependency ships regardless).
