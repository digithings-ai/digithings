# tqdm 4.70.0 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/tqdm/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**ACCEPT Tier B (unmodified) + NOTICE** — confirms the ratified provisional direction (tqdm: keep if transitive and unmodified; both now verified).

- Tier: B (MPL-2.0 portion, file-level reciprocal) with an embedded Tier A MIT portion. Conservative reading: treat the whole package as Tier B.
- Verdict: SHIPPED in the digisearch published image; `tqdm==4.70.0` appears unmarked in the dispatcher closure.
- Purely transitive: no digisearch workspace package depends on it directly (all tqdm dependency edges in the lock belong to third-party packages).
- Three closure parents, all via unmarked main dependencies:
  - `digisearch[ingestion] → chonkie[semantic] → chonkie 1.7.0 → tqdm`
  - `digisearch[ingestion] → chonkie[semantic] → model2vec 0.9.0 → tqdm`
  - `digisearch[minilm] → tokenizers 0.23.1 → huggingface-hub 1.25.1 → tqdm`
- Image target is Linux x86_64 / CPython 3.12; the wheel is `py3-none-any`, so platform-independent.
- Not build-only: installed and imported at runtime in the published image. Runtime disabling of bars does not remove the package from the closure.

## Licence facts

- Recorded in the inventory: `metadata_kind=expression`, `text="MIT AND MPL-2.0"`, `notice_status=licence-file-present-no-notice`.
- Upstream metadata (PyPI JSON and wheel METADATA, measured): `License: MPL-2.0 AND MIT` — the conjunctive order differs from the inventory but the meaning is identical, not a choice between the two.
- Artifact: `tqdm-4.70.0-py3-none-any.whl`, sha256 `7f585706bfddbdebf89daac705b2dfcc16890130727d3197ca62c732b4310953` — downloaded from the locked URL and verified identical to the pin. Registry source is pypi.org, not a path or git fork.
- Upstream source: https://github.com/tqdm/tqdm (tag `v4.70.0`).
- Licence breakdown, from the upstream LICENCE at that tag (byte-identical to the wheel's `tqdm-4.70.0.dist-info/licenses/LICENCE`): `files: *` is MPL-2.0, 2015-2026 Casper da Costa-Luis, covering ALL files; `tqdm/_tqdm.py` additionally carries MIT portions from 2016 Google Inc. and 2013 Noam Yorav-Raphael.
- The preamble's "default MIT unless otherwise stated" is overridden for every file by the `files: *` MPL exception, so the metadata expression is conjunctive.

## Bundled components

- Wheel member listing: 39 members — only tqdm's own 33 files plus dist-info. No bundled third-party components.
- tqdm's only dependency is `colorama`, marked `sys_platform == 'win32'`, so it is NOT reachable in the Linux image. The PyPI extras (discord/slack/telegram/notebook) are not selected and their dependencies are absent from the closure.

## Conditions / obligations

- Unmodified, measured four ways: registry source is pypi.org; wheel sha256 matches the lock pin; repo-wide grep finds tqdm only in POLICY.md and gate-test fixtures (no product import, vendor copy or patch); wheel contains no third-party components and the Dockerfile has no post-install modification step.
- Consumer subclassing (huggingface-hub subclasses tqdm and calls `set_lock`/`get_lock`) is normal API use, not modification.
- NOTICE entry required (inventory currently says `licence-file-present-no-notice`; no NOTICE file exists in the repo yet). Evidence kind `attribution-license` fits, since the copyright holders come from the shipped licence file.
- Entry content: tqdm 4.70.0, upstream https://github.com/tqdm/tqdm (tag `v4.70.0`), artifact sha256 `7f585706…0953`; MPL-2.0 over all files (© 2015-2026 Casper da Costa-Luis), licence text ships in-wheel; MIT portions (© 2016 Google Inc., © 2013 Noam Yorav-Raphael) with full MIT text in the same shipped file.
- MPL §3 distribution duties are met by shipping the licence plus pointing at the unmodified exact-version upstream source.

## Open items / caveats

- No clean drop-in exists. Candidates considered were `rich.progress` (MIT; rich 15.0.0 is already in the closure), `alive-progress` (MIT), `progressbar2` (BSD-3-Clause) and `enlighten` (MIT); none implements tqdm's API. huggingface-hub 1.25.1 imports `tqdm.auto` and subclasses it, so replacement would require patching three upstream packages.
- Judged, not measured: the precise legal interplay on `tqdm/_tqdm.py` (whether the MIT contributions are alternatives or additional layers atop MPL). The conservative reading is safe under either interpretation — it only adds obligations.
- Not verified: chonkie/model2vec actual tqdm call sites (necessity rests on measured hard dependency edges); an exhaustive survey of every permissive progress-bar library (four main candidates assessed); no container build or runtime import check.

## What this does not cover

- The gate's final NOTICE wiring (entry format and sha-binding) is a later integration step; only the evidence-kind definitions were read.
- No image build or runtime import test was performed; reachability is from the lock, the Dockerfile install path and the closure export.
