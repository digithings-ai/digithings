"""Tests for the reusable licence gate module (licence_gate.py).

Each regression is tagged with the review finding or probe it locks down
(the independent policy review of 2026-11-15, H1-H5 / M1-M5 / L1-L6, probes E7-E20).

The module is product-ready: no absolute paths, no import-time file I/O.
SPDX data is injected as dicts (or paths) and its version is asserted.
"""

from __future__ import annotations

import dataclasses
import json
import unittest

import licence_gate as lg

TLD = "MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later"
TORCH = (
    "Apache-2.0 AND Apache-2.0 WITH LLVM-exception AND BSD-2-Clause "
    "AND BSD-3-Clause AND BSL-1.0 AND MIT"
)

LICENSE_IDS = (
    "MIT",
    "Apache-2.0",
    "ISC",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "BSL-1.0",
    "0BSD",
    "CC0-1.0",
    "Zlib",
    "Python-2.0",
    "Unlicense",
    "MIT-0",
    "PSF-2.0",
    "MPL-2.0",
    "MPL-1.1",
    "GPL-2.0-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0-or-later",
    "CC-BY-4.0",
    "MIT-CMU",
    "HPND",
    "GPL-3.0-only",
    "AGPL-3.0-only",
)

VERSION = "8791eda"


def synthetic_data(licenses_version: str = VERSION, exceptions_version: str = VERSION) -> lg.PolicyData:
    licenses = {
        "licenseListVersion": licenses_version,
        "licenses": [{"licenseId": lid} for lid in LICENSE_IDS],
    }
    exceptions = {
        "licenseListVersion": exceptions_version,
        "exceptions": [
            {"licenseExceptionId": "LLVM-exception"},
            {"licenseExceptionId": "Bison-exception-2.2"},
        ],
    }
    return lg.load_policy_data(licenses, exceptions)


def mit_row(name: str = "pkg-mit", notice_status: str | None = "notice-file-present") -> dict:
    return {"metadata_kind": "expression", "text": "MIT", "name": name, "notice_status": notice_status}


def apache_row(
    name: str = "pkg-apache",
    notice_status: str | None = "notice-file-present",
    text: str = "Apache-2.0",
) -> dict:
    return {
        "metadata_kind": "expression",
        "text": text,
        "name": name,
        "notice_status": notice_status,
    }


def clean_contract(**overrides) -> dict:
    contract = {
        "role": "published-image",
        "extras": ["server", "ingestion"],
        "closure": [mit_row("a"), apache_row("b")],
        "expected_package_count": 2,
        "extra_package_counts": {"server": 1, "ingestion": 1},
    }
    contract.update(overrides)
    return contract


# Expression evaluation needs the SPDX lists; inject synthetic pinned data
# for the whole suite. The loader itself is exercised in LoadDataTests.
lg.set_policy_data(synthetic_data())


class LoadDataTests(unittest.TestCase):
    def test_versions_are_asserted_equal(self) -> None:
        # L5 / H5: the two lists must be pinned to one licenseListVersion.
        with self.assertRaises(lg.GateInputError) as ctx:
            synthetic_data(exceptions_version="deadbee")
        self.assertEqual(ctx.exception.reason, "spdx-version-mismatch")

    def test_missing_version_key_is_a_structured_error(self) -> None:
        licenses = {"licenses": [{"licenseId": "MIT"}]}
        exceptions = {"licenseListVersion": VERSION, "exceptions": []}
        with self.assertRaises(lg.GateInputError) as ctx:
            lg.load_policy_data(licenses, exceptions)
        self.assertEqual(ctx.exception.reason, "spdx-data-invalid")

    def test_malformed_list_shape_is_a_structured_error(self) -> None:
        licenses = {"licenseListVersion": VERSION, "licenses": "nope"}
        exceptions = {"licenseListVersion": VERSION, "exceptions": []}
        with self.assertRaises(lg.GateInputError) as ctx:
            lg.load_policy_data(licenses, exceptions)
        self.assertEqual(ctx.exception.reason, "spdx-data-invalid")

    def test_evaluation_without_data_fails_closed(self) -> None:
        lg.set_policy_data(None)
        try:
            with self.assertRaises(lg.GateInputError) as ctx:
                lg.evaluate_expression("MIT")
            self.assertEqual(ctx.exception.reason, "policy-data-not-loaded")
        finally:
            lg.set_policy_data(synthetic_data())


class AliasTests(unittest.TestCase):
    """L1 / E13: the recorded policy allows two exact phrases, case included."""

    def test_exact_phrases_with_surrounding_whitespace_are_allowed(self) -> None:
        for phrase in ("Apache 2.0", "Apache License 2.0", "  Apache License 2.0  "):
            decision = lg.evaluate_metadata({"metadata_kind": "exact-alias", "text": phrase})
            self.assertTrue(decision.accepted, phrase)
            self.assertEqual(decision.reason, "exact-alias")
            self.assertEqual(decision.normalized, "Apache-2.0")

    def test_case_widening_is_rejected(self) -> None:
        # E13: "APACHE 2.0" must not silently become an allowance.
        for phrase in ("APACHE 2.0", "apache 2.0", "Apache  2.0", "Apache 2.0 License", "apache-2.0"):
            decision = lg.evaluate_metadata({"metadata_kind": "exact-alias", "text": phrase})
            self.assertFalse(decision.accepted, phrase)
            self.assertEqual(decision.reason, "not-an-alias", phrase)

    def test_expression_path_never_accepts_the_phrase(self) -> None:
        self.assertFalse(lg.evaluate_expression("Apache 2.0").accepted)


class ConjunctionReasonTests(unittest.TestCase):
    """L4 / E20: the first offending part's reason is carried, not hidden."""

    def test_and_with_a_not_approved_id_reports_that_id(self) -> None:
        decision = lg.evaluate_expression("MIT AND CC-BY-4.0")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "not-approved")
        self.assertIn("CC-BY-4.0", decision.ids)

    def test_or_still_reports_or_not_elected(self) -> None:
        decision = lg.evaluate_expression("(MPL-2.0 OR Apache-2.0)")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "or-not-elected")

    def test_proprietary_ref_in_conjunction_is_still_custom(self) -> None:
        decision = lg.evaluate_expression("Apache-2.0 AND LicenseRef-NVIDIA-Proprietary")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "custom")


