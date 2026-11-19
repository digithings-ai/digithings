# pandas 3.0.5 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/pandas/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**ACCEPT Tier A + NOTICE (conditional), recorded as NOT-IN-PUBLISHED-CLOSURE for #149.**

- Tier: **A (permissive)**. No Tier B or C content was found in any shipped artifact.
- Verdict: NOT in the digisearch shipped closure. Classification: optional user-installed extra (digisearch edgar-corpus / lightrag / all) plus excluded consumer (digiquant) plus runner-download only.
- Exclusion is by **extra selection, not environment markers**: every dependency edge on every path to pandas is unconditional. pandas' own only marker is `tzdata` for win32/emscripten, irrelevant on Linux.
- The closure file contains no pandas, and also no datasets, lightrag-hku, statsmodels, yfinance, alpaca-py, nautilus-trader, exchange-calendars or fredapi; numpy and polars ARE in it.
- Eight paths exist in total, and they are the only ones (exhaustive reverse traversal of the lock):
  - Into digisearch, only via non-shipped extras: `[edgar-corpus] → datasets 5.0.1 → pandas`; `[all] → lightrag-hku 1.5.7 → pandas`; `[lightrag] → lightrag-hku → pandas`.
  - Into digiquant (excluded consumer): `[brokers-alpaca] → alpaca-py 0.44.0`; `[prices] → exchange-calendars 4.13.2`; `[dev] → fredapi 0.5.2`; `[all] → nautilus-trader 1.230.0`; `[all] → statsmodels 0.14.6`; `[data] → yfinance 1.5.2`.
- No path via digibase/digibot/digikey/digifetch (the shipped server and web-search extras' workspace deps).
- Code corroboration: zero `import pandas` in digisearch/digibase/digibot/digikey/digifetch. digisearch's shipped dataframe work uses **polars**. pandas imports exist only in digiquant (4 files).
- Runner images download pandas via `uv sync --all-packages --all-extras` — runner-download only, never redistributed.
- No gate action and no NOTICE entry are needed for the shipped image.

## Licence facts

- Inventory: `metadata_kind=prose`, `text=""`, `notice_status=licence-file-present-no-notice`.
- Actual licence, measured from the locked wheel: **BSD-3-Clause** (`License: BSD 3-Clause License` in `pandas-3.0.5.dist-info/METADATA`; BSD-3 text at the head of `dist-info/LICENSE`).
- Locked wheel `pandas-3.0.5-cp312-cp312-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl`, sha256 `d373ce03…914b34`, 10,998,091 bytes, 1672 members — all `pandas/**` plus dist-info, no bundled third-party `.so` or data beyond pandas' own compiled extensions.
- Locked sdist `pandas-3.0.5.tar.gz`, sha256 `dca3734d…d712`. Both hashes match the lock.
- The wheel ships ONE licence file, `pandas-3.0.5.dist-info/LICENSE` (52,127 bytes, 1059 lines): the BSD-3 pandas licence plus a concatenation of the 13 upstream `LICENSES/` files.

## Bundled components

- pandas itself — BSD-3-Clause (whole package).
- Bottleneck — BSD-2 (window aggregations, `_libs/window`); NumPy — BSD-3 (datetime C code); UltraJSON — BSD-3, Electronic Arts (JSON parser, `_libs/json`).
- dateutil — Apache-2.0 OR BSD-3 (datetime parsing); packaging — Apache-2.0 OR BSD-2 (version parsing).
- Haven/readr — MIT (SAS/SPSS/Stata readers); sas7bdat — MIT (SAS reader); klib/khash — MIT (hashtable C code); pyupgrade — MIT (code fragments).
- musl libc — MIT with BSD-2/permissive portions, used for `strptime` in `_libs/tslibs` — MIT, not GPL.
- Python/PSF stack (PSF-2.0, CNRI-Python, CWI, BeOpen, 0BSD doc code) — CPython-derived code, all permissive and explicitly Tier A.
- pyperclip — BSD-3 (clipboard IO).
- All Tier A per POLICY §1, which explicitly lists PSF-2.0 and CNRI-Python as Tier A.

## Conditions / obligations

- None today: pandas is absent from the shipped closure, so the inventory's `licence-file-present-no-notice` does not need resolving now.
- If pandas ever enters a shipped closure (digiquant promoted, or the lightrag extra shipped): accept as Tier A with the combined licence text plus a NOTICE covering BSD-3 pandas and the BSD-2/MIT/Apache-2.0/PSF-2.0 bundled components. The Apache-2.0 components (dateutil, packaging) carry attribution obligations.

## Open items / caveats

- The "bundled GPL texts" premise in the policy row is factually incorrect for 3.0.5. Exhaustive grep of the wheel LICENSE, all 13 upstream licence files and every `.py`/`.pyx`/`.c`/`.h`/`.pxd` in the sdist found 0 files carrying a GPL header or grant and 0 GPL texts shipped.
- The only "GPL" strings are 9 lines inside the PSF licence: the PSF licence's historical table of which old Python releases were GPL-compatible, and CNRI Python-1.6.1 agreement clause 7, a choice-of-law sentence mentioning GPL for hypothetical derivative works. Both are prose inside permissive licences. This is almost certainly what tripped the prose-mode scanner (`metadata_kind=prose, text=""`).
- Hypotheses checked and falsified: musl locality/strptime code is MIT; the optional `performance` accelerators (bottleneck BSD-2, numba BSD-2, numexpr MIT) are not GPL and not bundled — separate optional PyPI packages, and digisearch installs neither pandas nor that extra.
- Recommended: correct the policy row to "Tier A BSD-3 plus permissive bundles; not in shipped closure".
- Judged, not measured: the alternative landscape (no clean pandas drop-in — polars is MIT and already digisearch's core dataframe library but has a different API; modin and dask build on pandas; vaex is effectively unmaintained). Also judged: that the PSF/CNRI prose is what tripped the prose-mode scanner.

## What this does not cover

- No audit of every binary blob inside the compiled `.so` extensions for embedded third-party code beyond the licence declarations (relied on the upstream LICENSES mapping plus header grep).
- modin/dask/vaex licence and maintenance docs were not freshly fetched.
- No lock export/sync and no gate run; relied on the dispatcher closure plus a lock parse.
- Whether a future digisearch extra election (e.g. shipping lightrag) is planned after #149 was not determined — that would change the reachability verdict.
