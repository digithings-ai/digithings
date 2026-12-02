"""Reusable licence policy gate. Portable core; no absolute paths.

Recorded policy (Chris, approved cards A, 2026-11-15):

- Allowed: a valid SPDX expression whose every required id is in APPROVED.
  ``AND``/``OR`` only when every side is allowed. Real parse, not substring.
- Allowed aliases, whole string only, case included: ``Apache 2.0`` and
  ``Apache License 2.0``. No other phrase is an alias.
- Allowed exception: a listed SPDX exception on a permissive id.
- Review-required and not accepted: classifier, prose, custom (LicenseRef),
  invalid, missing, non-expression, ambiguous-classifier.
- Published images exclude extras ``rerank`` and ``all``. Public CI
  ``--all-extras`` is a runner download, not the release image.
- Notice evidence is a separate gate: an allowed expression with unknown or
  missing NOTICE evidence does not pass. NOTICE_REQUIRED names the ids.

Tier encoding (digithings#149, critical review 2026-11-19, B1/H2/M5/L3/L2):

- B1: the tiers are data-bound records, not licence-id loopholes. A Tier B
  acceptance (TIER_B_ACCEPTANCES) binds package name@version + artifact
  sha256 + necessity-record path + attested conditions (unmodified,
  dynamic-link, NOTICE entry id). It is a per-row record by design; adding
  MPL/LGPL to APPROVED would admit any future package and is forbidden.
  OR-elections are data (ELECTIONS) applied by the parser; the default
  stays "every side of an AND/OR must be allowed". The live gate READS these
  tables from the committed ``licence-policy.json`` (``set_tier_policy``); the
  module literals are the portable core's defaults, so a policy edit is applied
  by the gate and a malformed record is exit 2, never a silent edit.
  Tier A (APPROVED) is a CLOSED allowlist (L3): exactly the ids listed, now
  including MIT-CMU and HPND for pillow. TIER_C_RESTRICTED names the
  never-ship ids; NOT_SHIPPED records the measured-absent/build-only
  dispositions (tld, pandas, caniuse-lite, cuda-bindings, matplotlib) and
  fails closed if such a row ever appears in a published closure.
  INTERIM_ACCEPTANCES holds the ratified pypdfium2 fallback (Tier A modulo
  the disclosed icu.txt caveat; REPLACE pending).
- M5/L3: every disposition is bound to name@version + sha256. A version
  bump drops the record (the row reverts to its expression decision); a
  sha256 that is not among the lock's artifact hashes for that name@version
  is ``tier-binding-stale``. The runner injects ``lock_artifacts`` from
  uv.lock and attaches ``artifact_sha256s`` to each published closure row.
- H2: NOTICE enforcement extends beyond Apache-2.0 to every licence that
  requires reproduction (CLOSURE_NOTICE_REQUIRED), scoped to the SHIPPED
  CLOSURE only (image_gate), not the whole inventory. Evidence is a shipped
  licence file OR a NOTICE entry carrying verbatim text;
  ``artifact-opened-no-licence-file`` blocks unless NOTICE supplies the
  text (a verified-absence entry proves absence, it does not supply text).
  Apache-2.0 keeps the stricter 2026-11-18 evidence ruling.
- L2: the pypdfium2 NOTICE entry's icu.txt characterization is corrected in
  notices.json (GPL-2+/3+ Autoconf-exception build-script boilerplate).

Findings fixed 2026-11-15 against the independent review
(the independent policy review of 2026-11-15): H1 coverage is proven not assumed,
H2 image notices are evaluated on the image's own closure rows and the
caller-supplied notice is refused on the image path, H3 closure comes from a
real resolution (parse_uv_export for the integration job; contracts carry
``expected_package_count`` from that resolution), H4 the gate is the only CI
entrypoint with the 0/1/2 exit contract, H5/M3+L6 data is injected and every
invalid input is a structured error, M1 the inventory is bound to the
candidate SHA and the lock blob, M2 one source of truth for selected extras,
M5 unmodelled images are findings, L1 exact alias matching, L2 explicit
NOTICE_REQUIRED data, L4 the offending part's reason is carried, L5 the two
SPDX list versions are asserted equal at load.

Role ``excluded`` is the product seam for a discovered image that is not this
release closure. It requires a non-empty ``exclusion`` rationale, it is not a
pass (``release_gate`` returns accepted false), and it does not satisfy a
published-image closure. Omitting the rationale is ``exclusion-rationale-missing``.

Nothing here installs or executes a dependency. SPDX licence and exception
lists are injected as dicts (or paths) and pinned to one
``licenseListVersion``. The CLI exit contract is 0 clean, 1 findings,
2 cannot evaluate.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

APPROVED = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "ISC",
        "BSD-3-Clause",
        "BSD-2-Clause",
        "CC0-1.0",
        "0BSD",
        "BlueOak-1.0.0",
        "MIT-0",
        "PSF-2.0",
        "Python-2.0",
        "Unlicense",
        "AFL-2.1",
        "BSL-1.0",
        "CNRI-Python",
        "Zlib",
        # L3/B1: Tier A is a CLOSED allowlist. MIT-CMU + HPND-class added
        # explicitly for pillow (ratified §5); no other id drifts in.
        "MIT-CMU",
        "HPND",
    }
)
EXACT_ALIASES = {
    "Apache 2.0": "Apache-2.0",
    "Apache License 2.0": "Apache-2.0",
}
NOTICE_REQUIRED = frozenset({"Apache-2.0"})
# Notice evidence kinds (Chris 2026-11-18 ruling): the image notices file
# carries, per package, either the shipped NOTICE text ("notice-file"), the
# package's real copyright-holder attribution pulled from its shipped licence
# file ("attribution-license"), or a verified absence recorded against the
# exact lock-bound artifact with the complete member listing
# ("verified-absence"). Every entry is sha-bound; a verified digest is
# mandatory for all three.
NOTICE_EVIDENCE_KINDS = frozenset(
    {"notice-file", "attribution-license", "verified-absence"}
)
FORBIDDEN_PUBLISHED_EXTRAS = frozenset({"rerank", "all"})
# H4: reasons an image is deliberately not accepted without being a
# published-image failure. They stay unaccepted and never add findings.
NON_FAILURE_IMAGE_REASONS = frozenset({"excluded", "runner-download-not-release"})

# H2: every licence that requires reproduction of its text. Enforced on the
# SHIPPED CLOSURE only (image_gate / aggregate_image_notice), never on the
# whole inventory. Apache-2.0 keeps the stricter 2026-11-18 evidence ruling
# (NOTICE_REQUIRED below); the other ids are evidenced by a shipped licence
# file OR a NOTICE entry carrying verbatim text. 0BSD / CC0-1.0 / Unlicense /
# MIT-0 impose no reproduction and are deliberately absent.
CLOSURE_NOTICE_REQUIRED = frozenset(
    {
        "Apache-2.0",
        "MIT",
        "MIT-CMU",
        "HPND",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "Zlib",
        "BSL-1.0",
        "PSF-2.0",
        "Python-2.0",
        "CNRI-Python",
        "BlueOak-1.0.0",
        "AFL-2.1",
        "MPL-2.0",
        "MPL-1.1",
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "CC-BY-4.0",
    }
)
# §1 Tier C: never linked into or combined with our code in the shipped
# closure. The gate already fails closed on every non-approved id; this list
# names the restricted ids explicitly so the reason is sharp, not generic.
TIER_C_RESTRICTED = frozenset(
    {
        "GPL-2.0-only",
        "GPL-2.0-or-later",
        "GPL-3.0-only",
        "GPL-3.0-or-later",
        "AGPL-3.0-only",
        "AGPL-3.0-or-later",
    }
)
# N1: the reciprocal-weak ids a Tier B record may bind. A Tier B record must
# name at least one of these, may AND only APPROVED or these ids, and never a
# Tier C id, a LicenseRef or free text. Versioned in licence-policy.json.
# No EPL id is encoded: POLICY §1 names the EPL family without an id.
TIER_B_IDS = frozenset(
    {
        "LGPL-2.1-or-later",
        "LGPL-3.0-only",
        "LGPL-3.0-or-later",
        "MPL-1.1",
        "MPL-2.0",
    }
)
# B1: OR-elections as data, keyed name@version, applied by the parser. The
# elected id must be a side of the OR and must itself be allowed. Without an
# election every side of an AND/OR must be allowed (the default, unchanged).
# tld's MPL-1.1 election is dormant: tld is NOT_SHIPPED and a promotion to a
# published image requires a fresh disposition (§5, M2).
ELECTIONS = {
    "dompurify@3.4.17": "Apache-2.0",
    "tld@0.13.2": "MPL-1.1",
}
# B1/M5/L3: Tier B acceptances. Each record binds name@version + artifact
# sha256 + necessity-record path + attested conditions. This IS a per-row
# record (§3 requires a per-package necessity answer); it is not a licence-id
# allowance. A version bump drops the record; a sha256 outside the lock's
# artifacts for that name@version is tier-binding-stale; the bound NOTICE
# entry must exist, be valid and carry the same artifact sha256.
TIER_B_ACCEPTANCES = {
    "certifi@2026.10.23": {
        "ecosystem": "pypi",
        "licence": "MPL-2.0",
        "artifact_sha256": "e9b54de76e530bb6cf0ccd036787103acb58fd42ba930ea8bf948ddbaa2f61d1",
        "necessity_record": "ci/licence-gate/evidence/certifi.md",
        "conditions": {
            "unmodified": True,
            "dynamic_link": True,
            "notice_id": "certifi@2026.10.23",
        },
    },
    "psycopg@3.3.4": {
        "ecosystem": "pypi",
        "licence": "LGPL-3.0-only",
        "artifact_sha256": "b6bbc25ccf05c8fad3b061d9db2ef0909a555171b84b07f29458a447253d679a",
        "necessity_record": "ci/licence-gate/evidence/psycopg.md",
        "conditions": {
            "unmodified": True,
            "dynamic_link": True,
            "notice_id": "psycopg@3.3.4",
        },
    },
    "psycopg-binary@3.3.4": {
        "ecosystem": "pypi",
        "licence": "LGPL-3.0-only",
        "artifact_sha256": "e7510c37550f91a187e3660a8cc50d4b760f8c3b8b2f89ebc5698cd2c7f2c85d",
        "necessity_record": "ci/licence-gate/evidence/psycopg.md",
        "conditions": {
            "unmodified": True,
            "dynamic_link": True,
            "notice_id": "psycopg-binary@3.3.4",
        },
    },
    "tqdm@4.70.0": {
        "ecosystem": "pypi",
        "licence": "MIT AND MPL-2.0",
        "artifact_sha256": "7f585706bfddbdebf89daac705b2dfcc16890130727d3197ca62c732b4310953",
        "necessity_record": "ci/licence-gate/evidence/tqdm.md",
        "conditions": {
            "unmodified": True,
            "dynamic_link": True,
            "notice_id": "tqdm@4.70.0",
        },
    },
}
# B1/L2: pypdfium2 interim expired when digithings#239 landed (merge 88e045266a,
# head 3e172d94): digisearch[ingestion] uses pypdf; pypdfium2 is out of the
# published closure. Keep the table empty until a new interim is ratified.
INTERIM_ACCEPTANCES = {
}
# §4/§5: measured-absent / build-only dispositions. They suppress the
# inventory-level finding for a row that is outside every published closure,
# and FAIL CLOSED (not-shipped-in-closure) if the row ever appears in one.
# Bound to name@version + sha256 like Tier B; a version bump drops the record.
NOT_SHIPPED = {
    "@img/sharp-libvips-darwin-arm64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "e8350e62344d027995ef46cdd97a5ea1c88bc54ab82ab8c3fcb0c076d839675f",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-darwin-x64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "02a59a80669f04591bb050398e3fe2aa1a736624339e6aeafb9a7f33d3599b4f",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-arm64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "495e6c63c797c6b080a9dbd827a8cc0790b77f8f7d5d82f1764dadfc5068a845",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-arm@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "782aa1175daff0e9f7846f404daaa07eaea8c91903bc6b68b31e2a6227e6bba8",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-ppc64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "f4efe2825b01d38fd5f01bab9b132788fab14a2b26a011861617b4ba42b035f7",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-riscv64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "79353a1a045bd02afca80063fcf199ac68decb7cf2bfbc503722fb524d6bded9",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-s390x@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "e5a15f7f675b0719c98678d5ba78ea19e2b7b088fd756da8ead6e2a71f0a9646",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linux-x64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "e371cb713fc8822c96a0d3fb60a3d092799d0aefab6d7f1fb3b72d8d75f1d109",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linuxmusl-arm64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "d98395f7aa0f73e5f7306bdff30af7c310d15d9e003addbc36efb3c6613bfa59",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "@img/sharp-libvips-linuxmusl-x64@1.3.4": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "C",
        "artifact_sha256": "c6312802c16511458a1cf3d990c3e2b9dba555932caf297025ba0bec34ee5cbe",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16 (via sharp); the prebuilt libvips bundles imagequant "
            "2.4.1 (GPL-3.0-or-later). Absent from the shipped image: either not resolved for "
            "the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "sharp@0.35.5": {
        "ecosystem": "npm",
        "class": "not-shipped",
        "tier_if_shipped": "A",
        "artifact_sha256": "3b6bbbe6b308f5c383938ca4a31926cd5d79c4651ed8c5fda16a97da2014a9ac",
        "necessity_record": "ci/licence-gate/evidence/sharp.md",
        "notice_id": None,
        "rationale": (
            "Optional dependency of next@16; absent from the shipped image: either not resolved "
            "for the image's platform, or deleted in the builder stage after next build "
            "(apps/digichat/Dockerfile, digithings#367). Image optimisation is disabled. "
            "digithings#96."
        ),
    },
    "tld@0.13.2": {
        "ecosystem": "pypi",
        "class": "not-shipped",
        "tier_if_shipped": "B",
        "election": "MPL-1.1",
        "artifact_sha256": "9b8fdbdb880e7ba65b216a4937f2c94c49a7226723783d5838fc958ac76f4e0c",
        "necessity_record": "ci/licence-gate/evidence/tld.md",
        "notice_id": "tld@0.13.2",
        "rationale": (
            "Rides web-extract (NOT selected; #134 quarantine). The selected web-search "
            "extra carries no tld. Dormant MPL-1.1 election: applies only if web-extract is "
            "ever promoted to a published image, which requires a fresh disposition."
        ),
    },
    "pandas@3.0.5": {
        "ecosystem": "pypi",
        "class": "not-shipped",
        "tier_if_shipped": "A",
        "artifact_sha256": "d373ce03ffd84010ed9839fa73672a9c8256990532e158440c0085db7d914b34",
        "necessity_record": "ci/licence-gate/evidence/pandas.md",
        "notice_id": "pandas@3.0.5",
        "rationale": (
            "Only edgar-corpus/all/lightrag extras + excluded digiquant/runner. Measured: "
            "BSD-3 + 13 permissive bundled components; no GPL-covered files ship (the GPL "
            "strings are 9 PSF/CNRI historical prose lines). If ever shipped: Tier A + "
            "combined licence + NOTICE."
        ),
    },
    "caniuse-lite@1.0.30001826": {
        "ecosystem": "npm",
        "class": "build-only",
        "artifact_sha256": "33e5942420b2d187ab1543bd251e12938b2e4087c724ae0ae08f002d244499d8",
        "necessity_record": "ci/licence-gate/evidence/caniuse-lite.md",
        "notice_id": "caniuse-lite@1.0.30001826",
        "rationale": (
            "Measured absent from the digichat standalone runner tree, the static export "
            "and the digisearch closure; build-time browserslist data (next/browserslist). "
            "If ever shipped: a CC-BY-4.0 attribution line (re-disposition required)."
        ),
    },
    "cuda-bindings@13.5.0": {
        "ecosystem": "pypi",
        "class": "not-shipped",
        "tier_if_shipped": "A",
        "artifact_sha256": "a46a8cc84112d769d0f57bf3ae3fedc115cf09348f14da85a1a8200968b6f262",
        "necessity_record": "ci/licence-gate/evidence/cuda-bindings.md",
        "notice_id": None,
        "rationale": (
            "Only rerank/all (forbidden published extras) -> sentence-transformers -> "
            "torch(CUDA) -> cuda-bindings. Apache-2.0 since the 13.4.1 floor (#245; PyPI "
            "license_expression, wheel bundles the Apache-2.0 LICENSE), but still never "
            "shipped: GPU is an optional user-installed extra. CPU default holds by construction."
        ),
    },
    "matplotlib@3.11.1": {
        "ecosystem": "pypi",
        "class": "not-shipped",
        "tier_if_shipped": "A",
        "artifact_sha256": "ba8f811b8ddfac493734d6af0b2dff96919d0c28ca0d641858dab4262777c6ea",
        "necessity_record": "ci/licence-gate/evidence/matplotlib.md",
        "notice_id": None,
        "rationale": (
            "H3: not in the digisearch closure. matplotlib is reached only by the "
            "digigraph/digiquant visualization extras and excluded images; its inventory "
            "row is prose (non-SPDX Matplotlib Development Team agreement, PSF-style) and "
            "the wheel bundles DejaVu (Bitstream Vera/Arev) and STIX (SIL OFL-1.1) fonts. "
            "Promotion to a published image needs a bundled-component leaf, an OFL tier "
            "and a NOTICE first."
        ),
    },
}


# B1: the tables above are the portable core's DEFAULTS. The live gate reads
# the committed ``licence-policy.json`` and injects the same tables through
# ``set_tier_policy``, so the policy file — not a Python literal — is the
# runtime source of truth for every tier decision. ``tier_policy()`` is what
# each decision path consults; it falls back to the defaults when no policy
# document has been injected, which keeps the module usable standalone and
# keeps the synthetic tests independent of the committed policy file.
@dataclass(frozen=True)
class TierPolicy:
    tier_b: dict
    interim: dict
    not_shipped: dict
    elections: dict
    tier_c: frozenset
    closure_notice: frozenset
    tier_b_ids: frozenset


_DEFAULT_TIER_POLICY = TierPolicy(
    tier_b=TIER_B_ACCEPTANCES,
    interim=INTERIM_ACCEPTANCES,
    not_shipped=NOT_SHIPPED,
    elections=ELECTIONS,
    tier_c=TIER_C_RESTRICTED,
    closure_notice=CLOSURE_NOTICE_REQUIRED,
    tier_b_ids=TIER_B_IDS,
)
_injected_tier_policy: TierPolicy | None = None


def tier_policy() -> TierPolicy:
    """The tier tables the gate decides with: injected policy, else defaults."""
    return _injected_tier_policy or _DEFAULT_TIER_POLICY


def _tier_ids(value, field: str) -> frozenset:
    if not isinstance(value, (list, tuple, set, frozenset)):
        raise GateInputError("tier-policy-invalid", f"{field} is not a list")
    ids = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise GateInputError("tier-policy-invalid", f"{field} has a non-string id")
        ids.add(item)
    return frozenset(ids)


def _tier_table(value, field: str, kind: str, tier_b_ids: frozenset, tier_c: frozenset) -> dict:
    if not isinstance(value, dict):
        raise GateInputError("tier-policy-invalid", f"{field} is not an object")
    table: dict = {}
    for key, record in value.items():
        if not isinstance(key, str) or key.count("@") < 1:
            raise GateInputError("tier-policy-invalid", f"{field} key {key!r} is not name@version")
        # Split on the LAST '@' so scoped npm names (``@img/sharp-libvips-linux-x64@1.3.4``)
        # parse as name ``@img/sharp-libvips-linux-x64`` and version ``1.3.4``. The old
        # ``count("@") == 1`` rule made scoped packages impossible to record at all, which
        # is not a licence judgement — it was a parsing bug (digithings#96).
        name, version = key.rsplit("@", 1)
        if not name or not version or name.endswith("/"):
            raise GateInputError("tier-policy-invalid", f"{field} key {key!r} is not name@version")
        reason = validate_tier_record(record, kind, tier_b_ids, tier_c)
        if reason is not None:
            raise GateInputError("tier-policy-invalid", f"{field}[{key}] {reason}")
        table[key] = record
    return table


def load_tier_policy(doc) -> TierPolicy:
    """B1/M5: validate a policy document's tier encoding and return it.

    Every record is structurally checked here, so a malformed row is a
    structured input error (exit 2) instead of a silently ignored edit.
    """
    if not isinstance(doc, dict):
        raise GateInputError("tier-policy-invalid", "policy is not an object")
    elections = doc.get("elections")
    if not isinstance(elections, dict):
        raise GateInputError("tier-policy-invalid", "elections is not an object")
    for key, elected in elections.items():
        # Split on the last '@' for the same reason the tier tables do: scoped npm
        # names (``@img/sharp-libvips-linux-x64@1.3.4``) carry two.
        if not isinstance(key, str) or key.count("@") < 1:
            raise GateInputError("tier-policy-invalid", f"elections key {key!r} is not name@version")
        name, version = key.rsplit("@", 1)
        if not name or not version or name.endswith("/"):
            raise GateInputError("tier-policy-invalid", f"elections key {key!r} is not name@version")
        if not isinstance(elected, str) or not elected.strip():
            raise GateInputError("tier-policy-invalid", f"elections[{key!r}] is not a licence id")
    # N1: the document's own id sets validate its records; the injected policy
    # is not consulted, so a document is judged against itself.
    tier_b_ids = _tier_ids(doc.get("tier_b_ids"), "tier_b_ids")
    tier_c = _tier_ids(doc.get("tier_c_restricted"), "tier_c_restricted")
    if tier_b_ids & tier_c:
        raise GateInputError("tier-policy-invalid", "tier_b_ids overlaps tier_c_restricted")
    return TierPolicy(
        tier_b=_tier_table(doc.get("tier_b_acceptances"), "tier_b_acceptances", "tier-b", tier_b_ids, tier_c),
        interim=_tier_table(doc.get("interim_acceptances"), "interim_acceptances", "interim", tier_b_ids, tier_c),
        not_shipped=_tier_table(doc.get("not_shipped"), "not_shipped", "not-shipped", tier_b_ids, tier_c),
        elections=dict(elections),
        tier_c=tier_c,
        closure_notice=_tier_ids(doc.get("closure_notice_required"), "closure_notice_required"),
        tier_b_ids=tier_b_ids,
    )


def set_tier_policy(doc) -> TierPolicy:
    """B1: make the committed policy file the runtime source of truth."""
    global _injected_tier_policy
    _injected_tier_policy = load_tier_policy(doc)
    return _injected_tier_policy


def norm(name: str) -> str:
    """Package-name normalization shared with the runner (lower, _ -> -)."""
    return name.lower().replace("_", "-")
REVIEW_KINDS = frozenset(
    {
        "classifier",
        "prose",
        "custom",
        "invalid",
        "missing",
        "non-expression",
        "ambiguous-classifier",
    }
)
FLAG_EXTRA_NAMES = ("all", "rerank", "web-search")
TOKEN_RE = re.compile(
    r"\(|\)|\bAND\b|\bOR\b|\bWITH\b|\+"
    r"|DocumentRef-[A-Za-z0-9.\-]+:LicenseRef-[A-Za-z0-9.\-]+"
    r"|LicenseRef-[A-Za-z0-9.\-]+"
    r"|[A-Za-z0-9][A-Za-z0-9.\-]*"
)
REF_RE = re.compile(r"^(?:DocumentRef-[A-Za-z0-9.\-]+:)?LicenseRef-[A-Za-z0-9.\-]+$")
OPERATORS = frozenset({"AND", "OR", "WITH", "+", "(", ")"})
EXPORT_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._\-]*)==([^\s;]+)(?:\s*;\s*(.+?))?\s*(?:\\\s*)?$")


class ParseError(Exception):
    pass


class GateInputError(Exception):
    """Structured invalid input. The gate never crashes into exit 1."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class PolicyData:
    licenses_version: str
    exceptions_version: str
    license_by_lower: dict
    exception_ids: frozenset