class NoticeDataTests(unittest.TestCase):
    """L2: the notice-required id set is explicit data, behaviour unchanged."""

    def test_notice_required_is_explicit_data(self) -> None:
        self.assertEqual(lg.NOTICE_REQUIRED, {"Apache-2.0"})

    def test_mit_unknown_notice_is_not_applicable_and_does_not_block(self) -> None:
        # E19: this is recorded policy behaviour, not a gap.
        notice = lg.notice_gate(lg.evaluate_expression("MIT"), "unknown")
        self.assertEqual(notice.status, "not-applicable")
        self.assertFalse(notice.blocks)

    def test_apache_unknown_notice_blocks(self) -> None:
        notice = lg.notice_gate(lg.evaluate_expression("Apache-2.0"), "unknown")
        self.assertTrue(notice.blocks)

    def _valid_entry(self, kind: str = "verified-absence") -> dict:
        return {
            "name": "pkg",
            "version": "1.0.0",
            "ecosystem": "pypi",
            "kind": kind,
            "artifact_sha256": "a" * 64,
            "digest_verified": True,
            "member_count": 5,
            "names_digest": "b" * 64,
            "source_file": "pkg/dist-info/LICENSE" if kind != "verified-absence" else None,
            "source_file_sha256": "c" * 64 if kind != "verified-absence" else None,
            "text_sha256": "d" * 64 if kind != "verified-absence" else None,
        }

    def test_valid_entry_evidences_an_unknown_row(self) -> None:
        decision = lg.evaluate_expression("Apache-2.0")
        notice = lg.notice_gate(decision, "unknown", self._valid_entry("attribution-license"))
        self.assertEqual(notice.status, "evidenced")
        self.assertFalse(notice.blocks)

    def test_verified_absence_entry_evidences_a_gap_row(self) -> None:
        decision = lg.evaluate_expression("Apache-2.0")
        notice = lg.notice_gate(decision, "licence-file-present-no-notice", self._valid_entry())
        self.assertEqual(notice.status, "evidenced")
        self.assertFalse(notice.blocks)

    def test_invalid_entries_never_evidence(self) -> None:
        decision = lg.evaluate_expression("Apache-2.0")
        for broken in (
            None,
            {},
            self._valid_entry() | {"kind": "attribution-license"},
            self._valid_entry() | {"digest_verified": False},
            self._valid_entry() | {"artifact_sha256": "abc"},
            self._valid_entry() | {"member_count": 0},
            self._valid_entry() | {"names_digest": None},
            self._valid_entry("notice-file") | {"source_file_sha256": None},
            self._valid_entry("attribution-license") | {"text_sha256": "z" * 64},
        ):
            notice = lg.notice_gate(decision, "unknown", broken)
            self.assertTrue(notice.blocks, f"entry {broken!r} must not evidence")
            if broken is not None:
                self.assertNotEqual(notice.status, "evidenced")

    def test_index_notices_shapes(self) -> None:
        with self.assertRaises(lg.GateInputError):
            lg.index_notices([])
        with self.assertRaises(lg.GateInputError):
            lg.index_notices({"entries": [42]})
        index = lg.index_notices({"entries": [self._valid_entry() | {"name": "Pkg", "version": "1.0.0"}]})
        self.assertIn(("pkg", "1.0.0"), index)


class ImageCoverageTests(unittest.TestCase):
    """H1 / E7 / E8: coverage must be proven, not assumed."""

    def test_empty_closure_is_rejected(self) -> None:
        result = lg.image_gate({"role": "published-image", "extras": ["server"], "closure": []})
        self.assertFalse(result.expression_contract_accepted)
        reasons = {item["reason"] for item in result.findings}
        self.assertIn("missing-closure", reasons)
        self.assertIn("coverage-unproven", reasons)

    def test_absent_extras_are_rejected(self) -> None:
        # E7 probe: image_gate({"role": "published-image"}) must not pass.
        result = lg.image_gate({"role": "published-image"})
        self.assertFalse(result.expression_contract_accepted)
        self.assertTrue(result.published_image_failed)
        reasons = {item["reason"] for item in result.findings}
        self.assertIn("missing-extras", reasons)
        self.assertIn("missing-closure", reasons)

    def test_declared_extra_without_closure_is_rejected(self) -> None:
        # E8 probe: extras declared, closure withheld - fail open is banned.
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["web-search"],
                "closure": [],
            }
        )
        self.assertFalse(result.expression_contract_accepted)

    def test_unproven_expected_count_is_a_finding(self) -> None:
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server"],
                "closure": [mit_row()],
            }
        )
        reasons = {item["reason"] for item in result.findings}
        self.assertIn("coverage-unproven", reasons)

    def test_shortfall_against_expected_count_is_a_finding(self) -> None:
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server", "ingestion"],
                "closure": [mit_row("a")],
                "expected_package_count": 40,
                "extra_package_counts": {"server": 20, "ingestion": 20},
            }
        )
        reasons = {item["reason"] for item in result.findings}
        self.assertIn("coverage-shortfall", reasons)

    def test_extra_without_mapped_packages_is_a_finding(self) -> None:
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server", "azure"],
                "closure": [mit_row("a")],
                "expected_package_count": 1,
                "extra_package_counts": {"server": 1, "azure": 0},
            }
        )
        reasons = {item["reason"] for item in result.findings}
        self.assertIn("unmapped-extra", reasons)
        azure = [item for item in result.findings if item["reason"] == "unmapped-extra"]
        self.assertEqual(azure[0]["extra"], "azure")

    def test_proven_full_coverage_with_clean_rows_passes_expression_contract(self) -> None:
        result = lg.image_gate(clean_contract())
        self.assertTrue(result.expression_contract_accepted)
        self.assertEqual(result.findings, [])

    def test_closure_row_that_is_a_string_is_a_structured_finding(self) -> None:
        # E14: a bare string must not raise AttributeError.
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server"],
                "closure": ["tld"],
                "expected_package_count": 1,
                "extra_package_counts": {"server": 1},
            }
        )
        self.assertFalse(result.expression_contract_accepted)
        self.assertIn("inventory-invalid", [item["reason"] for item in result.findings])

    def test_forbidden_extras_still_fail(self) -> None:
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["rerank", "all"],
                "closure": [],
            }
        )
        self.assertFalse(result.expression_contract_accepted)
        forbidden = [item for item in result.findings if item["reason"] == "forbidden-extra"]
        self.assertEqual(forbidden[0]["extras"], ["all", "rerank"])

    def test_unknown_role_fails_closed(self) -> None:
        result = lg.image_gate({"role": "mystery"})
        self.assertFalse(result.expression_contract_accepted)
        self.assertTrue(result.published_image_failed)
        self.assertEqual(result.reason, "unknown-role")


class ImageNoticeCompositionTests(unittest.TestCase):
    """H2 / E9: the image's own aggregate notice decides, not the caller's."""

    def test_aggregate_notice_is_computed_from_closure_rows(self) -> None:
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server"],
                "closure": [mit_row("a"), apache_row("b", notice_status="unknown")],
                "expected_package_count": 2,
                "extra_package_counts": {"server": 2},
            }
        )
        self.assertIsInstance(result.notice_gate, lg.Notice)
        self.assertTrue(result.notice_gate.blocks)

    def test_all_notices_evidenced_aggregates_clean(self) -> None:
        result = lg.image_gate(clean_contract())
        self.assertIsInstance(result.notice_gate, lg.Notice)
        self.assertFalse(result.notice_gate.blocks)

    def test_no_notice_required_aggregates_not_applicable(self) -> None:
        # H2: MIT now requires closure notice evidence; a licence with no
        # reproduction duty (0BSD) is the genuine not-applicable case, even
        # with an unknown notice status.
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server"],
                "closure": [
                    {"metadata_kind": "expression", "text": "0BSD", "name": "a", "notice_status": "unknown"}
                ],
                "expected_package_count": 1,
                "extra_package_counts": {"server": 1},
            }
        )
        self.assertEqual(result.notice_gate.status, "not-applicable")
        self.assertFalse(result.notice_gate.blocks)

    def test_empty_closure_has_no_notice_evidence(self) -> None:
        result = lg.image_gate({"role": "published-image", "extras": ["server"], "closure": []})
        self.assertIsNone(result.notice_gate)


