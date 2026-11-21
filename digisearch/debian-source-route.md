# Source route — GPL/LGPL Debian source packages in the digisearch base image

Base: `python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b`
(Python 3.12.16-slim-trixie, Debian 13 trixie). develop SHA `35c57abbee9f3a42c2a1c8de1cd3dcd6334bd8b8`.

Every GPL/LGPL-flagged binary package in `debian-packages.tsv` (this directory; columns: binary package, binary version, source package, source version) maps to one of the 54
source packages below. Each URL is the exact `.dsc` for the shipped **source
version**, taken from the version's snapshot.debian.org package page (earliest
`/archive/debian/` snapshot listed). The `.dsc` lists and hashes every orig
tarball and Debian diff needed to reconstruct the source.

Resolution: 54/54 package pages returned a `.dsc` link (0 failures).
snapshot.debian.org answers `.dsc` requests with a 302 to
`/file/<sha1>/<filename>`; following the redirect yields HTTP 200.
Verified samples (HTTP 200, byte sizes): glibc (7576), libxcrypt (1573),
openssl (2710), rust-sequoia-sqv (2704), util-linux (4988), bash (2162),
gcc-14 (47347). The remaining 47 URLs were constructed from resolved package
pages but not individually downloaded.

Notes:
- Epochs (`1:`) appear URL-encoded as `%3A` in the page URL and are dropped from
  the `.dsc` filename (Debian convention), e.g. libxcrypt 1:4.4.38-1 →
  `libxcrypt_4.4.38-1.dsc`; shadow 1:4.17.4-2 → `shadow_4.17.4-2.dsc`.
- `+deb13uN` / `~deb13uN` versions are trixie (security) updates; snapshot
  carries them and the samples above include them.
- `grep` ships as binNMU 3.11-4+b1 on arm64 / 3.11-4 on amd64; both map to
  source grep 3.11-4 (one route).
- To fetch a full source tree: `dget -x <dsc URL>` (devscripts), or download the
  `.dsc` plus the orig/diff files it references from the same snapshot directory.