@dataclass(frozen=True)
class Decision:
    accepted: bool
    reason: str
    normalized: str | None = None
    ids: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()


@dataclass(frozen=True)
class Notice:
    status: str
    blocks: bool


@dataclass(frozen=True)
class Acceptance:
    accepted: bool
    reason: str


@dataclass
class ImageResult:
    expression_contract_accepted: bool
    published_image_failed: bool
    reason: str
    findings: list = field(default_factory=list)
    notice_gate: Notice | None = None
    # H2: per-row shipped-closure notice gaps. Kept separate from the
    # expression contract so a notice failure still surfaces as
    # notice-evidence through release_gate (H4), with per-row detail.
    notice_findings: list = field(default_factory=list)


_DATA: PolicyData | None = None


def set_policy_data(data: PolicyData | None) -> None:
    global _DATA
    _DATA = data


def licensedata() -> PolicyData:
    if _DATA is None:
        raise GateInputError("policy-data-not-loaded", "call load_policy_data / set_policy_data first")
    return _DATA


def _as_json(name: str, value) -> dict:
    if isinstance(value, Path):
        try:
            value = json.loads(value.read_text())
        except OSError as error:
            raise GateInputError("spdx-data-missing", f"{name}: {error}") from error
        except ValueError as error:
            raise GateInputError("spdx-data-invalid", f"{name}: {error}") from error
    if not isinstance(value, dict):
        raise GateInputError("spdx-data-invalid", f"{name} is not a JSON object")
    return value