class ReleaseGateCompositionTests(unittest.TestCase):
    """H2 / E9 / M4: release_gate is driven by the image's own evidence."""

    def test_caller_supplied_notice_is_refused_for_images(self) -> None:
        result = lg.image_gate(clean_contract())
        with self.assertRaises(lg.GateInputError) as ctx:
            lg.release_gate(result, lg.Notice("evidenced", False))
        self.assertEqual(ctx.exception.reason, "image-notice-not-caller-supplied")

    def test_clean_image_with_proven_coverage_and_notices_passes(self) -> None:
        acceptance = lg.release_gate(lg.image_gate(clean_contract()))
        self.assertTrue(acceptance.accepted)
        self.assertEqual(acceptance.reason, "pass")

    def test_image_with_unknown_apache_notice_does_not_pass(self) -> None:
        # E9: an unrelated MIT notice must not launder an Apache row.
        contract = clean_contract()
        contract["closure"] = [mit_row("a"), apache_row("b", notice_status="unknown")]
        contract["extras"] = ["server"]
        contract["expected_package_count"] = 2
        contract["extra_package_counts"] = {"server": 2}
        acceptance = lg.release_gate(lg.image_gate(contract))
        self.assertFalse(acceptance.accepted)
        self.assertEqual(acceptance.reason, "notice-evidence")

    def test_image_without_closure_never_passes(self) -> None:
        result = lg.image_gate({"role": "published-image", "extras": ["server"], "closure": []})
        acceptance = lg.release_gate(result)
        self.assertFalse(acceptance.accepted)

    def test_runner_download_is_never_a_release_acceptance(self) -> None:
        result = lg.image_gate({"role": "runner-download", "extras": ["all"], "closure": []})
        acceptance = lg.release_gate(result)
        self.assertFalse(acceptance.accepted)
        self.assertEqual(acceptance.reason, "runner-download-not-release")

    def test_row_acceptance_needs_notice_evaluated(self) -> None:
        decision = lg.evaluate_expression("MIT")
        with self.assertRaises(lg.GateInputError):
            lg.release_gate(decision, "not-a-notice")
        self.assertFalse(lg.release_gate(decision, None).accepted)
        self.assertTrue(lg.release_gate(decision, lg.Notice("not-applicable", False)).accepted)

    def test_row_with_blocked_notice_does_not_pass(self) -> None:
        decision = lg.evaluate_expression("Apache-2.0")
        acceptance = lg.release_gate(decision, lg.notice_gate(decision, "unknown"))
        self.assertFalse(acceptance.accepted)
        self.assertEqual(acceptance.reason, "notice-evidence")


class ContractConsistencyTests(unittest.TestCase):
    """M2: one source of truth; list and flags may not contradict."""

    def test_flag_selecting_an_undeclared_extra_is_inconsistent(self) -> None:
        findings = lg.validate_contract_selection(
            {"extras": ["server"], "selects_web_search": True}
        )
        self.assertTrue(findings)
        self.assertIn("contract-inconsistent", findings[0]["reason"])

    def test_list_selecting_a_denied_flag_is_inconsistent(self) -> None:
        findings = lg.validate_contract_selection(
            {"extras": ["server", "web-search"], "selects_web_search": False}
        )
        self.assertTrue(findings)

    def test_consistent_contract_has_no_findings(self) -> None:
        findings = lg.validate_contract_selection(
            {"extras": ["server", "web-search"], "selects_web_search": True}
        )
        self.assertEqual(findings, [])

    def test_absent_extras_derive_from_flags_without_contradiction(self) -> None:
        findings = lg.validate_contract_selection(
            {"extras": None, "selects_all": True, "selects_rerank": True}
        )
        self.assertEqual(findings, [])
        extras = lg.derive_extras({"extras": None, "selects_all": True, "selects_rerank": True})
        self.assertEqual(extras, ["all", "rerank"])


class BindingTests(unittest.TestCase):
    """M1: the inventory is bound to the candidate SHA and the lock blob."""

    def test_missing_binding_is_reported(self) -> None:
        errors = lg.validate_inventory_binding({}, candidate_sha="c" * 40, lock_sha256="d" * 40)
        self.assertEqual(len(errors), 1)
        self.assertEqual(errors[0]["reason"], "inventory-unbound")

    def test_stale_candidate_sha_is_reported(self) -> None:
        errors = lg.validate_inventory_binding(
            {"candidate_sha": "0" * 40, "lock_sha256": "d" * 40},
            candidate_sha="c" * 40,
            lock_sha256="d" * 40,
        )
        self.assertEqual(errors[0]["reason"], "inventory-stale")

    def test_lock_mismatch_is_reported(self) -> None:
        errors = lg.validate_inventory_binding(
            {"candidate_sha": "c" * 40, "lock_sha256": "0" * 40},
            candidate_sha="c" * 40,
            lock_sha256="d" * 40,
        )
        self.assertEqual(errors[0]["reason"], "inventory-stale")

    def test_matching_binding_passes(self) -> None:
        errors = lg.validate_inventory_binding(
            {"candidate_sha": "c" * 40, "lock_sha256": "d" * 40},
            candidate_sha="c" * 40,
            lock_sha256="d" * 40,
        )
        self.assertEqual(errors, [])


class UnmodelledImageTests(unittest.TestCase):
    """M5: unmodelled is a finding, not an absence."""

    def test_discovered_image_without_contract_is_reported(self) -> None:
        missing = lg.unmodelled_images(
            discovered=["digisearch/Dockerfile", "digikey/Dockerfile"],
            contracts={"digisearch_dockerfile": {"path": "digisearch/Dockerfile"}},
        )
        self.assertEqual(missing, ["digikey/Dockerfile"])

    def test_all_modelled_gives_no_missing(self) -> None:
        missing = lg.unmodelled_images(
            discovered=["digisearch/Dockerfile"],
            contracts={"digisearch_dockerfile": {"path": "digisearch/Dockerfile"}},
        )
        self.assertEqual(missing, [])


class UvExportParserTests(unittest.TestCase):
    """H3: closure comes from a real resolution, parsed here."""

    def test_parse_basic_export(self) -> None:
        text = (
            "# This file was autogenerated by uv via uv export\n"
            "anyio==4.9.0 \\\n"
            "    --hash=sha256:abc\n"
            "pillow==11.0.0 ; python_version >= '3.9'\n"
            "psycopg-binary==3.3.4 ; implementation_name != 'pypy'\n"
            "pywin32==312 ; sys_platform == 'win32'\n"
            "-e file:./local\n"
            "tld==0.13\n"
        )
        rows = lg.parse_uv_export(text)
        self.assertEqual(
            rows,
            [
                ("anyio", "4.9.0", None),
                ("pillow", "11.0.0", "python_version >= '3.9'"),
                ("psycopg-binary", "3.3.4", "implementation_name != 'pypy'"),
                ("pywin32", "312", "sys_platform == 'win32'"),
                ("tld", "0.13", None),
            ],
        )

    def test_marker_holds_on_release_target(self) -> None:
        # provably false on linux/cpython -> excluded
        self.assertFalse(lg.marker_holds_on_release_target("sys_platform == 'win32'"))
        self.assertFalse(lg.marker_holds_on_release_target("sys_platform == 'darwin'"))
        # true or undeclared -> fail closed, row stays
        self.assertTrue(lg.marker_holds_on_release_target(None))
        self.assertTrue(lg.marker_holds_on_release_target("implementation_name != 'pypy'"))
        self.assertTrue(lg.marker_holds_on_release_target("python_version >= '3.9'"))
        self.assertTrue(lg.marker_holds_on_release_target("platform_machine == 'x86_64'"))
        self.assertTrue(lg.marker_holds_on_release_target("opaque_var == 'x'"))
        self.assertTrue(lg.marker_holds_on_release_target("total nonsense"))

    def test_marker_membership_is_list_not_substring(self) -> None:
        # PEP 508 membership: comma-separated alternatives, not substring
        self.assertTrue(lg.marker_holds_on_release_target("os_name in 'posix, nt'"))
        self.assertFalse(lg.marker_holds_on_release_target("sys_platform in 'win32, darwin'"))
        self.assertTrue(lg.marker_holds_on_release_target("sys_platform not in 'win32, darwin'"))
        self.assertFalse(lg.marker_holds_on_release_target("os_name not in 'posix, nt'"))
        # negated spelling "not X in Y" keeps the same semantics
        self.assertTrue(lg.marker_holds_on_release_target("not sys_platform in 'win32, darwin'"))
        self.assertFalse(lg.marker_holds_on_release_target("not os_name in 'posix, nt'"))

    def test_empty_export_yields_no_rows(self) -> None:
        self.assertEqual(lg.parse_uv_export("# nothing\n"), [])


