# cuda-bindings — licence disposition evidence

## Update 2026-11-24 (#62): cuda-bindings restricted to Linux; inventory re-bound

- `digisearch[rerank]` and `digisearch[all]` now declare
  `cuda-bindings>=13.4.1; sys_platform == 'linux'`, so neither extra pulls
  cuda-bindings on Windows or macOS. The 12 `win_amd64`/`win_arm64` wheels
  were pruned from uv.lock; the manylinux wheels and the Linux resolution
  are unchanged.
- cuda-bindings 13.5.0's cuda-pathfinder dependency (>=1.4.2, lock keeps
  1.8.1, Apache-2.0) carries uv's fork marker
  `sys_platform != 'emscripten' and sys_platform != 'win32'` (uv.lock:1002),
  true on Linux, so pathfinder is still installed there.
- `ci/licence-gate/inventory.json` is re-bound to the new uv.lock blob and
  sha256; no licence row, count or disposition changed.

## Update 2026-11-20 (#245): floor raised to >=13.4.1, lock resolves 13.5.0 (Apache-2.0)

- `digisearch[rerank]` now declares `cuda-bindings>=13.4.1` alongside
  `sentence-transformers>=3.0`; `uv lock` (no `--upgrade`) resolved
  cuda-bindings 13.3.1 -> 13.5.0. No other lock package changed version.
- PyPI metadata for 13.5.0 (`https://pypi.org/pypi/cuda-bindings/13.5.0/json`,
  fetched 2026-11-20): `license_expression = "Apache-2.0"` (legacy `license`
  field empty). 13.4.1 carries the same expression; 13.4.0 does not exist on
  PyPI. The 13.3.1 disposition below recorded the proprietary
  LicenseRef-NVIDIA-SOFTWARE-LICENSE.
- Artifact check: the cp312 manylinux x86_64 wheel
  (`cuda_bindings-13.5.0-cp312-cp312-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl`,
  sha256 `a46a8cc84112d769d0f57bf3ae3fedc115cf09348f14da85a1a8200968b6f262`,
  matches the lock pin) bundles `cuda_bindings-13.5.0.dist-info/licenses/LICENSE`:
  the full Apache License 2.0 text, "Copyright (c) 2024-2026 NVIDIA CORPORATION
  & AFFILIATES". No NOTICE file: notice_status stays
  `licence-file-present-no-notice`, and the Apache row is evidenced by a
  sha-bound `attribution-license` entry in notices.json (same treatment as
  cuda-pathfinder; the wheel was downloaded and its digest verified against
  the lock pin before the entry was written).
- Disposition unchanged in structure: still optional-extra-only, still never
  shipped. rerank/all remain forbidden published extras; the not-shipped
  record is re-bound to cuda-bindings@13.5.0 + the wheel sha above
  (tier_if_shipped now A, was C). The CPU default closure is untouched
  (measured: identical digisearch published export before/after, 100 pins).
- 13.5.0's cuda-pathfinder dependency (>=1.4.2, lock keeps 1.8.1, Apache-2.0)
  was unconditional as recorded here — the 13.3.1 platform marker on that
  edge was gone. #62 above restored uv's fork marker
  `sys_platform != 'emscripten' and sys_platform != 'win32'`.
  The torch->cuda-bindings edge keeps its
  `python_full_version < '3.15' and sys_platform == 'linux'` marker.

## Historical leaf record (13.3.1, digithings#149, leaf run 2026-11-18/19)

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/cuda-bindings/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**Optional user-installed extra — keep Tier C Restricted; keep rerank/all forbidden as published extras; never ship in any default image or install.**