def load_policy_data(licenses, exceptions) -> PolicyData:
    """Load and pin the SPDX lists. Both versions must match (L5)."""
    licenses = _as_json("licenses", licenses)
    exceptions = _as_json("exceptions", exceptions)
    entries = licenses.get("licenses")
    if not isinstance(entries, list) or not all(isinstance(item, dict) and item.get("licenseId") for item in entries):
        raise GateInputError("spdx-data-invalid", "licenses.licenses entries lack licenseId")
    if not isinstance(exceptions.get("exceptions"), list) or not all(
        isinstance(item, dict) and item.get("licenseExceptionId") for item in exceptions["exceptions"]
    ):
        raise GateInputError("spdx-data-invalid", "exceptions.exceptions entries lack licenseExceptionId")
    licenses_version = licenses.get("licenseListVersion")
    exceptions_version = exceptions.get("licenseListVersion")
    if not licenses_version or not exceptions_version:
        raise GateInputError("spdx-data-invalid", "licenseListVersion missing")
    if licenses_version != exceptions_version:
        raise GateInputError(
            "spdx-version-mismatch",
            f"licenses {licenses_version} != exceptions {exceptions_version}",
        )
    by_lower = {item["licenseId"].casefold(): item["licenseId"] for item in entries}
    return PolicyData(
        licenses_version=licenses_version,
        exceptions_version=exceptions_version,
        license_by_lower=by_lower,
        exception_ids=frozenset(item["licenseExceptionId"] for item in exceptions["exceptions"]),
    )


