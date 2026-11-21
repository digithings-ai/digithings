# base-image (python:3.12-slim / Debian 13 trixie, CPython 3.12.16) — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/base-image/result.md` (digithings#149; leaf run 2026-11-18/19).

## Disposition

**Aggregate OS layer, tracked by image SBOM rather than the Python gate — aggregation position pending counsel.**

- The published digisearch image is a **single-stage build**: everything installed stays in the published image. It is `FROM python:3.12-slim` plus `apt-get install curl`, pip and uv, so these components are redistributed when the image is pushed.
- Proposed position: they are separate programs aggregated with our code on the image filesystem, not linked into or combined with it. Under GPLv2 §2 (last paragraph) and GPLv3 §5, mere aggregation does not bring other works under the GPL. **This is untested for container images specifically and is pending counsel confirmation before RC1.**
- The Python gate covers the uv-export closure. The OS layer must be inventoried by an image SBOM (syft or trivy) generated from the **built image, keyed by image digest**, with the release record binding base-image digest + SBOM digest + Python closure. That also makes non-extra installs visible as SBOM-vs-inventory findings.
- Base pin (digithings#249): `FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b` (Python 3.12.16-slim-trixie index digest; amd64 `05a994d2…`, arm64 `c61cffc3…`). Recorded in `digisearch/Dockerfile`, `digisearch/NOTICE`, and `digisearch/debian-source-route.md`. Re-pin only as a deliberate, SBOM-diffed change. The Dockerfile still installs curl, ca-certificates, netbase and tzdata on top of that base.

## Licence facts (verified against Debian trixie copyright files)

- **12 GPL packages**: bash 5.2.37-2, coreutils 9.7-3, dpkg 1.22.22, apt 3.0.4, tar 1.35+dfsg-3.1, sed 4.9-2+deb13u1, grep 3.11-4, gzip 1.13-1+deb13u1, findutils 4.10.0-3, diffutils 1:3.10-4, debianutils 5.23.2, readline 8.2-6 (GPL-3+ except dpkg/apt/debianutils at GPL-2+).
- **1 LGPL**: glibc 2.41-12+deb13u4, LGPL-2.1+ with GPL-2+ utilities and link exceptions.
- ca-certificates — MPL-2.0 (mozilla certdata.txt) plus GPL-2+ debian scripts; xz-utils/liblzma 5.8.1 — liblzma 0BSD, tools GPL-2+.
- Permissive: dash 0.5.12-12 (BSD-3-Clause), ncurses (MIT/X11), openssl 3.5.7 (Apache-2.0), pcre2 (BSD-3-Clause), zlib, sqlite3 (public domain), tzdata (public domain).
- libffi 3.4.8 — Expat, with some files tri-licensed MPL-1.1 OR GPL-2+ OR LGPL-2.1+ (an election is available). netbase licence not fetched (commonly GPL-2+), UNVERIFIED.
- curl (apt install, **unpinned**) — the `curl` licence (MIT/X-derived, notice verified upstream); the Debian copyright also lists OLDAP-2.8/ISC and GPL-2+/3+ with Autoconf/Libtool exceptions for build scripts only.
- CPython 3.12.16 — PSF-2.0. uv **0.12.24 is pinned** (MIT OR Apache-2.0, wheel carries LICENSE-APACHE and LICENSE-MIT). pip upgrade is **unpinned** (resolves to 26.3 today, MIT).
- The review named 5 GPL plus 1 LGPL; the verified set is larger (12 plus 1). The authoritative full count requires an SBOM of the built image.

## Bundled components — pip's vendored bundle

`pip install --upgrade pip` is unpinned, so 18 vendored packages ship inside pip in the image, a distribution the Python inventory does not cover: certifi 2026.10.23 (**MPL-2.0** — a second, separate copy of the same version as the closure's certifi), CacheControl 0.14.4 (Apache-2.0), distlib 0.4.4 (PSF-2.0), distro 1.9.0 (Apache-2.0), msgpack 1.2.4 (Apache-2.0), packaging 26.3 (Apache-2.0 OR BSD-2-Clause), platformdirs 4.12.4 (MIT), pyproject-hooks 1.3.3 (MIT), requests 2.34.2 (Apache-2.0), idna 3.20 (BSD-3-Clause), urllib3 2.8.0 (MIT), rich 15.0.0 (MIT), pygments 2.21.0 (BSD-2-Clause), resolvelib 1.2.1 (ISC), setuptools 70.3.0 (MIT), tomli 2.3.2 (MIT), tomli-w 1.2.0 (MIT), truststore 0.10.5 (MIT).

Apache-2.0 vendored components carry NOTICE obligations and the vendored certifi carries Tier B (MPL) obligations; neither is recorded anywhere today.

## Conditions / obligations

- NOTICE needs a base-image section: base digest, Debian release, the GPL/LGPL component list with versions and the corresponding-source route, the curl licence text, pip and uv licences, and the ca-certificates MPL-2.0 attribution.
- Aggregation does not remove obligations for the GPL/LGPL programs we redistribute: for each, publish a corresponding-source route (Debian `deb-src` pointers with snapshot.debian.org timestamp pins for the exact shipped versions, or a mirrored source bundle we host).
- Recommend: drop the unpinned `pip install --upgrade pip` (uv does the real install) or pin it; record the exact curl version from the per-build SBOM, optionally pinning against a snapshot; add pip and uv inventory rows including the vendored-bundle note; keep `uv==0.12.24`.

## Open items / caveats

- **Counsel question, recorded but not decided:** for a publicly distributed image aggregating GPL/LGPL Debian binaries, is a third-party corresponding-source pointer sufficient, or must we mirror the source? Sub-questions: whether a container image qualifies as mere aggregation given a shared filesystem and runtime interaction; what GPLv3 §6(d) requires operationally for snapshot.debian.org, which can drop timestamps; GPLv2 §3, which is stricter (accompanying source or a 3-year written offer, and §3(c) is non-commercial only); and whether electing GPL-3+ under the "or later" clause to unify everything under GPLv3 §6 is sound.
- The Tier C wording should be reworded: "Never in the shipped closure" reads literally as forbidding the base image itself. Replace with "never linked into or combined with our code", plus an explicit carve-out that mere aggregation is not combination — pending counsel, and not extending to AGPL or proprietary code.
- **GPU-chain inventory gap**: only 5 GPU-related rows exist (cuda-bindings, cuda-pathfinder, nvidia-nvtx, torch, triton). 15 rows are missing — the 5 torch direct dependencies (cuda-toolkit 13.0.3.0, nvidia-cudnn-cu13, nvidia-cusparselt-cu13, nvidia-nccl-cu13, nvidia-nvshmem-cu13) plus 10 cuda-toolkit extras transitives (cublas, cuda-cupti, cuda-nvrtc, cuda-runtime, cufft, cufile, curand, cusolver, cusparse, nvjitlink), all LicenseRef-NVIDIA-Proprietary and all NOT SHIPPED. cuda-toolkit itself declares no licence at all — a 2.5 KB metapackage wheel with only METADATA/WHEEL/RECORD and zero licence fields.
- Stale lock URL: the nvidia-nvshmem-cu13 x86_64 wheel URL in the lock now 404s on PyPI because the file was republished under an aliased manylinux filename. The sha256 is identical, so the bytes are unchanged. A `uv sync --extra rerank` from this lock would fail at download; a lock refresh fixes it. Affects only the forbidden extra.
- NCCL discrepancy, recorded not resolved: the wheel declares NVIDIA proprietary, while upstream's LICENSE.txt says most of it is Apache-2 with BSD parts.

## What this does not cover

- The base-image digest is recorded (`python:3.12-slim@sha256:5e2bdb1b…`, digithings#249). OS package versions in this note and in `digisearch/debian-packages.tsv` come from `dpkg-query` inside that digest (syft/trivy were not available); a CycloneDX SBOM of the full digisearch *build* is still not attached here.
- The NVIDIA EULA text was read only through the preface; its full terms were not analysed. uv's statically linked Rust crate tree was not audited.
- The Python closure was not re-derived and the gate was not run for this leaf; cuda-runtime's lock URL was not probed for the same alias 404.
- All legal positions are proposals for counsel, not advice.
