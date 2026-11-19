"""Tests for the reusable licence gate module (licence_gate.py).

Each regression is tagged with the review finding or probe it locks down
(release-qa-policy-review-20261115.md, H1-H5 / M1-M5 / L1-L6, probes E7-E20).

The module is product-ready: no absolute paths, no import-time file I/O.
SPDX data is injected as dicts (or paths) and its version is asserted.
"""

from __future__ import annotations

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
        result = lg.image_gate(
            {
                "role": "published-image",
                "extras": ["server"],
                "closure": [mit_row("a")],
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


if __name__ == "__main__":
    unittest.main()