def _canonical_id(token: str, data: PolicyData) -> str | None:
    return data.license_by_lower.get(token.casefold())


def _canonical_exception(token: str, data: PolicyData) -> str | None:
    if token in data.exception_ids:
        return token
    return data.exception_ids and next(
        (item for item in data.exception_ids if item.casefold() == token.casefold()), None
    )


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    pos = 0
    for match in TOKEN_RE.finditer(text):
        if any(not char.isspace() for char in text[pos : match.start()]):
            raise ParseError("unparsed")
        tokens.append(match.group())
        pos = match.end()
    if any(not char.isspace() for char in text[pos:]):
        raise ParseError("unparsed")
    if not tokens:
        raise ParseError("empty")
    return tokens


def _parse(text: str) -> dict:
    tokens = _tokenize(text)
    node, index = _parse_or(tokens, 0)
    if index != len(tokens):
        raise ParseError("trailing")
    return node


def _parse_or(tokens: list[str], index: int) -> tuple[dict, int]:
    node, index = _parse_and(tokens, index)
    terms = [node]
    while index < len(tokens) and tokens[index] == "OR":
        index += 1
        node, index = _parse_and(tokens, index)
        terms.append(node)
    if len(terms) == 1:
        return terms[0], index
    return {"op": "or", "terms": terms}, index


def _parse_and(tokens: list[str], index: int) -> tuple[dict, int]:
    node, index = _parse_simple(tokens, index)
    terms = [node]
    while index < len(tokens) and tokens[index] == "AND":
        index += 1
        node, index = _parse_simple(tokens, index)
        terms.append(node)
    if len(terms) == 1:
        return terms[0], index
    return {"op": "and", "terms": terms}, index


def _parse_simple(tokens: list[str], index: int) -> tuple[dict, int]:
    if index >= len(tokens):
        raise ParseError("truncated")
    if tokens[index] == "(":
        index += 1
        node, index = _parse_or(tokens, index)
        if index >= len(tokens) or tokens[index] != ")":
            raise ParseError("paren")
        return node, index + 1
    token = tokens[index]
    if token in OPERATORS:
        raise ParseError("operator")
    index += 1
    plus = False
    if index < len(tokens) and tokens[index] == "+":
        plus = True
        index += 1
    exception = None
    if index < len(tokens) and tokens[index] == "WITH":
        index += 1
        if index >= len(tokens) or tokens[index] in OPERATORS:
            raise ParseError("exception")
        exception = tokens[index]
        index += 1
    if REF_RE.fullmatch(token):
        if plus or exception is not None:
            raise ParseError("ref")
        return {"op": "ref", "ref": token}, index
    data = licensedata()
    return {
        "op": "id",
        "id": _canonical_id(token, data),
        "raw": token,
        "plus": plus,
        "exception": None if exception is None else _canonical_exception(exception, data),
        "raw_exception": exception,
    }, index


def _walk(node: dict) -> tuple[tuple[str, ...], tuple[str, ...]]:
    ids: list[str] = []
    exceptions: list[str] = []

    def visit(item: dict) -> None:
        if item["op"] == "id":
            if item["id"] is not None:
                ids.append(item["id"])
            if item["exception"] is not None:
                exceptions.append(item["exception"])
            return
        if item["op"] in {"and", "or"}:
            for term in item["terms"]:
                visit(term)

    visit(node)
    return tuple(ids), tuple(exceptions)


def _decide_id(node: dict) -> Decision:
    if node["plus"]:
        return Decision(False, "plus-operator")
    if node["raw_exception"] is not None and node["exception"] is None:
        return Decision(False, "unlisted-exception")
    if node["id"] is None:
        return Decision(False, "invalid")
    if node["id"] not in APPROVED:
        if node["id"] in tier_policy().tier_c:
            return Decision(False, "tier-c-restricted")
        if node["exception"] is not None:
            return Decision(False, "exception-on-non-permissive")
        return Decision(False, "not-approved")
    if node["exception"] is not None:
        normalized = f"{node['id']} WITH {node['exception']}"
        return Decision(True, "listed-exception", normalized)
    return Decision(True, "permissive-expression", node["id"])


def _decide(node: dict) -> Decision:
    if node["op"] == "ref":
        return Decision(False, "custom", node["ref"])
    if node["op"] == "id":
        return _decide_id(node)
    parts = [_decide(term) for term in node["terms"]]
    if node["op"] == "or":
        if all(part.accepted for part in parts):
            return Decision(True, "permissive-expression")
        return Decision(False, "or-not-elected")
    # AND (L4): carry the first offending part's reason instead of a
    # precedence list that hides the actual id's reason.
    if all(part.accepted for part in parts):
        reason = (
            "listed-exception"
            if any(part.reason == "listed-exception" for part in parts)
            else "permissive-expression"
        )
        return Decision(True, reason)
    return Decision(False, parts[0].reason if not parts[0].accepted else next(part.reason for part in parts if not part.accepted))