class GateInputErrorTests(unittest.TestCase):
    """M3: structured errors, never raw KeyError/AttributeError exits."""

    def test_non_mapping_row_is_a_structured_error(self) -> None:
        # E12's shape: a bad inventory row must never become a raw KeyError
        # that would exit 1 (indistinguishable from a policy violation).
        inventory = {"packages": [{"name": "known", "metadata_kind": "expression", "text": "MIT"}, "bad-row"]}
        with self.assertRaises(lg.GateInputError) as ctx:
            lg.evaluate_inventory_packages(inventory)
        self.assertEqual(ctx.exception.reason, "inventory-invalid")

    def test_packages_container_must_be_a_list(self) -> None:
        with self.assertRaises(lg.GateInputError) as ctx:
            lg.evaluate_inventory_packages({"packages": {"a": "b"}})
        self.assertEqual(ctx.exception.reason, "inventory-invalid")


class EndToEndGateTests(unittest.TestCase):
    """H4: the gate function returns the 0/1/2 exit contract."""

    def _doc(self, **overrides) -> dict:
        doc = {
            "candidate_sha": "c" * 40,
            "lock_sha256": "d" * 40,
            "inventory": {
                "candidate_sha": "c" * 40,
                "lock_sha256": "d" * 40,
                "packages": [mit_row("a"), apache_row("b")],
            },
            "images": {
                "discovered": ["digisearch/Dockerfile"],
                "contracts": {
                    "digisearch_dockerfile": {
                        "release_image": True,
                        "path": "digisearch/Dockerfile",
                        "extras": ["server", "ingestion"],
                        "closure": [mit_row("a"), apache_row("b")],
                        "expected_package_count": 2,
                        "extra_package_counts": {"server": 1, "ingestion": 1},
                    }
                },
            },
        }
        doc.update(overrides)
        return doc

    def test_clean_gate_exits_zero(self) -> None:
        code, report = lg.run_gate(self._doc())
        self.assertEqual(code, 0, json.dumps(report, indent=2)[:2000])
        self.assertEqual(report["images"]["digisearch_dockerfile"]["release_acceptance"]["reason"], "pass")

    def test_rejected_package_exits_one(self) -> None:
        doc = self._doc()
        doc["inventory"]["packages"].append(
            {"metadata_kind": "expression", "text": TLD, "name": "tld"}
        )
        doc["images"]["contracts"]["digisearch_dockerfile"]["closure"].append(
            {"metadata_kind": "expression", "text": TLD, "name": "tld"}
        )
        doc["images"]["contracts"]["digisearch_dockerfile"]["expected_package_count"] = 3
        doc["images"]["contracts"]["digisearch_dockerfile"]["extra_package_counts"] = {
            "server": 2,
            "ingestion": 1,
        }
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 1)
        self.assertTrue(report["findings"])

    def test_unbound_inventory_exits_two(self) -> None:
        doc = self._doc()
        del doc["inventory"]["lock_sha256"]
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 2)
        self.assertTrue(any(e["reason"] == "inventory-unbound" for e in report["errors"]))

    def test_unmodelled_image_exits_two(self) -> None:
        doc = self._doc()
        doc["images"]["discovered"].append("digikey/Dockerfile")
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 2)
        self.assertTrue(any(e["reason"] == "unmodelled-image" for e in report["errors"]))

    def test_stale_inventory_exits_two(self) -> None:
        doc = self._doc()
        doc["inventory"]["candidate_sha"] = "0" * 40
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 2)

    def test_published_image_notice_evidence_failure_exits_one(self) -> None:
        # H4: a valid published-image contract (clean MIT inventory, valid
        # closure and counts) whose closure carries an Apache/unverifiable
        # NOTICE is not accepted; that must reach a real nonzero exit, not 0.
        doc = self._doc()
        doc["inventory"]["packages"] = [mit_row("inventory-only")]
        contract = doc["images"]["contracts"]["digisearch_dockerfile"]
        contract["closure"] = [apache_row("closure-only", "unknown")]
        contract["expected_package_count"] = 1
        contract["extra_package_counts"] = {"server": 1, "ingestion": 1}
        code, report = lg.run_gate(doc)
        acceptance = report["images"]["digisearch_dockerfile"]["release_acceptance"]
        self.assertEqual(acceptance, {"accepted": False, "reason": "notice-evidence"})
        self.assertEqual(code, 1)
        self.assertTrue(
            any(
                finding.get("reason") == "release-not-accepted"
                and finding.get("image") == "digisearch_dockerfile"
                for finding in report["findings"]
            )
        )

    def test_excluded_role_stays_unaccepted_without_a_failure(self) -> None:
        # H4: excluded is explicitly unaccepted, not a published-image failure.
        doc = {
            "candidate_sha": "c" * 40,
            "lock_sha256": "d" * 40,
            "inventory": {
                "candidate_sha": "c" * 40,
                "lock_sha256": "d" * 40,
                "packages": [mit_row("a")],
            },
            "images": {
                "discovered": ["digikey/Dockerfile"],
                "contracts": {
                    "digikey_dockerfile": {
                        "role": "excluded",
                        "path": "digikey/Dockerfile",
                        "exclusion": "scope, not a pass",
                    }
                },
            },
        }
        code, report = lg.run_gate(doc)
        acceptance = report["images"]["digikey_dockerfile"]["release_acceptance"]
        self.assertEqual(acceptance, {"accepted": False, "reason": "excluded"})
        self.assertEqual(code, 0)
        self.assertFalse(any(f.get("reason") == "release-not-accepted" for f in report["findings"]))

    def test_runner_download_role_stays_unaccepted_without_a_failure(self) -> None:
        # H4: a runner download is not a release image and is not a failure.
        doc = {
            "candidate_sha": "c" * 40,
            "lock_sha256": "d" * 40,
            "inventory": {
                "candidate_sha": "c" * 40,
                "lock_sha256": "d" * 40,
                "packages": [mit_row("a")],
            },
            "images": {
                "discovered": ["runner/Dockerfile"],
                "contracts": {
                    "runner_dockerfile": {
                        "role": "runner-download",
                        "path": "runner/Dockerfile",
                    }
                },
            },
        }
        code, report = lg.run_gate(doc)
        acceptance = report["images"]["runner_dockerfile"]["release_acceptance"]
        self.assertEqual(acceptance, {"accepted": False, "reason": "runner-download-not-release"})
        self.assertEqual(code, 0)
        self.assertFalse(any(f.get("reason") == "release-not-accepted" for f in report["findings"]))

    def test_malformed_contract_exits_two(self) -> None:
        doc = self._doc()
        doc["images"]["contracts"]["digisearch_dockerfile"] = "not-a-mapping"
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 2)
        self.assertTrue(any(e["reason"] == "inventory-invalid" for e in report["errors"]))

    def test_unknown_or_typo_role_exits_one(self) -> None:
        # H4/N7a: an unknown or typo'd role is none of "published-image",
        # "excluded" or "runner-download", so it must fail closed with a
        # finding (exit 1) and report.exit must equal the returned code.
        # This is the most dangerous baseline case (baseline exited 0).
        for role in ("mystery", "published_image"):
            with self.subTest(role=role):
                doc = self._doc()
                doc["images"]["contracts"]["digisearch_dockerfile"]["role"] = role
                code, report = lg.run_gate(doc)
                self.assertEqual(code, 1)
                self.assertEqual(report["exit"], code)
                self.assertTrue(
                    any(
                        finding.get("image") == "digisearch_dockerfile"
                        and finding.get("reason") == "release-not-accepted"
                        for finding in report["findings"]
                    ),
                    report["findings"],
                )


