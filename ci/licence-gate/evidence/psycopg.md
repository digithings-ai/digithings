# psycopg 3.3.4 — licence disposition evidence

Source: the necessity review recorded on #149 (leaf run 2026-11-18/19); this file is its scrubbed summary.

One leaf covers two packages: `psycopg` 3.3.4 (pure-Python driver) and `psycopg-binary` 3.3.4 (prebuilt wheels).

## Disposition

**ACCEPT Tier B (unmodified) + NOTICE** — matches the ratified KEEP direction (2026-11-19).

- Tier B (POLICY §1): LGPL-3.0-only, reciprocal-weak, accepted only unmodified.
- Verdict: SHIPPED in the digisearch published image (measured end-to-end).
- Path: `digisearch[server] → digikey (workspace, base dep) → psycopg[binary]>=3.1 → psycopg 3.3.4 + psycopg-binary 3.3.4`, marker `implementation_name != 'pypy'` (TRUE on CPython 3.12).
- `psycopg[binary]` is a **base** dependency of digikey, not an extra, so it is always installed; digikey is installed editable by the image build (`uv pip install --system … -e /app/digikey …`), so psycopg is physically present in the published image.
- Actual use: digikey's SQLAlchemy key/licence store on Postgres — `digikey/src/digikey/db.py` rewrites bare `postgresql://` to `postgresql+psycopg://` and builds a sync engine. Deliberately no psycopg2, no SQLite fallback.
- Not build-only: it executes at runtime in the image. The only psycopg edge inside the closure is psycopg → psycopg-binary (extra `binary`); digikey is the sole ancestor.

## Licence facts

- Recorded in the inventory: both packages `LGPL-3.0-only`, `metadata_kind=expression`, `notice_status=licence-file-present-no-notice`.
- psycopg-binary wheel `LICENSE.txt` carries the full LGPL-3 text; wheel METADATA carries `License-Expression: LGPL-3.0-only` (measured in the downloaded wheel).
- Shipped artifact: cp312 manylinux2014_x86_64 wheel, sha256 `e7510c37550f91a187e3660a8cc50d4b760f8c3b8b2f89ebc5698cd2c7f2c85d` — verified identical to the uv.lock pin.
- Corresponding source (the sdist): `psycopg-3.3.4.tar.gz`, sha256 `e21207764952cff81b6b8bdacad9a3939f2793367fdac2987b3aac36a651b5bc`, also verified against the lock. See "Corresponding source" below — the source set exists, its publication does not yet.
- Unmodified: installed verbatim from PyPI wheels pinned in the lock; no vendored psycopg source tree and no patch/diff referencing it anywhere in the repo. The digikey URL rewrite is configuration, not modification. Upstream source: https://github.com/psycopg/psycopg

## Bundled components (psycopg-binary 3.3.4, measured)

15 shared libraries in `psycopg_binary.libs/`, all dynamically loaded, unmodified distribution/source builds:

- libpq.so.5.18 — PostgreSQL 18.0, PostgreSQL Licence (permissive).
- libssl.so.3 / libcrypto.so.3 — OpenSSL 3.5.4 (version string measured in libcrypto), Apache-2.0.
- libldap / liblber 2.0.200 — OpenLDAP 2.6.9, OpenLDAP Public License 2.8 (permissive). The `2.0.200` suffix is the libtool version (current 2, revision 200, age 0) of the 2.6.9 release, not a separate package version: the build script pins `ldap_version="2.6.9"` and the staged tarball records it.
- libsasl2.so.3 — Cyrus SASL 2.1.26, CMU/BSD-style permissive (classified, text not fetched).
- libgssapi_krb5 / libkrb5 / libk5crypto / libkrb5support — MIT krb5 1.15.1, MIT-style.
- libcom_err.so.2.1 — e2fsprogs lib/et 1.42.9, MIT-style (explicitly not LGPL).
- libpcre.so.1 — PCRE 8.32, BSD-3-Clause (classified, text not fetched).
- libselinux.so.1 — 2.5, public domain.
- libkeyutils.so.1 — keyutils-libs 1.5.8, LGPL-2+ (library only; the GPL-2+ utilities are not bundled).
- libcrypt.so.1 — **libxcrypt**, not glibc's libcrypt: 4.5.2 on the x86_64 wheel (manylinux2014 image pin, built with `--enable-obsolete-api=glibc`) and 4.1.1-6.el8 on the aarch64 wheel (distro package). LGPL-2.1-or-later either way. Identification is measured, not assumed: x86_64 `libcrypt.so.1` exports only the GLIBC_2.2.5 crypt symbols and no XCRYPT symbols, and its `.comment` carries the manylinux image toolchain (devtoolset-10 / clang 21.1.8), which no glibc build would; the aarch64 object does carry XCRYPT_2.0 symbols and its SRPM is `libxcrypt-4.1.1-6.el8`.