def evaluate_expression(text: str, election: str | None = None) -> Decision:
    """B1: an optional recorded OR-election (ELECTIONS data) selects one side
    of a top-level OR. The elected id must be a side of the expression and is
    then decided on its own. Without an election the default is unchanged:
    every side of an AND/OR must be allowed."""
    try:
        node = _parse(text)
    except ParseError:
        return Decision(False, "not-an-expression")
    if election is not None:
        if node["op"] != "or":
            return Decision(False, "election-not-an-or")
        chosen = next(
            (term for term in node["terms"] if term["op"] == "id" and term["id"] == election),
            None,
        )
        if chosen is None:
            return Decision(False, "election-not-in-expression")
        decision = _decide(chosen)
        ids, exceptions = _walk(chosen)
        reason = "or-elected" if decision.accepted else decision.reason
        return Decision(decision.accepted, reason, decision.normalized, ids, exceptions)
    decision = _decide(node)
    ids, exceptions = _walk(node)
    return Decision(decision.accepted, decision.reason, decision.normalized, ids, exceptions)


def evaluate_metadata(record: dict, election: str | None = None) -> Decision:
    kind = record.get("metadata_kind")
    text = record.get("text") or ""
    if kind == "expression":
        return evaluate_expression(text, election)
    if kind == "exact-alias":
        # L1: exact match after whitespace strip; case included.
        mapped = EXACT_ALIASES.get(text.strip())
        if mapped is None:
            return Decision(False, "not-an-alias")
        return Decision(True, "exact-alias", mapped, (mapped,), ())
    if kind == "classifier" and text.strip() == "Apache-2.0":
        # The id is not accepted from a classifier. Notice still applies.
        return Decision(False, "classifier", None, ("Apache-2.0",), ())
    if kind in REVIEW_KINDS:
        return Decision(False, kind)
    return Decision(False, "invalid")


def notice_gate(decision: Decision, notice_status: str | None, notice_entry=None, *, closure: bool = False) -> Notice:
    """L2: the ids that need notice evidence are explicit data.

    A row is evidenced when the inventory records a NOTICE file present in
    the artifact, or when the image notices file carries a valid sha-bound
    entry for this exact package (Chris 2026-11-18 ruling). An invalid or
    absent entry never satisfies; "unknown" stays unknown.

    H2: ``closure=True`` (the shipped-closure path) extends enforcement to
    every reproduction-required id (CLOSURE_NOTICE_REQUIRED). Evidence is a
    shipped licence file OR a NOTICE entry carrying verbatim text;
    ``artifact-opened-no-licence-file`` blocks unless NOTICE supplies the
    text. A verified-absence entry proves absence but supplies no text, so
    it cannot evidence a non-Apache reproduction id. Apache-2.0 keeps the
    stricter ruling (any valid sha-bound entry, including verified-absence).
    The inventory scope (``closure=False``) is unchanged: NOTICE_REQUIRED.
    """
    required = tier_policy().closure_notice if closure else NOTICE_REQUIRED
    ids = set(decision.ids) & required
    if not ids:
        return Notice("not-applicable", False)
    if not closure:
        if notice_status == "notice-file-present" or valid_notice_entry(notice_entry):
            return Notice("evidenced", False)
        if notice_status == "unknown":
            return Notice("unknown", True)
        return Notice("gap", True)
    valid = valid_notice_entry(notice_entry)
    text_entry = valid and notice_entry["kind"] in ("notice-file", "attribution-license")
    shipped = notice_status in ("notice-file-present", "licence-file-present-no-notice")
    for lid in sorted(ids):
        if lid == "Apache-2.0":
            ok = notice_status == "notice-file-present" or valid
        else:
            ok = shipped or text_entry
        if not ok:
            return Notice("unknown" if notice_status == "unknown" else "gap", True)
    return Notice("evidenced", False)


def _is_sha256(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def valid_notice_entry(entry) -> bool:
    """A notices-file entry counts only when it is complete and sha-bound."""
    if not isinstance(entry, dict) or entry.get("kind") not in NOTICE_EVIDENCE_KINDS:
        return False
    if entry.get("digest_verified") is not True:
        return False
    if not _is_sha256(entry.get("artifact_sha256")):
        return False
    count = entry.get("member_count")
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        return False
    if not _is_sha256(entry.get("names_digest")):
        return False
    kind = entry["kind"]
    if kind in ("notice-file", "attribution-license"):
        if not isinstance(entry.get("source_file"), str) or not entry.get("source_file"):
            return False
        if not _is_sha256(entry.get("source_file_sha256")):
            return False
        return _is_sha256(entry.get("text_sha256"))
    return True


def index_notices(doc) -> dict:
    """Index the gate document's notices evidence by (normalized name, version)."""
    if doc is None:
        return {}
    if not isinstance(doc, dict):
        raise GateInputError("notices-invalid", "notices is not an object")
    entries = doc.get("entries")
    if not isinstance(entries, list):
        raise GateInputError("notices-invalid", "notices.entries is not a list")
    index: dict = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise GateInputError("notices-invalid", f"notices entry {entry!r} is not a mapping")
        key = (norm(str(entry.get("name"))), str(entry.get("version")))
        index[key] = entry
    return index


_LICENCE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9.+-]*")


def _licence_terms(licence: str, operators: frozenset) -> tuple[str, ...] | None:
    """N1: a recorded licence is a flat chain of ids joined by one operator
    kind. Parentheses, WITH, mixed operators and free text are not chains and
    return None."""
    tokens = licence.split()
    if len(tokens) % 2 == 0:
        return None
    terms = tokens[0::2]
    ops = set(tokens[1::2])
    if not ops <= operators or len(ops) > 1 or not all(_LICENCE_ID.fullmatch(term) for term in terms):
        return None
    return tuple(terms)


def validate_tier_record(record, kind: str, tier_b_ids=None, tier_c=None) -> str | None:
    """B1: structural validation of a data-bound disposition record. Returns
    the first failure reason, or None when the record is well-formed.
    ``tier_b_ids``/``tier_c`` default to the injected policy's sets."""
    policy = tier_policy()
    tier_b_ids = policy.tier_b_ids if tier_b_ids is None else tier_b_ids
    tier_c = policy.tier_c if tier_c is None else tier_c
    if not isinstance(record, dict):
        return "tier-record-invalid"
    if not _is_sha256(record.get("artifact_sha256")):
        return "tier-record-invalid"
    necessity = record.get("necessity_record")
    if not isinstance(necessity, str) or not necessity.strip():
        return "tier-record-invalid"
    if kind in ("tier-b", "interim"):
        conditions = record.get("conditions")
        if (
            not isinstance(conditions, dict)
            or conditions.get("unmodified") is not True
            or conditions.get("dynamic_link") is not True
        ):
            return "tier-conditions-unmet"
        notice_id = conditions.get("notice_id")
        if not isinstance(notice_id, str) or not notice_id:
            return "tier-record-invalid"
    if kind == "tier-b":
        licence = record.get("licence")
        if not isinstance(licence, str) or not licence.strip():
            return "tier-record-invalid"
        terms = _licence_terms(licence, frozenset({"AND"}))
        if terms is None or any(term.startswith("LicenseRef") or term in tier_c for term in terms):
            return "tier-licence-invalid"
        if not all(term in APPROVED or term in tier_b_ids for term in terms):
            return "tier-licence-invalid"
        if not any(term in tier_b_ids for term in terms):
            return "tier-licence-invalid"
    if kind == "interim":
        licence = record.get("licence")
        if not isinstance(licence, str) or not licence.strip():
            return "tier-record-invalid"
        terms = _licence_terms(licence, frozenset({"AND", "OR"}))
        if terms is None or not all(term in APPROVED for term in terms):
            return "tier-licence-invalid"
        for field in ("caveat", "replacement"):
            value = record.get(field)
            if not isinstance(value, str) or not value.strip():
                return "tier-record-invalid"
    if kind == "not-shipped":
        if record.get("class") not in ("not-shipped", "build-only"):
            return "tier-record-invalid"
        rationale = record.get("rationale")
        if not isinstance(rationale, str) or not rationale.strip():
            return "tier-record-invalid"
        notice_id = record.get("notice_id")
        if notice_id is not None and (not isinstance(notice_id, str) or not notice_id):
            return "tier-record-invalid"
    return None