class ElectionTests(unittest.TestCase):
    """B1: OR-elections are data applied by the parser; the default is unchanged."""

    def test_recorded_election_selects_one_or_side(self) -> None:
        decision = lg.evaluate_expression("(MPL-2.0 OR Apache-2.0)", election="Apache-2.0")
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.reason, "or-elected")
        self.assertEqual(decision.ids, ("Apache-2.0",))

    def test_election_must_be_a_side_of_the_expression(self) -> None:
        decision = lg.evaluate_expression("(MPL-2.0 OR Apache-2.0)", election="MIT")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "election-not-in-expression")

    def test_election_on_a_non_or_fails_closed(self) -> None:
        decision = lg.evaluate_expression("MIT", election="MIT")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "election-not-an-or")

    def test_elected_side_must_itself_be_allowed(self) -> None:
        decision = lg.evaluate_expression("(MPL-2.0 OR GPL-2.0-only)", election="GPL-2.0-only")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-c-restricted")

    def test_default_or_still_requires_every_side(self) -> None:
        decision = lg.evaluate_expression("(MPL-2.0 OR Apache-2.0)")
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "or-not-elected")

    def test_dompurify_row_is_elected_through_the_data(self) -> None:
        row = {
            "metadata_kind": "expression",
            "text": "(MPL-2.0 OR Apache-2.0)",
            "name": "dompurify",
            "version": "3.4.17",
        }
        decision = lg._decision_for_row(row)
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.reason, "or-elected")
        self.assertEqual(decision.ids, ("Apache-2.0",))

    def test_election_is_version_bound(self) -> None:
        # M5: a version bump drops the election; the OR reverts to the default.
        row = {
            "metadata_kind": "expression",
            "text": "(MPL-2.0 OR Apache-2.0)",
            "name": "dompurify",
            "version": "3.4.18",
        }
        decision = lg._decision_for_row(row)
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "or-not-elected")


