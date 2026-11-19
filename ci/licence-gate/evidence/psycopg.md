# psycopg 3.3.4 — licence disposition evidence

Source: Scrubbed summary of the necessity leaf `.agent-tmp/necessity/psycopg/result.md` (digithings#149; leaf run 2026-11-18/19).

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
- Unmodified: installed verbatim from PyPI wheels pinned in the lock; no vendored psycopg source tree and no patch/diff referencing it anywhere in the repo. The digikey URL rewrite is configuration, not modification. Upstream source: https://github.com/psycopg/psycopg

## Bundled components (psycopg-binary 3.3.4, measured)

15 shared libraries in `psycopg_binary.libs/`, all dynamically loaded, unmodified distribution/source builds:

- libpq.so.5.18 — PostgreSQL 18.0, PostgreSQL Licence (permissive).
- libssl.so.3 / libcrypto.so.3 — OpenSSL 3.5.4 (version string measured in libcrypto), Apache-2.0.
- libldap / liblber 2.0.200 — OpenLDAP Public License 2.8 (permissive); exact minor in the wheel unverified (build script pins 2.6.9).
- libsasl2.so.3 — Cyrus SASL 2.1.26, CMU/BSD-style permissive (classified, text not fetched).
- libgssapi_krb5 / libkrb5 / libk5crypto / libkrb5support — MIT krb5 1.15.1, MIT-style.
- libcom_err.so.2.1 — e2fsprogs lib/et 1.42.9, MIT-style (explicitly not LGPL).
- libpcre.so.1 — PCRE 8.32, BSD-3-Clause (classified, text not fetched).
- libselinux.so.1 — 2.5, public domain.
- libkeyutils.so.1 — keyutils-libs 1.5.8, LGPL-2+ (library only; the GPL-2+ utilities are not bundled).
- libcrypt.so.1 — glibc libcrypt, LGPL-2.1-or-later.

Nothing GPL/AGPL/proprietary is bundled. The two LGPL-2+ shared objects are unmodified and satisfy the same Tier B dynamic-link condition; they should be noticed too.

## Conditions / obligations

- LGPL dynamic-import condition met: imported as a Python library; the C speedups and all bundled libs are separate shared objects loaded at runtime, nothing statically linked into our code, so a user can replace the wheel/libs.
- NOTICE required (inventory says `licence-file-present-no-notice` — a gap to close): exact version + upstream URL for psycopg 3.3.4 and psycopg-binary 3.3.4, LGPL-3.0-only.
- NOTICE must also carry bundled libpq (PostgreSQL 18.0) and OpenSSL 3.5.4 (Apache-2.0) — the wheel ships only its own LGPL LICENSE.txt, so the bundled attributions must come from NOTICE (attribution-licence evidence kind). OpenSSL's Apache-2.0 additionally triggers the Tier A notice gate.
- Recommended additional attribution lines: OpenLDAP, Cyrus SASL, krb5, libcom_err, PCRE, plus LGPL-2+ entries (version + source URL) for keyutils-libs 1.5.8 and glibc libcrypt.

## Open items / caveats

- Brief-vs-file count: the brief says 109 pins; the closure file actually holds 107 pin lines / 107 unique names. The psycopg trace agrees with the file; the difference is brief-vs-file, not a trace conflict.
- No clean permissive drop-in exists: asyncpg 0.32.0 (Apache-2.0) is asyncio-only, not DBAPI, so it cannot serve digikey's sync engine; pg8000 1.31.6 (BSD-3-Clause) is sync-only and needs a dialect change plus retest; psycopg2-binary is LGPL, no licence benefit.
- Cyrus SASL and PCRE licences are classified from knowledge, texts not fetched. libcrypt attributed to glibc rather than libxcrypt (GLIBC-only symbols, el7 provenance).
- Paths that do NOT ship in this release: digisearch's `pgvector`/`lightrag`/`all` extras also declare `psycopg[binary]` (not selected); digiquant `dev`/`research` extras (excluded consumer); digigraph `checkpoint-postgres` → langgraph-checkpoint-postgres → psycopg + psycopg-pool (digigraph excluded, neither package in the closure).

## What this does not cover

- No image build or runtime import test: reachability is from lock + Dockerfile + closure, not a built container, and no live Postgres was contacted.
- Only the shipped Linux x86_64 cp312 wheel was inspected; other platform wheels may bundle different libraries.
- Whether a NOTICE file already exists elsewhere in the image build was not inspected.