def resolve_tier(row: dict, notice_entry, lock_sha256s) -> Decision | None:
    """B1/M5/L3: resolve a data-bound tier disposition for a row.

    Returns None when no record binds this name@version (the caller keeps
    the expression decision). A bound record must be structurally valid, its
    NOTICE entry (when required) must exist, be valid and carry the same
    artifact sha256, and its sha256 must be among the lock's artifact hashes
    for that name@version when those are supplied. ``lock_sha256s=None``
    means no lock data exists for the row (e.g. npm); the notice-entry sha
    binding still applies. A valid NOT_SHIPPED record returns a non-accepted
    ``not-shipped`` decision: suppressed at inventory scope, fail-closed in a
    published closure.
    """
    key = f"{norm(str(row.get('name')))}@{row.get('version')}"
    policy = tier_policy()
    for table, kind in (
        (policy.tier_b, "tier-b"),
        (policy.interim, "interim"),
        (policy.not_shipped, "not-shipped"),
    ):
        record = table.get(key)
        if record is None:
            continue
        invalid = validate_tier_record(record, kind)
        if invalid:
            return Decision(False, invalid)
        # N1: the recorded licence must be the row's own expression. A Tier B
        # row without an expression, or with a different one, never matches.
        if kind == "tier-b" and (row.get("metadata_kind") != "expression" or row.get("text") != record["licence"]):
            return Decision(False, "tier-licence-mismatch")
        if kind == "interim" and row.get("metadata_kind") == "expression" and row.get("text") != record["licence"]:
            return Decision(False, "tier-licence-mismatch")
        if kind == "not-shipped":
            notice_id = record.get("notice_id")
        else:
            notice_id = record["conditions"]["notice_id"]
        if notice_id:
            if (
                not valid_notice_entry(notice_entry)
                or notice_entry.get("artifact_sha256") != record["artifact_sha256"]
            ):
                return Decision(False, "tier-notice-missing")
        if lock_sha256s is not None and record["artifact_sha256"] not in lock_sha256s:
            return Decision(False, "tier-binding-stale")
        if kind == "not-shipped":
            return Decision(False, "not-shipped")
        ids: tuple[str, ...] = ()
        if row.get("metadata_kind") == "expression":
            ids = evaluate_expression(row.get("text") or "").ids
        reason = "tier-b-accepted" if kind == "tier-b" else "interim-accepted"
        return Decision(True, reason, None, ids, ())
    return None


def aggregate_image_notice(rows) -> Notice | None:
    """H2: the image's own notice evidence, aggregated over its closure.

    Rows are (decision, notice_status) or (decision, notice_status,
    notice_entry) tuples; the entry, when present, is the image notices-file
    evidence for that row. Returns None when no closure row was evaluated.
    The closure scope enforces every reproduction-required id (H2).
    """
    if not rows:
        return None
    required = []
    closure_notice = tier_policy().closure_notice
    for item in rows:
        decision, status = item[0], item[1]
        entry = item[2] if len(item) > 2 else None
        if set(decision.ids) & closure_notice:
            required.append(notice_gate(decision, status, entry, closure=True))
    if not required:
        return Notice("not-applicable", False)
    if all(item.status == "evidenced" for item in required):
        return Notice("evidenced", False)
    status = "unknown" if any(item.status == "unknown" for item in required) else "gap"
    return Notice(status, True)


def derive_extras(contract: dict) -> list[str]:
    """M2: one source of truth. A declared list wins after the consistency
    check; a contract without a list derives its extras from the flags."""
    declared = contract.get("extras")
    if isinstance(declared, list):
        return sorted(set(declared))
    extras = set()
    for name in FLAG_EXTRA_NAMES:
        if contract.get(f"selects_{name.replace('-', '_')}"):
            extras.add(name)
    return sorted(extras)


def validate_contract_selection(contract: dict) -> list[dict]:
    """M2: the declared list and the selects_* flags may not contradict."""
    declared = contract.get("extras")
    if not isinstance(declared, list):
        return []
    declared_set = set(declared)
    findings = []
    for name in FLAG_EXTRA_NAMES:
        key = f"selects_{name.replace('-', '_')}"
        if key not in contract:
            continue
        if contract[key] and name not in declared_set:
            findings.append(
                {"reason": "contract-inconsistent", "detail": f"{key} selects {name!r} not in extras"}
            )
        if contract[key] is False and name in declared_set:
            findings.append(
                {"reason": "contract-inconsistent", "detail": f"extras selects {name!r} but {key} is false"}
            )
    return findings


def _decision_for_row(package: dict) -> Decision:
    election = tier_policy().elections.get(f"{norm(str(package.get('name')))}@{package.get('version')}")
    if package.get("metadata_kind"):
        return evaluate_metadata(package, election)
    return evaluate_expression(package.get("text") or "", election)


def image_gate(contract: dict) -> ImageResult:
    """H1/H2/H3 gate for one image contract. Coverage must be proven.

    A published-image contract needs: non-empty declared or flag-derived
    extras, a closure, ``expected_package_count`` and ``extra_package_counts``
    from the resolution (``uv export --frozen``), and every extra mapped.
    """
    role = contract.get("role")
    if role is None:
        role = "published-image" if contract.get("release_image") else "runner-download"
    if role == "excluded":
        rationale = contract.get("exclusion")
        if not isinstance(rationale, str) or not rationale.strip():
            raise GateInputError(
                "exclusion-rationale-missing",
                str(contract.get("path") or ""),
            )
        return ImageResult(
            expression_contract_accepted=False,
            published_image_failed=False,
            reason="excluded",
        )
    if role == "runner-download":
        return ImageResult(
            expression_contract_accepted=False,
            published_image_failed=False,
            reason="runner-download-not-release",
        )
    if role != "published-image":
        return ImageResult(
            expression_contract_accepted=False,
            published_image_failed=True,
            reason="unknown-role",
        )
    findings: list[dict] = []
    extras = derive_extras(contract)
    findings.extend(validate_contract_selection(contract))
    if not extras:
        findings.append({"reason": "missing-extras"})
    declared_set = set(extras)
    forbidden = sorted(declared_set & FORBIDDEN_PUBLISHED_EXTRAS)
    if forbidden:
        findings.append({"reason": "forbidden-extra", "extras": forbidden})
    raw_closure = contract.get("closure")
    if raw_closure is None or raw_closure == []:
        findings.append({"reason": "missing-closure"})
    rows: list[tuple[Decision, str | None]] = []
    notice_findings: list[dict] = []
    for package in raw_closure or []:
        if not isinstance(package, dict):
            findings.append({"reason": "inventory-invalid", "detail": f"closure row {package!r} is not a mapping"})
            continue
        decision = _decision_for_row(package)
        if not decision.accepted:
            tier = resolve_tier(package, package.get("notice_entry"), package.get("artifact_sha256s"))
            if tier is not None:
                decision = tier
        rows.append((decision, package.get("notice_status"), package.get("notice_entry")))
        if decision.reason == "not-shipped":
            # §4/§5 fail-closed: a measured-absent/build-only disposition
            # appeared in a published closure. Promotion needs a fresh
            # disposition, never a silent pass.
            findings.append(
                {
                    "reason": "not-shipped-in-closure",
                    "name": package.get("name"),
                    "detail": "not-shipped/build-only record bound to a row that ships; re-disposition required",
                }
            )
        elif not decision.accepted:
            findings.append(
                {
                    "reason": "closure-not-allowed",
                    "name": package.get("name"),
                    "detail": decision.reason,
                }
            )
        row_notice = notice_gate(
            decision, package.get("notice_status"), package.get("notice_entry"), closure=True
        )
        if row_notice.blocks:
            notice_findings.append(
                {"reason": "closure-notice-evidence", "name": package.get("name"), "detail": row_notice.status}
            )
    expected = contract.get("expected_package_count")
    counts = contract.get("extra_package_counts")
    if expected is None or counts is None:
        findings.append({"reason": "coverage-unproven"})
    else:
        if not isinstance(expected, int) or expected < 0:
            findings.append({"reason": "inventory-invalid", "detail": f"expected_package_count {expected!r}"})
        elif len(rows) < expected:
            findings.append(
                {"reason": "coverage-shortfall", "detail": f"{len(rows)} evaluated < {expected} exported"}
            )
        if not isinstance(counts, dict):
            findings.append({"reason": "inventory-invalid", "detail": "extra_package_counts is not a mapping"})
        else:
            for extra in extras:
                if counts.get(extra, 0) <= 0:
                    findings.append({"reason": "unmapped-extra", "extra": extra})
    accepted = not findings
    return ImageResult(
        expression_contract_accepted=accepted,
        published_image_failed=not accepted,
        reason="published-image-allowed" if accepted else "published-image-rejected",
        findings=findings,
        notice_gate=aggregate_image_notice(rows),
        notice_findings=notice_findings,
    )