class TierEncodingTests(unittest.TestCase):
    """B1/M5/L3: tier acceptances are data-bound records, not licence-id allowances."""

    def _entry(self, name: str, version: str, sha: str, kind: str = "attribution-license") -> dict:
        return {
            "name": name,
            "version": version,
            "ecosystem": "pypi",
            "kind": kind,
            "artifact_sha256": sha,
            "digest_verified": True,
            "member_count": 5,
            "names_digest": "b" * 64,
            "source_file": f"{name}/LICENSE" if kind != "verified-absence" else None,
            "source_file_sha256": "c" * 64 if kind != "verified-absence" else None,
            "text_sha256": "d" * 64 if kind != "verified-absence" else None,
        }

    def _row(self, name: str, version: str, text: str) -> dict:
        return {
            "metadata_kind": "expression",
            "text": text,
            "name": name,
            "version": version,
            "notice_status": "licence-file-present-no-notice",
        }

    def test_mpl_and_lgpl_are_not_blanket_approved(self) -> None:
        # B1: the exact loophole the review forbids — approved += [MPL, LGPL].
        self.assertNotIn("MPL-2.0", lg.APPROVED)
        self.assertNotIn("MPL-1.1", lg.APPROVED)
        self.assertNotIn("LGPL-3.0-only", lg.APPROVED)
        self.assertFalse(lg.evaluate_expression("MPL-2.0").accepted)
        self.assertFalse(lg.evaluate_expression("LGPL-3.0-only").accepted)

    def test_tier_a_allowlist_is_closed_and_includes_mit_cmu_hpnd(self) -> None:
        # L3: exactly the ids in APPROVED; MIT-CMU + HPND added for pillow.
        self.assertIn("MIT-CMU", lg.APPROVED)
        self.assertIn("HPND", lg.APPROVED)
        self.assertTrue(lg.evaluate_expression("MIT-CMU").accepted)
        self.assertTrue(lg.evaluate_expression("HPND").accepted)
        self.assertEqual(lg.evaluate_expression("GPL-3.0-only").reason, "tier-c-restricted")
        self.assertEqual(lg.evaluate_expression("AGPL-3.0-only").reason, "tier-c-restricted")

    def test_tier_b_record_accepts_the_bound_artifact(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["certifi@2026.10.23"]
        row = self._row("certifi", "2026.10.23", "MPL-2.0")
        entry = self._entry("certifi", "2026.10.23", record["artifact_sha256"])
        decision = lg.resolve_tier(row, entry, [record["artifact_sha256"]])
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.reason, "tier-b-accepted")
        self.assertEqual(decision.ids, ("MPL-2.0",))

    def test_tier_b_version_bump_drops_the_record(self) -> None:
        # M5/L3: the gate fails when the bound version changes.
        record = lg.TIER_B_ACCEPTANCES["certifi@2026.10.23"]
        row = self._row("certifi", "2027.1.1", "MPL-2.0")
        entry = self._entry("certifi", "2027.1.1", record["artifact_sha256"])
        self.assertIsNone(lg.resolve_tier(row, entry, [record["artifact_sha256"]]))
        self.assertFalse(lg._decision_for_row(row).accepted)

    def test_tier_b_sha_outside_the_lock_is_stale(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["certifi@2026.10.23"]
        row = self._row("certifi", "2026.10.23", "MPL-2.0")
        entry = self._entry("certifi", "2026.10.23", record["artifact_sha256"])
        decision = lg.resolve_tier(row, entry, ["0" * 64])
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-binding-stale")

    def test_tier_b_requires_the_bound_notice_entry(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["psycopg@3.3.4"]
        row = self._row("psycopg", "3.3.4", "LGPL-3.0-only")
        decision = lg.resolve_tier(row, None, [record["artifact_sha256"]])
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-notice-missing")

    def test_tier_b_notice_sha_must_match_the_record(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["psycopg-binary@3.3.4"]
        row = self._row("psycopg-binary", "3.3.4", "LGPL-3.0-only")
        entry = self._entry("psycopg-binary", "3.3.4", "f" * 64)
        decision = lg.resolve_tier(row, entry, [record["artifact_sha256"]])
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-notice-missing")

    def test_tier_b_conditions_must_be_attested(self) -> None:
        record = dict(lg.TIER_B_ACCEPTANCES["tqdm@4.70.0"])
        record["conditions"] = dict(record["conditions"], unmodified=False)
        self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-conditions-unmet")
        record["conditions"] = dict(record["conditions"], unmodified=True, dynamic_link=False)
        self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-conditions-unmet")

    def test_tier_b_record_shape_is_validated(self) -> None:
        record = dict(lg.TIER_B_ACCEPTANCES["tqdm@4.70.0"])
        record["artifact_sha256"] = "nope"
        self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-record-invalid")
        record = dict(lg.TIER_B_ACCEPTANCES["tqdm@4.70.0"])
        record["necessity_record"] = ""
        self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-record-invalid")

    def test_interim_acceptance_is_bound_and_caveated(self) -> None:
        # L2: #239 retired the pypdfium2 interim. Shape validation still
        # requires caveat+replacement when an interim record is presented.
        self.assertEqual(lg.INTERIM_ACCEPTANCES, {})
        record = {
            "ecosystem": "pypi",
            "tier": "A-interim",
            "licence": "Apache-2.0 OR BSD-3-Clause",
            "artifact_sha256": "a" * 64,
            "necessity_record": "ci/licence-gate/evidence/pypdfium2.md",
            "conditions": {"unmodified": True, "dynamic_link": True, "notice_id": "x@1"},
            "caveat": "GPL Autoconf carve-out example",
            "replacement": "swap to pypdf",
        }
        self.assertIsNone(lg.validate_tier_record(record, "interim"))
        broken = dict(record)
        broken["caveat"] = ""
        self.assertEqual(lg.validate_tier_record(broken, "interim"), "tier-record-invalid")

    def test_not_shipped_row_passes_inventory_but_not_a_published_closure(self) -> None:
        record = lg.NOT_SHIPPED["tld@0.13.2"]
        row = self._row("tld", "0.13.2", TLD)
        entry = self._entry("tld", "0.13.2", record["artifact_sha256"])
        key = "tld@0.13.2"
        doc = {
            "candidate_sha": "c" * 40,
            "lock_sha256": "d" * 40,
            "inventory": {"candidate_sha": "c" * 40, "lock_sha256": "d" * 40, "packages": [row]},
            "notices": {"entries": [entry]},
            "lock_artifacts": {key: [record["artifact_sha256"]]},
            "images": {
                "discovered": ["x/Dockerfile"],
                "contracts": {"x": {"role": "excluded", "path": "x/Dockerfile", "exclusion": "scope"}},
            },
        }
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 0, json.dumps(report, indent=2)[:2000])
        self.assertEqual(report["counts"]["not_shipped"], 1)
        self.assertEqual(report["counts"]["expression_allowed"], 0)
        # The same row shipping in a published closure fails closed.
        doc["images"]["contracts"]["x"] = {
            "role": "published-image",
            "path": "x/Dockerfile",
            "extras": ["server"],
            "closure": [dict(row, notice_entry=entry, artifact_sha256s=[record["artifact_sha256"]])],
            "expected_package_count": 1,
            "extra_package_counts": {"server": 1},
        }
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 1)
        self.assertIn("not-shipped-in-closure", {f["reason"] for f in report["findings"]})

    def test_not_shipped_version_bump_drops_the_record(self) -> None:
        record = lg.NOT_SHIPPED["pandas@3.0.5"]
        row = {
            "metadata_kind": "prose",
            "text": "",
            "name": "pandas",
            "version": "3.1.0",
            "notice_status": "licence-file-present-no-notice",
        }
        entry = self._entry("pandas", "3.1.0", record["artifact_sha256"])
        self.assertIsNone(lg.resolve_tier(row, entry, [record["artifact_sha256"]]))


def _expression_row(name: str, version: str, text: str) -> dict:
    return {
        "metadata_kind": "expression",
        "text": text,
        "name": name,
        "version": version,
        "notice_status": "licence-file-present-no-notice",
    }


def _attribution_entry(name: str, version: str, sha: str) -> dict:
    return {
        "name": name,
        "version": version,
        "ecosystem": "pypi",
        "kind": "attribution-license",
        "artifact_sha256": sha,
        "digest_verified": True,
        "member_count": 5,
        "names_digest": "b" * 64,
        "source_file": f"{name}/LICENSE",
        "source_file_sha256": "c" * 64,
        "text_sha256": "d" * 64,
    }


def _gate_doc(row: dict, entry: dict, sha: str) -> dict:
    key = f"{row['name']}@{row['version']}"
    return {
        "candidate_sha": "c" * 40,
        "lock_sha256": "d" * 40,
        "inventory": {"candidate_sha": "c" * 40, "lock_sha256": "d" * 40, "packages": [row]},
        "notices": {"entries": [entry]},
        "lock_artifacts": {key: [sha]},
        "images": {
            "discovered": ["x/Dockerfile"],
            "contracts": {"x": {"role": "excluded", "path": "x/Dockerfile", "exclusion": "scope"}},
        },
    }


class TierLicenceBindingTests(unittest.TestCase):
    """N1: a Tier B or interim record binds the licence it was reviewed under.
    The recorded licence is a closed id chain of allowed ids (never a Tier C
    id, a LicenseRef or free text) and must equal the inventory row's
    expression. A row can never ride a record that names a different licence."""

    def tearDown(self) -> None:
        lg._injected_tier_policy = None

    def _record(self, key: str, table: dict | None = None) -> dict:
        return json.loads(json.dumps((table or lg.TIER_B_ACCEPTANCES)[key]))

    def _policy_doc(self, licence: str) -> dict:
        record = self._record("certifi@2026.10.23")
        record["licence"] = licence
        return {
            "elections": {},
            "tier_b_ids": ["LGPL-2.1-or-later", "LGPL-3.0-only", "LGPL-3.0-or-later", "MPL-1.1", "MPL-2.0"],
            "tier_b_acceptances": {"certifi@2026.10.23": record},
            "interim_acceptances": {},
            "not_shipped": {},
            "tier_c_restricted": sorted(lg.TIER_C_RESTRICTED),
            "closure_notice_required": sorted(lg.CLOSURE_NOTICE_REQUIRED),
        }

    def test_tier_b_licence_rejects_tier_c_licenseref_and_free_text(self) -> None:
        for licence in (
            "GPL-3.0-only",
            "AGPL-3.0-or-later",
            "MPL-2.0 AND GPL-2.0-only",
            "LicenseRef-Proprietary",
            "MPL-2.0 AND LicenseRef-Proprietary",
            "see the LICENSE file",
        ):
            with self.subTest(licence=licence):
                record = self._record("certifi@2026.10.23")
                record["licence"] = licence
                self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-licence-invalid")

    def test_tier_b_licence_names_a_tier_b_id_and_uses_and_only(self) -> None:
        for licence in ("MIT", "MPL-2.0 OR GPL-2.0-only", "MPL-2.0 OR MIT", "MPL-2.0 AND Unknown-Licence"):
            with self.subTest(licence=licence):
                record = self._record("certifi@2026.10.23")
                record["licence"] = licence
                self.assertEqual(lg.validate_tier_record(record, "tier-b"), "tier-licence-invalid")

    def test_valid_tier_b_licences_pass_validation(self) -> None:
        for licence in ("MPL-2.0", "LGPL-3.0-only", "MIT AND MPL-2.0"):
            with self.subTest(licence=licence):
                record = self._record("certifi@2026.10.23")
                record["licence"] = licence
                self.assertIsNone(lg.validate_tier_record(record, "tier-b"))

    def test_interim_licence_is_required_and_must_be_approved(self) -> None:
        # Synthetic interim: table is empty after #239, but validation still applies.
        record = {
            "ecosystem": "pypi",
            "tier": "A-interim",
            "licence": "Apache-2.0 OR BSD-3-Clause",
            "artifact_sha256": "a" * 64,
            "necessity_record": "ci/licence-gate/evidence/pypdfium2.md",
            "conditions": {"unmodified": True, "dynamic_link": True, "notice_id": "x@1"},
            "caveat": "example caveat",
            "replacement": "swap to pypdf",
        }
        self.assertIsNone(lg.validate_tier_record(record, "interim"))
        record["licence"] = "MPL-2.0"
        self.assertEqual(lg.validate_tier_record(record, "interim"), "tier-licence-invalid")
        del record["licence"]
        self.assertEqual(lg.validate_tier_record(record, "interim"), "tier-record-invalid")

    def test_tier_b_record_licence_must_equal_the_row_expression(self) -> None:
        # The record says MPL-2.0 but the inventory row for the same name@version says LGPL-3.0-only.
        record = self._record("psycopg@3.3.4")
        record["licence"] = "MPL-2.0"
        lg._injected_tier_policy = dataclasses.replace(
            lg.tier_policy(), tier_b={**lg.TIER_B_ACCEPTANCES, "psycopg@3.3.4": record}
        )
        row = _expression_row("psycopg", "3.3.4", "LGPL-3.0-only")
        entry = _attribution_entry("psycopg", "3.3.4", record["artifact_sha256"])
        decision = lg.resolve_tier(row, entry, [record["artifact_sha256"]])
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-licence-mismatch")

    def test_gpl_row_cannot_ride_a_tier_b_record(self) -> None:
        # The bound psycopg record is LGPL-3.0-only; a GPL row of that name@version must not match it.
        record = lg.TIER_B_ACCEPTANCES["psycopg@3.3.4"]
        row = _expression_row("psycopg", "3.3.4", "GPL-3.0-only")
        entry = _attribution_entry("psycopg", "3.3.4", record["artifact_sha256"])
        decision = lg.resolve_tier(row, entry, [record["artifact_sha256"]])
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.reason, "tier-licence-mismatch")
        # Expression-level guards: restricted and LicenseRef ids never accept.
        self.assertEqual(lg.evaluate_expression("GPL-3.0-only").reason, "tier-c-restricted")
        self.assertEqual(lg.evaluate_expression("AGPL-3.0-only").reason, "tier-c-restricted")
        self.assertFalse(lg.evaluate_expression("LicenseRef-Proprietary").accepted)

    def test_tier_b_licence_mismatch_fails_the_gate(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["certifi@2026.10.23"]
        row = _expression_row("certifi", "2026.10.23", "MPL-1.1")
        entry = _attribution_entry("certifi", "2026.10.23", record["artifact_sha256"])
        code, report = lg.run_gate(_gate_doc(row, entry, record["artifact_sha256"]))
        self.assertEqual(code, 1, json.dumps(report, indent=2)[:2000])
        self.assertIn("tier-licence-mismatch", {f.get("detail") for f in report["findings"]})

    def test_valid_tier_b_acceptance_counts_in_the_tier_b_total(self) -> None:
        record = lg.TIER_B_ACCEPTANCES["certifi@2026.10.23"]
        row = _expression_row("certifi", "2026.10.23", "MPL-2.0")
        entry = _attribution_entry("certifi", "2026.10.23", record["artifact_sha256"])
        code, report = lg.run_gate(_gate_doc(row, entry, record["artifact_sha256"]))
        self.assertEqual(code, 0, json.dumps(report, indent=2)[:2000])
        self.assertEqual(report["counts"]["tier_b_accepted"], 1)
        self.assertEqual(report["counts"]["interim_accepted"], 0)
        self.assertEqual(report["counts"]["expression_allowed"], 1)

    def test_policy_load_rejects_restricted_licenseref_and_free_text_tier_b_licences(self) -> None:
        for licence in ("GPL-3.0-only", "LicenseRef-Proprietary", "see the LICENSE file"):
            with self.subTest(licence=licence):
                with self.assertRaises(lg.GateInputError) as raised:
                    lg.load_tier_policy(self._policy_doc(licence))
                self.assertEqual(raised.exception.reason, "tier-policy-invalid")

    def test_policy_load_requires_tier_b_ids_disjoint_from_tier_c(self) -> None:
        doc = self._policy_doc("MPL-2.0")
        del doc["tier_b_ids"]
        with self.assertRaises(lg.GateInputError) as raised:
            lg.load_tier_policy(doc)
        self.assertEqual(raised.exception.reason, "tier-policy-invalid")
        doc = self._policy_doc("MPL-2.0")
        doc["tier_b_ids"] = ["GPL-3.0-only", "MPL-2.0"]
        with self.assertRaises(lg.GateInputError) as raised:
            lg.load_tier_policy(doc)
        self.assertEqual(raised.exception.reason, "tier-policy-invalid")


class TierPolicyInjectionTests(unittest.TestCase):
    """B1: the committed policy file is the runtime source of truth, so the
    tier tables are read from it rather than hard-coded per row."""

    def tearDown(self) -> None:
        lg._injected_tier_policy = None

    def _policy(self) -> dict:
        return {
            "elections": {"or-pkg@1.0.0": "MIT"},
            "tier_b_ids": ["MPL-2.0"],
            "tier_b_acceptances": {
                "or-pkg@1.0.0": {
                    "ecosystem": "pypi",
                    "licence": "MPL-2.0",
                    "artifact_sha256": "a" * 64,
                    "necessity_record": "ci/licence-gate/evidence/or-pkg.md",
                    "conditions": {
                        "unmodified": True,
                        "dynamic_link": True,
                        "notice_id": "or-pkg@1.0.0",
                    },
                }
            },
            "interim_acceptances": {},
            "not_shipped": {},
            "tier_c_restricted": ["GPL-3.0-only"],
            "closure_notice_required": ["MIT"],
        }

    def _entry(self) -> dict:
        return {
            "name": "or-pkg",
            "version": "1.0.0",
            "ecosystem": "pypi",
            "kind": "attribution-license",
            "artifact_sha256": "a" * 64,
            "digest_verified": True,
            "member_count": 3,
            "names_digest": "b" * 64,
            "source_file": "sdist:or-pkg-1.0.0.tar.gz:LICENSE",
            "source_file_sha256": "c" * 64,
            "text_sha256": "d" * 64,
            "excerpt": "Copyright 2026 Someone",
        }

    def test_injected_tables_drive_the_decisions(self) -> None:
        row = {
            "metadata_kind": "expression",
            "text": "MPL-2.0",
            "name": "or-pkg",
            "version": "1.0.0",
            "notice_status": "licence-file-present-no-notice",
        }
        # Nothing binds or-pkg until the policy is injected.
        self.assertIsNone(lg.resolve_tier(row, self._entry(), ["a" * 64]))
        lg.set_tier_policy(self._policy())
        decision = lg.resolve_tier(row, self._entry(), ["a" * 64])
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.reason, "tier-b-accepted")

    def test_injected_sets_replace_the_defaults(self) -> None:
        self.assertEqual(lg.evaluate_expression("AGPL-3.0-only").reason, "tier-c-restricted")
        lg.set_tier_policy(self._policy())
        self.assertEqual(lg.evaluate_expression("AGPL-3.0-only").reason, "not-approved")
        self.assertEqual(lg.evaluate_expression("GPL-3.0-only").reason, "tier-c-restricted")
        self.assertEqual(lg.tier_policy().closure_notice, frozenset({"MIT"}))

    def test_malformed_record_is_a_structured_input_error(self) -> None:
        policy = self._policy()
        policy["tier_b_acceptances"]["or-pkg@1.0.0"]["artifact_sha256"] = "nope"
        with self.assertRaises(lg.GateInputError) as raised:
            lg.load_tier_policy(policy)
        self.assertEqual(raised.exception.reason, "tier-policy-invalid")
        policy = self._policy()
        policy["not_shipped"] = {"no-version@": {}}
        with self.assertRaises(lg.GateInputError) as raised:
            lg.load_tier_policy(policy)
        self.assertEqual(raised.exception.reason, "tier-policy-invalid")