- Tier C Restricted (proprietary, POLICY §1). Never shipped.
- Verdict: NOT in the digisearch shipped closure — optional-extra-only. Not in any other shipped release artifact and not in a default install.
- Exact path (the only one): `digisearch[rerank]` (or `digisearch[all]`, which folds in rerank) → sentence-transformers 6.0.1 → torch 2.14.0 → cuda-bindings 13.3.1.
- Marker on the torch→cuda-bindings edge: `python_full_version < '3.15' and sys_platform == 'linux'` — TRUE on the Linux x86_64 CPython 3.12 image. The gate is the EXTRA, not the platform marker: if rerank or all were selected, cuda-bindings WOULD be reachable in the image.
- Reverse-edge scan of all 298 lock packages: torch has exactly one dependent (sentence-transformers, no marker); sentence-transformers has exactly two dependents (the digisearch extras rerank and all). No other workspace package depends on either.
- Leak check: `chonkie[semantic]`, shipped via ingestion, resolves to model2vec plus tokenizers — NOT sentence-transformers.
- Contract: digisearch published extras are server/ingestion/azure/minilm/web-search, with `selects_rerank=false`, `selects_all=false`; the Dockerfile exports exactly those five. rerank and all are the forbidden published extras. A default no-extra install also excludes it (base deps are digibase, httpx, polars, pydantic, pyyaml).
- cuda-bindings IS downloaded by CI runners (`uv sync --all-packages --all-extras`; the no_chroma runner drops `all` but NOT `rerank`) — runner-download only, never redistributed.
- The shipped CPU embedding path needs no NVIDIA code: onnxruntime 1.28.0 (MIT), model2vec 0.9.0 (MIT), tokenizers 0.23.1 and numpy 2.5.1 are the closure pins. So the CPU-only default already holds by construction, with zero code change.

## Licence facts

- Inventory row: `text = LicenseRef-NVIDIA-SOFTWARE-LICENSE`, `metadata_kind = custom`, `notice_status = licence-file-present-no-notice`.
- The licence is recorded from the inventory; NVIDIA's upstream licence text was not fetched by this leaf.

## Bundled components

- None assessed for this package: it never ships, so no bundled-component review was performed.
- The optional GPU chain is the ENTIRE NVIDIA CUDA stack, not just cuda-bindings. torch 2.14.0 in this lock is the PyPI CUDA build (`torch-2.14.0-cp312-cp312-manylinux_2_28_x86_64.whl`, 554 MB); no CPU-only torch variant exists in the lock. Its other Linux-gated dependencies are `cuda-toolkit[cublas,cudart,cufft,cufile,cupti,curand,cusolver,cusparse,nvjitlink,nvrtc,nvtx]`, nvidia-cudnn-cu13, nvidia-cusparselt-cu13, nvidia-nccl-cu13, nvidia-nvshmem-cu13 and triton, all `sys_platform == 'linux'`.
- cuda-bindings' own dependency is cuda-pathfinder 1.8.1 (Apache-2.0 per the inventory), marker `python_full_version < '3.15' and sys_platform != 'emscripten' and sys_platform != 'win32'` — also Linux-reachable if the extra is selected.

## Conditions / obligations

- None while unshipped. The prohibition is structural: rerank and all must stay forbidden as published extras so no default image or install can pull NVIDIA proprietary code.
- No maintained permissive drop-in exists for CUDA Python bindings (proprietary; judged from domain knowledge, no exhaustive web survey). None is needed: CPU embeddings already run on onnxruntime via minilm, and chonkie[semantic] uses model2vec. sentence-transformers itself is Apache-2.0; only its torch dependency drags in NVIDIA code.

## Open items / caveats

- Brief-vs-file count: the brief says 109 pins; the closure file is 109 lines made of 103 version pins, 4 editable workspace packages and 2 comment lines. No reachability disagreement.
- Inventory scoping oddity, flagged but not investigated: cuda-toolkit and most `nvidia-*` packages have NO inventory rows (only nvidia-nvtx does), while torch and sentence-transformers do. If rerank is ever elected, inventory coverage of the full GPU chain should be checked.
- If CPU-only reranking is ever wanted, the current lock offers no CPU torch — that would need a separate resolution (e.g. a PyTorch CPU index). Flagged as follow-up, out of leaf scope.
- Judged: "no permissive drop-in for CUDA bindings". Not sure of: whether a CPU-torch variant for rerank is planned or feasible (none in the lock).

## What this does not cover

- No lock export/sync and no image build; reachability is from the dispatcher closure plus a parsed lock.
- NVIDIA's upstream licence text was not fetched; the recorded licence is taken from the inventory.
- Excluded images' actual installs were not audited beyond their exclusion records, and the gate's forbidden-extra enforcement code was not verified.