def release_gate(subject, notice: Notice | None = None) -> Acceptance:
    """H2: the image decides from its own aggregate notice; the caller may
    not supply one (E9). Row acceptance needs an evaluated, non-blocking
    notice (L3 collapsed to three outcomes)."""
    if isinstance(subject, ImageResult):
        if notice is not None:
            raise GateInputError(
                "image-notice-not-caller-supplied",
                "image notice comes from image_gate, not the caller",
            )
        if subject.reason == "runner-download-not-release":
            return Acceptance(False, "runner-download-not-release")
        if subject.reason == "excluded":
            return Acceptance(False, "excluded")
        if not subject.expression_contract_accepted:
            return Acceptance(False, "image-contract")
        if subject.notice_gate is None:
            return Acceptance(False, "notice-not-evaluated")
        if subject.notice_gate.blocks:
            return Acceptance(False, "notice-evidence")
        return Acceptance(True, "pass")
    if not isinstance(subject, Decision):
        raise GateInputError("invalid-subject", type(subject).__name__)
    if notice is None:
        return Acceptance(False, "notice-not-evaluated")
    if not isinstance(notice, Notice):
        raise GateInputError("invalid-notice", type(notice).__name__)
    if not subject.accepted:
        return Acceptance(False, subject.reason)
    if notice.blocks:
        return Acceptance(False, "notice-evidence")
    return Acceptance(True, "pass")


def validate_inventory_binding(
    inventory: dict, candidate_sha: str | None, lock_sha256: str | None
) -> list[dict]:
    """M1: the inventory is bound to the candidate SHA and the lock blob."""
    if candidate_sha is None or lock_sha256 is None:
        return [{"reason": "binding-expected-missing"}]
    errors = []
    bound_candidate = inventory.get("candidate_sha")
    bound_lock = inventory.get("lock_sha256")
    if not bound_candidate or not bound_lock:
        errors.append({"reason": "inventory-unbound"})
        return errors
    if bound_candidate != candidate_sha:
        errors.append(
            {"reason": "inventory-stale", "detail": f"candidate {bound_candidate} != checkout {candidate_sha}"}
        )
    if bound_lock != lock_sha256:
        errors.append(
            {"reason": "inventory-stale", "detail": f"lock {bound_lock} != checkout {lock_sha256}"}
        )
    return errors


def unmodelled_images(discovered: list[str], contracts: dict) -> list[str]:
    """M5: a discovered published image with no contract entry is a finding."""
    missing = []
    for path in discovered:
        covered = any(
            isinstance(contract, dict)
            and (path == contract.get("path") or path in (contract.get("covers") or []))
            for contract in contracts.values()
        )
        if not covered:
            missing.append(path)
    return missing