class ClosureNoticeTests(unittest.TestCase):
    """H2: NOTICE enforcement extends to every reproduction-required id,
    scoped to the shipped closure (never the whole inventory)."""

    def _contract(self, rows: list) -> dict:
        return {
            "role": "published-image",
            "extras": ["server"],
            "closure": rows,
            "expected_package_count": len(rows),
            "extra_package_counts": {"server": len(rows)},
        }

    def _entry(self, kind: str) -> dict:
        return {
            "name": "a",
            "version": "1.0.0",
            "ecosystem": "pypi",
            "kind": kind,
            "artifact_sha256": "a" * 64,
            "digest_verified": True,
            "member_count": 5,
            "names_digest": "b" * 64,
            "source_file": "a/LICENSE" if kind != "verified-absence" else None,
            "source_file_sha256": "c" * 64 if kind != "verified-absence" else None,
            "text_sha256": "d" * 64 if kind != "verified-absence" else None,
        }

    def test_mit_with_shipped_licence_file_is_evidenced(self) -> None:
        result = lg.image_gate(self._contract([mit_row("a", notice_status="licence-file-present-no-notice")]))
        self.assertEqual(result.notice_gate.status, "evidenced")
        self.assertEqual(result.notice_findings, [])

    def test_mit_artifact_opened_no_licence_file_blocks(self) -> None:
        result = lg.image_gate(self._contract([mit_row("a", notice_status="artifact-opened-no-licence-file")]))
        self.assertTrue(result.notice_gate.blocks)
        self.assertEqual(result.notice_findings[0]["reason"], "closure-notice-evidence")
        self.assertEqual(result.notice_findings[0]["name"], "a")
        # The expression contract still passes; the failure is notice-evidence.
        self.assertTrue(result.expression_contract_accepted)
        self.assertEqual(lg.release_gate(result).reason, "notice-evidence")

    def test_mit_text_entry_evidences_an_opened_artifact(self) -> None:
        row = mit_row("a", notice_status="artifact-opened-no-licence-file")
        row["notice_entry"] = self._entry("attribution-license")
        result = lg.image_gate(self._contract([row]))
        self.assertFalse(result.notice_gate.blocks)
        self.assertEqual(result.notice_findings, [])

    def test_verified_absence_supplies_no_text_for_mit(self) -> None:
        row = mit_row("a", notice_status="artifact-opened-no-licence-file")
        row["notice_entry"] = self._entry("verified-absence")
        result = lg.image_gate(self._contract([row]))
        self.assertTrue(result.notice_gate.blocks)

    def test_apache_verified_absence_still_evidences(self) -> None:
        # Chris's 2026-11-18 ruling is preserved for Apache-2.0.
        row = apache_row("b", notice_status="licence-file-present-no-notice")
        row["notice_entry"] = self._entry("verified-absence")
        result = lg.image_gate(self._contract([row]))
        self.assertFalse(result.notice_gate.blocks)

    def test_mit_unknown_blocks_in_closure_but_not_in_inventory(self) -> None:
        # E19 stays true at inventory scope; H2 enforces in the closure.
        notice = lg.notice_gate(lg.evaluate_expression("MIT"), "unknown")
        self.assertEqual(notice.status, "not-applicable")
        self.assertFalse(notice.blocks)
        result = lg.image_gate(self._contract([mit_row("a", "unknown")]))
        self.assertTrue(result.notice_gate.blocks)
        self.assertEqual(result.notice_gate.status, "unknown")

    def test_mixed_or_needs_evidence_for_every_required_side(self) -> None:
        # chonkie-core shape: MIT OR Apache-2.0 with a verified-absence entry.
        # Apache is evidenced by the ruling; MIT still needs shipped text.
        row = {
            "metadata_kind": "expression",
            "text": "MIT OR Apache-2.0",
            "name": "a",
            "notice_status": "artifact-opened-no-licence-file",
            "notice_entry": self._entry("verified-absence"),
        }
        result = lg.image_gate(self._contract([row]))
        self.assertTrue(result.notice_gate.blocks)

    def test_closure_notice_findings_reach_exit_one_with_row_detail(self) -> None:
        doc = {
            "candidate_sha": "c" * 40,
            "lock_sha256": "d" * 40,
            "inventory": {"candidate_sha": "c" * 40, "lock_sha256": "d" * 40, "packages": [mit_row("a")]},
            "images": {
                "discovered": ["x/Dockerfile"],
                "contracts": {
                    "x": dict(
                        self._contract([mit_row("a", notice_status="artifact-opened-no-licence-file")]),
                        path="x/Dockerfile",
                    )
                },
            },
        }
        code, report = lg.run_gate(doc)
        self.assertEqual(code, 1)
        row_findings = [f for f in report["findings"] if f.get("reason") == "closure-notice-evidence"]
        self.assertEqual(len(row_findings), 1)
        self.assertEqual(row_findings[0]["name"], "a")
        self.assertEqual(report["images"]["x"]["release_acceptance"]["reason"], "notice-evidence")