| Source package | Source version | Exact `.dsc` URL | Verified |
|---|---|---|---|
| acl | 2.3.2-2 | https://snapshot.debian.org/archive/debian/20240503T023658Z/pool/main/a/acl/acl_2.3.2-2.dsc | page resolved |
| adduser | 3.152 | https://snapshot.debian.org/archive/debian/20250506T203822Z/pool/main/a/adduser/adduser_3.152.dsc | page resolved |
| apt | 3.0.4 | https://snapshot.debian.org/archive/debian/20261104T203743Z/pool/main/a/apt/apt_3.0.4.dsc | page resolved |
| attr | 1:2.5.2-3 | https://snapshot.debian.org/archive/debian/20250221T150818Z/pool/main/a/attr/attr_2.5.2-3.dsc | page resolved |
| audit | 1:4.0.2-2+deb13u1 | https://snapshot.debian.org/archive/debian/20260905T205002Z/pool/main/a/audit/audit_4.0.2-2%2Bdeb13u1.dsc | page resolved |
| base-files | 13.8+deb13u7 | https://snapshot.debian.org/archive/debian/20260907T023910Z/pool/main/b/base-files/base-files_13.8%2Bdeb13u7.dsc | page resolved |
| base-passwd | 3.6.7 | https://snapshot.debian.org/archive/debian/20250323T211040Z/pool/main/b/base-passwd/base-passwd_3.6.7.dsc | page resolved |
| bash | 5.2.37-2 | https://snapshot.debian.org/archive/debian/20250409T144737Z/pool/main/b/bash/bash_5.2.37-2.dsc | 200 ✓ |
| bzip2 | 1.0.8-6 | https://snapshot.debian.org/archive/debian/20240819T204354Z/pool/main/b/bzip2/bzip2_1.0.8-6.dsc | page resolved |
| ca-certificates | 20250419+deb13u1 | https://snapshot.debian.org/archive/debian/20261022T203737Z/pool/main/c/ca-certificates/ca-certificates_20250419%2Bdeb13u1.dsc | page resolved |
| cdebconf | 0.280 | https://snapshot.debian.org/archive/debian/20250720T083758Z/pool/main/c/cdebconf/cdebconf_0.280.dsc | page resolved |
| coreutils | 9.7-3 | https://snapshot.debian.org/archive/debian/20250604T202759Z/pool/main/c/coreutils/coreutils_9.7-3.dsc | page resolved |
| dash | 0.5.12-12 | https://snapshot.debian.org/archive/debian/20250204T150030Z/pool/main/d/dash/dash_0.5.12-12.dsc | page resolved |
| db5.3 | 5.3.28+dfsg2-9 | https://snapshot.debian.org/archive/debian/20241015T144446Z/pool/main/d/db5.3/db5.3_5.3.28%2Bdfsg2-9.dsc | page resolved |
| debian-archive-keyring | 2025.1 | https://snapshot.debian.org/archive/debian/20250410T023313Z/pool/main/d/debian-archive-keyring/debian-archive-keyring_2025.1.dsc | page resolved |
| debianutils | 5.23.2 | https://snapshot.debian.org/archive/debian/20250730T204322Z/pool/main/d/debianutils/debianutils_5.23.2.dsc | page resolved |
| diffutils | 1:3.10-4 | https://snapshot.debian.org/archive/debian/20250420T204016Z/pool/main/d/diffutils/diffutils_3.10-4.dsc | page resolved |
| dpkg | 1.22.22 | https://snapshot.debian.org/archive/debian/20260308T024530Z/pool/main/d/dpkg/dpkg_1.22.22.dsc | page resolved |
| findutils | 4.10.0-3 | https://snapshot.debian.org/archive/debian/20240810T143846Z/pool/main/f/findutils/findutils_4.10.0-3.dsc | page resolved |
| gcc-14 | 14.2.0-19 | https://snapshot.debian.org/archive/debian/20250315T094245Z/pool/main/g/gcc-14/gcc-14_14.2.0-19.dsc | 200 ✓ |
| gdbm | 1.24-2 | https://snapshot.debian.org/archive/debian/20240807T204422Z/pool/main/g/gdbm/gdbm_1.24-2.dsc | page resolved |
| glibc | 2.41-12+deb13u4 | https://snapshot.debian.org/archive/debian/20260711T202405Z/pool/main/g/glibc/glibc_2.41-12%2Bdeb13u4.dsc | 200 ✓ |
| gmp | 2:6.3.0+dfsg-3 | https://snapshot.debian.org/archive/debian/20241203T084120Z/pool/main/g/gmp/gmp_6.3.0%2Bdfsg-3.dsc | page resolved |
| grep | 3.11-4 | https://snapshot.debian.org/archive/debian/20240104T205918Z/pool/main/g/grep/grep_3.11-4.dsc | page resolved |
| gzip | 1.13-1+deb13u1 | https://snapshot.debian.org/archive/debian/20260905T205002Z/pool/main/g/gzip/gzip_1.13-1%2Bdeb13u1.dsc | page resolved |
| hostname | 3.25 | https://snapshot.debian.org/archive/debian/20241011T083104Z/pool/main/h/hostname/hostname_3.25.dsc | page resolved |
| init-system-helpers | 1.69~deb13u1 | https://snapshot.debian.org/archive/debian/20250822T205752Z/pool/main/i/init-system-helpers/init-system-helpers_1.69~deb13u1.dsc | page resolved |
| libcap-ng | 0.8.5-4 | https://snapshot.debian.org/archive/debian/20241128T024323Z/pool/main/libc/libcap-ng/libcap-ng_0.8.5-4.dsc | page resolved |
| libcap2 | 1:2.75-10+deb13u1 | https://snapshot.debian.org/archive/debian/20260430T213332Z/pool/main/libc/libcap2/libcap2_2.75-10%2Bdeb13u1.dsc | page resolved |
| libffi | 3.4.8-2 | https://snapshot.debian.org/archive/debian/20250425T084555Z/pool/main/libf/libffi/libffi_3.4.8-2.dsc | page resolved |
| libseccomp | 2.6.0-2 | https://snapshot.debian.org/archive/debian/20250321T024612Z/pool/main/libs/libseccomp/libseccomp_2.6.0-2.dsc | page resolved |
| libselinux | 3.8.1-1 | https://snapshot.debian.org/archive/debian/20250316T145036Z/pool/main/libs/libselinux/libselinux_3.8.1-1.dsc | page resolved |
| libsemanage | 3.8.1-1 | https://snapshot.debian.org/archive/debian/20250316T145036Z/pool/main/libs/libsemanage/libsemanage_3.8.1-1.dsc | page resolved |
| libsepol | 3.8.1-1 | https://snapshot.debian.org/archive/debian/20250316T145036Z/pool/main/libs/libsepol/libsepol_3.8.1-1.dsc | page resolved |
| libxcrypt | 1:4.4.38-1 | https://snapshot.debian.org/archive/debian/20250117T031715Z/pool/main/libx/libxcrypt/libxcrypt_4.4.38-1.dsc | 200 ✓ |
| libzstd | 1.5.7+dfsg-1 | https://snapshot.debian.org/archive/debian/20250314T032421Z/pool/main/libz/libzstd/libzstd_1.5.7%2Bdfsg-1.dsc | page resolved |
| lz4 | 1.10.0-4 | https://snapshot.debian.org/archive/debian/20250307T152105Z/pool/main/l/lz4/lz4_1.10.0-4.dsc | page resolved |
| mawk | 1.3.4.20250131-1 | https://snapshot.debian.org/archive/debian/20250204T211159Z/pool/main/m/mawk/mawk_1.3.4.20250131-1.dsc | page resolved |
| netbase | 6.5 | https://snapshot.debian.org/archive/debian/20250316T025729Z/pool/main/n/netbase/netbase_6.5.dsc | page resolved |
| nettle | 3.10.1-1 | https://snapshot.debian.org/archive/debian/20250216T150356Z/pool/main/n/nettle/nettle_3.10.1-1.dsc | page resolved |
| openssl | 3.5.7-1~deb13u3 | https://snapshot.debian.org/archive/debian/20261002T203108Z/pool/main/o/openssl/openssl_3.5.7-1~deb13u3.dsc | 200 ✓ |
| pam | 1.7.0-5 | https://snapshot.debian.org/archive/debian/20250629T202831Z/pool/main/p/pam/pam_1.7.0-5.dsc | page resolved |
| perl | 5.40.1-6+deb13u1 | https://snapshot.debian.org/archive/debian/20260903T023604Z/pool/main/p/perl/perl_5.40.1-6%2Bdeb13u1.dsc | page resolved |
| readline | 8.2-6 | https://snapshot.debian.org/archive/debian/20241213T144419Z/pool/main/r/readline/readline_8.2-6.dsc | page resolved |
| rust-sequoia-sqv | 1.3.0-3 | https://snapshot.debian.org/archive/debian/20250530T205506Z/pool/main/r/rust-sequoia-sqv/rust-sequoia-sqv_1.3.0-3.dsc | 200 ✓ |
| sed | 4.9-2+deb13u1 | https://snapshot.debian.org/archive/debian/20260430T213332Z/pool/main/s/sed/sed_4.9-2%2Bdeb13u1.dsc | page resolved |
| shadow | 1:4.17.4-2 | https://snapshot.debian.org/archive/debian/20250419T144353Z/pool/main/s/shadow/shadow_4.17.4-2.dsc | page resolved |
| sqlite3 | 3.46.1-7+deb13u2 | https://snapshot.debian.org/archive/debian/20260714T142842Z/pool/main/s/sqlite3/sqlite3_3.46.1-7%2Bdeb13u2.dsc | page resolved |
| systemd | 257.13-1~deb13u1 | https://snapshot.debian.org/archive/debian/20260503T150742Z/pool/main/s/systemd/systemd_257.13-1~deb13u1.dsc | page resolved |
| sysvinit | 3.14-4 | https://snapshot.debian.org/archive/debian/20250312T030934Z/pool/main/s/sysvinit/sysvinit_3.14-4.dsc | page resolved |
| tar | 1.35+dfsg-3.1 | https://snapshot.debian.org/archive/debian/20241219T083401Z/pool/main/t/tar/tar_1.35%2Bdfsg-3.1.dsc | page resolved |
| util-linux | 2.41.5-0+deb13u1 | https://snapshot.debian.org/archive/debian/20260819T030017Z/pool/main/u/util-linux/util-linux_2.41.5-0%2Bdeb13u1.dsc | 200 ✓ |
| xxhash | 0.8.3-2 | https://snapshot.debian.org/archive/debian/20250105T040337Z/pool/main/x/xxhash/xxhash_0.8.3-2.dsc | page resolved |
| xz-utils | 5.8.1-1+deb13u2 | https://snapshot.debian.org/archive/debian/20261011T144745Z/pool/main/x/xz-utils/xz-utils_5.8.1-1%2Bdeb13u2.dsc | page resolved |