def parse_uv_export(text: str) -> list[tuple[str, str | None, str | None]]:
    """H3: parse ``uv export --frozen`` output into (name, version, marker).

    Comments, option lines and continuation lines are skipped. Direct
    references keep version None so the gate can still evaluate them. The
    environment marker after ``;`` is preserved verbatim (or None).
    """
    rows: list[tuple[str, str | None, str | None]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("-"):
            continue
        if line[:1] == " ":
            continue
        match = EXPORT_RE.match(stripped)
        if match:
            rows.append((match.group(1), match.group(2), match.group(3)))
    return rows


# The release-image target for closure marker evaluation. Declared here
# because the published image ships Linux CPython (digisearch/Dockerfile
# FROM python:3.12-slim); the machine architecture is deliberately NOT
# declared (M1) — any marker comparing an unlisted variable fails closed
# and the row stays in the closure.
RELEASE_TARGET = {
    "sys_platform": "linux",
    "os_name": "posix",
    "implementation_name": "cpython",
    "platform_python_implementation": "CPython",
    "python_version": "3.12",
}


def marker_holds_on_release_target(marker: str | None) -> bool:
    """True when the closure row ships on the release image.

    Fail-closed: None (no marker) holds; an unparseable marker or an
    unknown variable comparison holds (the row stays evaluated, exactly as
    before this rule); only a marker that is provably false on the release
    target excludes the row.
    """
    if not marker:
        return True
    parts = [part.strip() for part in marker.split(" and ") if part.strip()]
    for part in parts:
        negated = False
        expression = part
        if expression.startswith("not ") and " in " in expression:
            negated = True
            expression = expression[4:].strip()
        match = re.fullmatch(
            r"([A-Za-z_][A-Za-z0-9_.]*)\s*(==|!=|in|not in)\s*'?([^']*)'?",
            expression,
        )
        if match is None:
            continue  # unparseable: fail closed, row stays
        variable, operator, value = match.group(1), match.group(2), match.group(3).strip("'\"")
        if variable not in RELEASE_TARGET:
            continue  # undeclared variable: fail closed, row stays
        actual = RELEASE_TARGET[variable]
        if operator == "==":
            result = actual == value
        elif operator == "!=":
            result = actual != value
        elif operator in ("in", "not in"):
            # PEP 508-style membership: the right side is a comma-separated
            # list of alternatives ("posix, nt"), not a substring haystack.
            members = [item.strip().strip("'\"") for item in value.split(",") if item.strip()]
            held = actual in members
            result = held if operator == "in" else not held
        if negated:
            result = not result
        if result is False:
            return False
    return True


def evaluate_inventory_packages(inventory: dict, notices=None, lock_artifacts=None) -> list[tuple[dict, Decision, Notice]]:
    """Evaluate every inventory row. Structured error, never KeyError (M3).

    B1/M5: ``lock_artifacts`` maps name@version to the lock's artifact
    sha256 list; it binds the tier dispositions to the shipped artifacts.
    NOTICE enforcement here stays at inventory scope (NOTICE_REQUIRED); the
    shipped-closure extension (H2) lives in image_gate.
    """
    packages = inventory.get("packages")
    if not isinstance(packages, list):
        raise GateInputError("inventory-invalid", "inventory.packages is not a list")
    evaluated = []
    for row in packages:
        if not isinstance(row, dict):
            raise GateInputError("inventory-invalid", f"inventory row {row!r} is not a mapping")
        decision = _decision_for_row(row)
        entry = None
        if notices is not None:
            entry = notices.get((norm(str(row.get("name"))), str(row.get("version"))))
        if not decision.accepted:
            key = f"{norm(str(row.get('name')))}@{row.get('version')}"
            tier = resolve_tier(row, entry, (lock_artifacts or {}).get(key))
            if tier is not None:
                decision = tier
        notice = notice_gate(decision, row.get("notice_status"), entry)
        evaluated.append((row, decision, notice))
    return evaluated


def run_gate(doc: dict) -> tuple[int, dict]:
    """The durable gate. Returns (exit_code, report): 0 clean, 1 findings,
    2 cannot evaluate. Every invalid input is structured, never exit 1."""
    try:
        return _run_gate(doc)
    except GateInputError as error:
        return 2, {"exit": 2, "errors": [{"reason": error.reason, "detail": error.detail}], "findings": []}


SHIPPED_NOTICE_REASON = "shipped-notice-evidence-missing"


def notice_evidence_line(row: dict) -> str | None:
    """The NOTICE line that carries a closure row's notice evidence, or None.

    ci/licence-gate/generate_notice.py writes exactly this line for every
    evidenced row. The gate checks for the same line, so the two cannot drift
    apart silently: a changed name, version, kind or digest breaks the match.
    """
    entry = row.get("notice_entry")
    if not isinstance(entry, dict):
        return None
    text_sha = entry.get("text_sha256") or "-"
    return (
        f"{row.get('name')} {row.get('version')} | {entry.get('kind')} | "
        f"artifact_sha256={entry.get('artifact_sha256')} | text_sha256={text_sha}"
    )


def shipped_notice_findings(contract: dict, notice_text: str | None) -> list[dict]:
    """Each evidenced closure row of a published image must appear in its shipped NOTICE.

    An image with no evidenced rows owes nothing here, unless it declares a
    notice_path, which must then exist. An evidenced row with no declared
    notice_path, a missing NOTICE file, or a missing or drifted line is a finding.
    """
    evidenced = []
    for row in contract.get("closure") or []:
        if isinstance(row, dict):
            line = notice_evidence_line(row)
            if line is not None:
                evidenced.append((row, line))
    declared = contract.get("notice_path")
    if not evidenced and not declared:
        return []
    if not declared:
        return [{"reason": SHIPPED_NOTICE_REASON, "detail": "evidenced rows but no notice_path declared"}]
    if notice_text is None:
        return [{"reason": SHIPPED_NOTICE_REASON, "detail": f"shipped NOTICE absent at {declared}"}]
    shipped = {line.strip() for line in notice_text.splitlines()}
    return [
        {
            "reason": SHIPPED_NOTICE_REASON,
            "name": row.get("name"),
            "version": row.get("version"),
            "detail": "notice evidence line missing or drifted in shipped NOTICE",
        }
        for row, line in evidenced
        if line not in shipped
    ]


def _run_gate(doc: dict) -> tuple[int, dict]:
    if not isinstance(doc, dict):
        raise GateInputError("invalid-input", "gate document is not an object")
    licensedata()
    errors: list[dict] = []
    findings: list[dict] = []
    expected_candidate = doc.get("candidate_sha")
    expected_lock = doc.get("lock_sha256")
    inventory = doc.get("inventory") or {}
    errors.extend(validate_inventory_binding(inventory, expected_candidate, expected_lock))

    notices = index_notices(doc.get("notices")) if doc.get("notices") is not None else {}
    lock_artifacts = doc.get("lock_artifacts") or {}
    if not isinstance(lock_artifacts, dict):
        raise GateInputError("invalid-input", "lock_artifacts is not a mapping")
    packages = (
        evaluate_inventory_packages(inventory, notices, lock_artifacts) if isinstance(inventory, dict) else []
    )
    not_shipped = 0
    for row, decision, notice in packages:
        if decision.reason == "not-shipped":
            # §4/§5: a valid measured-absent/build-only disposition is outside
            # the shipped closure; it is not an expression allowance and never
            # passes a published closure (image_gate fails it closed there).
            not_shipped += 1
        elif not decision.accepted:
            findings.append({"reason": "package-not-accepted", "name": row.get("name"), "detail": decision.reason})
        if notice.blocks:
            findings.append({"reason": "notice-evidence", "name": row.get("name"), "detail": notice.status})

    images_doc = doc.get("images") or {}
    discovered = images_doc.get("discovered")
    if not isinstance(discovered, list) or not discovered:
        errors.append({"reason": "image-discovery-missing"})
        discovered = []
    contracts = images_doc.get("contracts") or {}
    errors.extend(
        {"reason": "unmodelled-image", "detail": path} for path in unmodelled_images(discovered, contracts)
    )
    images_report: dict = {}
    for name, contract in contracts.items():
        if not isinstance(contract, dict):
            raise GateInputError("inventory-invalid", f"image contract {name!r} is not a mapping")
        result = image_gate(contract)
        acceptance = release_gate(result)
        images_report[name] = {
            "reason": result.reason,
            "findings": result.findings,
            "notice_gate": None if result.notice_gate is None else result.notice_gate.status,
            "notice_blocks": None if result.notice_gate is None else result.notice_gate.blocks,
            "release_acceptance": {"accepted": acceptance.accepted, "reason": acceptance.reason},
        }
        findings.extend(
            {"image": name, **finding} for finding in result.findings if result.published_image_failed
        )
        # H2: per-row shipped-closure notice gaps are real findings even when
        # the expression contract passed (they also block release acceptance).
        findings.extend({"image": name, **finding} for finding in result.notice_findings)
        # The shipped NOTICE carries every evidenced closure row (generated block).
        role = contract.get("role") or ("published-image" if contract.get("release_image") else None)
        if role == "published-image":
            shipped = doc.get("shipped_notices") or {}
            findings.extend(
                {"image": name, **finding}
                for finding in shipped_notice_findings(contract, shipped.get(name))
            )
        # H4: a published image that is not accepted must reach exit 1 even when
        # its expression contract passed (e.g. only its NOTICE evidence failed).
        # excluded/runner-download are deliberately unaccepted, never failures.
        already_failed = result.published_image_failed and bool(result.findings)
        if not acceptance.accepted and acceptance.reason not in NON_FAILURE_IMAGE_REASONS and not already_failed:
            findings.append(
                {"image": name, "reason": "release-not-accepted", "detail": acceptance.reason}
            )
    allowed = sum(1 for _, decision, _ in packages if decision.accepted)
    tier_b_accepted = sum(1 for _, decision, _ in packages if decision.accepted and decision.reason == "tier-b-accepted")
    interim_accepted = sum(1 for _, decision, _ in packages if decision.accepted and decision.reason == "interim-accepted")
    blocking = sum(1 for _, _, notice in packages if notice.blocks)
    report = {
        "exit": 0,
        "counts": {
            "packages": len(packages),
            "expression_allowed": allowed,
            "notice_blocking": blocking,
            "not_shipped": not_shipped,
            "tier_b_accepted": tier_b_accepted,
            "interim_accepted": interim_accepted,
        },
        "errors": errors,
        "findings": findings,
        "images": images_report,
    }
    code = 2 if errors else 1 if findings else 0
    report["exit"] = code
    return code, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="licence_gate", description="Licence policy gate (0 clean, 1 findings, 2 cannot evaluate)")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="run the gate over a JSON document")
    check.add_argument("--input", required=True, type=Path, help="gate input JSON (inventory, images, expected shas)")
    check.add_argument("--licenses", required=True, type=Path, help="SPDX licence list JSON")
    check.add_argument("--exceptions", required=True, type=Path, help="SPDX exception list JSON")
    check.add_argument("--json", dest="json_out", type=Path, default=None, help="write the report JSON here")
    args = parser.parse_args(argv)
    try:
        data = load_policy_data(args.licenses, args.exceptions)
        set_policy_data(data)
        doc = json.loads(args.input.read_text())
    except GateInputError as error:
        print(json.dumps({"exit": 2, "errors": [{"reason": error.reason, "detail": error.detail}]}))
        return 2
    except (OSError, ValueError) as error:
        print(json.dumps({"exit": 2, "errors": [{"reason": "cannot-read-input", "detail": str(error)}]}))
        return 2
    code, report = run_gate(doc)
    if args.json_out is not None:
        args.json_out.write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"exit={code} packages={report['counts']['packages']} "
        f"allowed={report['counts']['expression_allowed']} "
        f"tier_b={report['counts']['tier_b_accepted']} "
        f"interim={report['counts']['interim_accepted']} "
        f"errors={len(report['errors'])} findings={len(report['findings'])}"
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