Nothing GPL/AGPL/proprietary is bundled. The two LGPL-2+ shared objects are unmodified and satisfy the same Tier B dynamic-link condition; they should be noticed too.

## Corresponding source for the bundled LGPL binaries (#242)

The LGPL components above are conveyed in object code form, so the release owes their
Corresponding Source. The approved route (2026-11-24) is a **durable release asset plus a written
offer carried in NOTICE**; whether an upstream third-party pointer alone would suffice is an open
counsel question (`ci/licence-gate/POLICY.md` §6), so this route deliberately does not rely on one.

The source set, with every artifact bound by sha256:

- `psycopg-3.3.4.tar.gz` — the upstream sdist (`e21207764952cff8…`), covering psycopg and
  psycopg-binary themselves;
- `postgres-REL_18_0.tar.gz` (libpq), `openssl-3.5.4.tar.gz` (libssl/libcrypto),
  `openldap-2.6.9.tgz`, and `libxcrypt-4.5.2.tar.xz` (`71513a31c01a428b…`, the manylinux2014 pin);
- the CentOS 7 SRPMs behind the x86_64 system libraries — krb5 1.15.1-55, cyrus-sasl 2.1.26-24,
  keyutils 1.5.8-3, e2fsprogs 1.42.9-19, libselinux 2.5-15, pcre 8.32-17 — with their distro patches;
- for the aarch64 variant of the wheel: the AlmaLinux 8 equivalents (krb5 1.18.2-32,
  cyrus-sasl 2.1.27-6, keyutils 1.5.10-9, e2fsprogs 1.45.6-7, libselinux 2.9-11,
  libxcrypt 4.1.1-6, openssl 1.1.1k-15, pcre2 10.32-3);
- the build recipes that control compilation — `build_libpq.sh`, `wheel_linux_before_all.sh`, the
  psycopg packaging and libpq cache workflows, and the manylinux image's `install-libxcrypt.sh`,
  `build_utils.sh` and image definition (pypa/manylinux commit `8608ec20`).

**Status: prepared, not published.** No release asset exists and NOTICE carries no written offer
yet, so the source duty is open. It closes when the asset is attached to a release and NOTICE names
that location and repeats the offer. This section records what must be published; it does not claim
that publication has happened.

## Conditions / obligations

- LGPL dynamic-import condition met: imported as a Python library; the C speedups and all bundled libs are separate shared objects loaded at runtime, nothing statically linked into our code, so a user can replace the wheel/libs.
- NOTICE required (inventory says `licence-file-present-no-notice` — a gap to close): exact version + upstream URL for psycopg 3.3.4 and psycopg-binary 3.3.4, LGPL-3.0-only.
- NOTICE must also carry bundled libpq (PostgreSQL 18.0) and OpenSSL 3.5.4 (Apache-2.0) — the wheel ships only its own LGPL LICENSE.txt, so the bundled attributions must come from NOTICE (attribution-licence evidence kind). OpenSSL's Apache-2.0 additionally triggers the Tier A notice gate.
- Recommended additional attribution lines: OpenLDAP, Cyrus SASL, krb5, libcom_err, PCRE, plus LGPL-2+ entries (version + source URL) for keyutils-libs 1.5.8 and libxcrypt.
- The written offer and the durable source location are part of the same NOTICE duty: "version + upstream URL" does not discharge the binary-source obligation on its own (see "Corresponding source" above).

## Open items / caveats

- Brief-vs-file count: the brief says 109 pins; the closure file actually holds 107 pin lines / 107 unique names. The psycopg trace agrees with the file; the difference is brief-vs-file, not a trace conflict.
- No clean permissive drop-in exists: asyncpg 0.32.0 (Apache-2.0) is asyncio-only, not DBAPI, so it cannot serve digikey's sync engine; pg8000 1.31.6 (BSD-3-Clause) is sync-only and needs a dialect change plus retest; psycopg2-binary is LGPL, no licence benefit.
- Cyrus SASL and PCRE licences are classified from knowledge, texts not fetched. The libcrypt attribution is now resolved to libxcrypt (see "Bundled components"); the earlier glibc reading was wrong.
- Paths that do NOT ship in this release: digisearch's `pgvector`/`lightrag`/`all` extras also declare `psycopg[binary]` (not selected); digiquant `dev`/`research` extras (excluded consumer); digigraph `checkpoint-postgres` → langgraph-checkpoint-postgres → psycopg + psycopg-pool (digigraph excluded, neither package in the closure).

## What this does not cover

- No image build or runtime import test: reachability is from lock + Dockerfile + closure, not a built container, and no live Postgres was contacted.
- Only the shipped Linux x86_64 cp312 wheel was licence-inspected for this disposition. The aarch64 manylinux_2_28 variant of the same version was inspected separately for the corresponding-source inventory above; its bundled set differs (libxcrypt 4.1.1, PCRE2, OpenSSL 1.1.1k), and nothing in this disposition depends on that wheel shipping.
- Whether a NOTICE file already exists elsewhere in the image build was not inspected.