class ScopedNameKeyTests(unittest.TestCase):
    """Scoped npm packages were impossible to record before #96.

    ``@img/sharp-libvips-linux-x64@1.3.4`` carries two ``@``, so the old
    ``key.count("@") == 1`` rule rejected every scoped package as malformed. That is a
    parsing bug, not a licence judgement: splitting on the last ``@`` makes the name
    ``@img/sharp-libvips-linux-x64`` and the version ``1.3.4``.
    """

    def _record(self) -> dict:
        return {
            "ecosystem": "npm",
            "class": "not-shipped",
            "tier_if_shipped": "C",
            "artifact_sha256": "a" * 64,
            "necessity_record": "ci/licence-gate/evidence/sharp.md",
            "notice_id": None,
            "rationale": "optional dependency of next; not installed in the shipped image",
        }

    def test_scoped_name_is_accepted(self) -> None:
        table = lg._tier_table(
            {"@img/sharp-libvips-linux-x64@1.3.4": self._record()},
            "not_shipped",
            "not-shipped",
            frozenset(),
            frozenset(),
        )
        self.assertEqual(list(table), ["@img/sharp-libvips-linux-x64@1.3.4"])

    def test_unscoped_name_still_parses(self) -> None:
        table = lg._tier_table(
            {"sharp@0.35.5": self._record()},
            "not_shipped",
            "not-shipped",
            frozenset(),
            frozenset(),
        )
        self.assertEqual(list(table), ["sharp@0.35.5"])

    def test_key_without_version_is_still_rejected(self) -> None:
        for key in ("sharp", "@img/sharp-libvips-linux-x64", "@img/@1.3.4"):
            with self.assertRaises(lg.GateInputError):
                lg._tier_table(
                    {key: self._record()}, "not_shipped", "not-shipped", frozenset(), frozenset()
                )


class ShippedNoticeTests(unittest.TestCase):
    """shipped_notice_findings: each evidenced closure row must appear verbatim in the shipped NOTICE (#135)."""

    ROW = {
        "name": "certifi",
        "version": "2026.10.23",
        "notice_entry": {
            "kind": "attribution-license",
            "artifact_sha256": "a" * 64,
            "text_sha256": "b" * 64,
        },
    }
    UNEVIDENCED = {"name": "bcrypt", "version": "5.0.0", "notice_entry": None}

    def _contract(self, rows=None, notice_path="digisearch/NOTICE") -> dict:
        contract = {"closure": [self.ROW] if rows is None else rows}
        if notice_path is not None:
            contract["notice_path"] = notice_path
        return contract

    def _line(self, row=None) -> str:
        return lg.notice_evidence_line(row or self.ROW)

    def test_pass_when_every_evidenced_line_is_present(self) -> None:
        notice = f"header\n  {self._line()}  \nfooter\n"
        self.assertEqual(lg.shipped_notice_findings(self._contract(), notice), [])

    def test_unevidenced_rows_owe_nothing_without_notice_path(self) -> None:
        contract = self._contract(rows=[self.UNEVIDENCED], notice_path=None)
        self.assertEqual(lg.shipped_notice_findings(contract, None), [])

    def test_missing_notice_file_is_a_finding(self) -> None:
        findings = lg.shipped_notice_findings(self._contract(), None)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["reason"], lg.SHIPPED_NOTICE_REASON)
        self.assertIn("absent at digisearch/NOTICE", findings[0]["detail"])

    def test_missing_evidence_line_is_a_finding(self) -> None:
        findings = lg.shipped_notice_findings(self._contract(), "header only\n")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["reason"], lg.SHIPPED_NOTICE_REASON)
        self.assertEqual((findings[0]["name"], findings[0]["version"]), ("certifi", "2026.10.23"))

    def test_drift_in_artifact_digest_is_a_finding(self) -> None:
        drifted = dict(self.ROW, notice_entry=dict(self.ROW["notice_entry"], artifact_sha256="c" * 64))
        findings = lg.shipped_notice_findings(self._contract(), f"{self._line(drifted)}\n")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["reason"], lg.SHIPPED_NOTICE_REASON)

    def test_drift_in_version_is_a_finding(self) -> None:
        drifted = dict(self.ROW, version="2026.10.22")
        findings = lg.shipped_notice_findings(self._contract(), f"{self._line(drifted)}\n")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["version"], "2026.10.23")

    def test_evidenced_rows_without_notice_path_is_a_finding(self) -> None:
        findings = lg.shipped_notice_findings(self._contract(notice_path=None), None)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["detail"], "evidenced rows but no notice_path declared")

    def test_absent_text_digest_renders_as_dash(self) -> None:
        verified = dict(self.ROW, notice_entry={"kind": "verified-absence", "artifact_sha256": "d" * 64})
        self.assertTrue(self._line(verified).endswith("| text_sha256=-"))
        self.assertEqual(lg.shipped_notice_findings(self._contract(rows=[verified]), f"{self._line(verified)}\n"), [])


if __name__ == "__main__":
    unittest.main()
