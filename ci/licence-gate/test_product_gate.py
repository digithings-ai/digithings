"""Product wiring around the vendored licence gate.

The lane's private adapter tests stay out of this tree. These checks lock
the policy file to the module, the exclusion seam, the lock binding, and
the recorded tld expression.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import unittest
from pathlib import Path

import licence_gate as lg
import run_licence_gate as rlg

HERE = Path(__file__).resolve().parent
TLD = "MPL-1.1 OR GPL-2.0-only OR LGPL-2.1-or-later"
PACKAGE_KEYS = {"name", "version", "ecosystem", "metadata_kind", "text", "notice_status"}


def repo_root() -> Path:
    for parent in HERE.parents:
        if (parent / "uv.lock").is_file():
            return parent
    raise AssertionError("uv.lock not found")


class ExclusionTests(unittest.TestCase):
    def test_excluded_is_not_a_pass_and_needs_a_rationale(self) -> None:
        result = lg.image_gate(
            {"role": "excluded", "path": "digikey/Dockerfile", "exclusion": "scope, not a pass"}
        )
        self.assertEqual(result.reason, "excluded")
        self.assertFalse(result.published_image_failed)
        self.assertEqual(lg.release_gate(result).reason, "excluded")
        self.assertFalse(lg.release_gate(result).accepted)
        with self.assertRaises(lg.GateInputError) as raised:
            lg.image_gate({"role": "excluded", "path": "digikey/Dockerfile", "exclusion": "  "})
        self.assertEqual(raised.exception.reason, "exclusion-rationale-missing")


class PolicyFileTests(unittest.TestCase):
    def test_policy_file_matches_the_module_and_the_pinned_spdx_lists(self) -> None:
        policy = json.loads((HERE / "licence-policy.json").read_text())
        self.assertEqual(set(policy["approved"]), set(lg.APPROVED))
        self.assertEqual(policy["exact_aliases"], lg.EXACT_ALIASES)
        self.assertEqual(set(policy["notice_required"]), set(lg.NOTICE_REQUIRED))
        self.assertEqual(set(policy["forbidden_published_extras"]), set(lg.FORBIDDEN_PUBLISHED_EXTRAS))
        self.assertEqual(policy["exact_alias_row_counts"], {"Apache 2.0": 11, "Apache License 2.0": 3})
        # B1/H2/M5/L3: the tier encoding is data; file and module must agree.
        self.assertEqual(set(policy["closure_notice_required"]), set(lg.CLOSURE_NOTICE_REQUIRED))
        self.assertEqual(set(policy["tier_c_restricted"]), set(lg.TIER_C_RESTRICTED))
        self.assertEqual(policy["elections"], lg.ELECTIONS)
        self.assertEqual(set(policy["tier_b_ids"]), set(lg.TIER_B_IDS))
        self.assertEqual(policy["tier_b_acceptances"], lg.TIER_B_ACCEPTANCES)
        self.assertEqual(policy["interim_acceptances"], lg.INTERIM_ACCEPTANCES)
        self.assertEqual(policy["not_shipped"], lg.NOT_SHIPPED)
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        self.assertEqual(data.licenses_version, "8791eda")
        self.assertEqual(data.exceptions_version, policy["spdx_license_list_version"])

    def test_tier_records_bind_to_the_committed_notice_entries(self) -> None:
        # B1: every acceptance with a notice_id binds to a valid sha-bound
        # entry whose artifact_sha256 equals the record's.
        notices = json.loads((HERE / "notices.json").read_text())
        indexed = {(entry["name"], entry["version"]): entry for entry in notices["entries"]}
        for table in (lg.TIER_B_ACCEPTANCES, lg.INTERIM_ACCEPTANCES):
            for key, record in table.items():
                name, version = key.rsplit("@", 1)
                entry = indexed.get((name, version))
                self.assertIsNotNone(entry, f"no notice entry for {key}")
                self.assertTrue(lg.valid_notice_entry(entry), key)
                self.assertEqual(entry["artifact_sha256"], record["artifact_sha256"], key)
        for key, record in lg.NOT_SHIPPED.items():
            if not record.get("notice_id"):
                continue
            name, version = key.rsplit("@", 1)
            entry = indexed.get((name, version))
            self.assertIsNotNone(entry, f"no notice entry for {key}")
            self.assertEqual(entry["artifact_sha256"], record["artifact_sha256"], key)

    def test_tier_record_sha256s_are_pinned_in_the_lock(self) -> None:
        # M5/L3: the bound artifact must be one the lock actually pins for
        # that exact name@version; a re-lock that drops it fails here.
        artifacts = rlg.lock_artifact_hashes(repo_root())
        for table in (lg.TIER_B_ACCEPTANCES, lg.INTERIM_ACCEPTANCES, lg.NOT_SHIPPED):
            for key, record in table.items():
                if record["ecosystem"] != "pypi":
                    continue
                self.assertIn(record["artifact_sha256"], artifacts.get(key, []), key)


class NecessityEvidenceTests(unittest.TestCase):
    """M6: every disposition points at a committed, reviewable evidence file."""

    def tearDown(self) -> None:
        lg._injected_tier_policy = None

    def test_every_disposition_has_committed_evidence(self) -> None:
        root = repo_root()
        for table in (lg.TIER_B_ACCEPTANCES, lg.INTERIM_ACCEPTANCES, lg.NOT_SHIPPED):
            for key, record in table.items():
                path = record["necessity_record"]
                self.assertTrue(path.startswith("ci/licence-gate/evidence/"), f"{key} -> {path}")
                self.assertNotIn(".agent-tmp", path, key)
                self.assertTrue((root / path).is_file(), f"{key} -> {path}")

    def test_missing_evidence_path_is_a_structured_error(self) -> None:
        policy = json.loads((HERE / "licence-policy.json").read_text())
        policy["tier_b_acceptances"]["certifi@2026.10.23"]["necessity_record"] = (
            "ci/licence-gate/evidence/not-a-file.md"
        )
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        lg.set_policy_data(data)
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.assert_policy(policy, data, repo_root())
        self.assertEqual(raised.exception.reason, "necessity-record-missing")

    def test_interim_acceptance_in_a_closure_is_reported_as_pending(self) -> None:
        # L2: after #239 the interim table is empty, so a closure with no
        # interim package reports nothing pending.
        self.assertEqual(lg.INTERIM_ACCEPTANCES, {})
        contracts = {
            "img": {
                "role": "published-image",
                "closure": [{"name": "pypdf", "version": "7.1.1"}],
            },
        }
        pending = rlg.pending_replacements(contracts)
        self.assertEqual(pending, [])


class InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.inventory = json.loads((HERE / "inventory.json").read_text())

    def test_lock_binding_is_the_lock_blob_not_a_stored_commit(self) -> None:
        root = repo_root()
        blob = subprocess.run(
            ["git", "hash-object", "uv.lock"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        digest = hashlib.sha256((root / "uv.lock").read_bytes()).hexdigest()
        self.assertEqual(self.inventory["candidate_sha"], blob)
        self.assertEqual(self.inventory["lock_sha256"], digest)
        self.assertNotIn("commit", self.inventory["binding"].lower())

    def test_rows_are_the_projected_fields_and_tld_stays_an_unelected_or(self) -> None:
        text = (HERE / "inventory.json").read_text()
        self.assertNotIn("/Users/", text)
        self.assertNotIn("check_candidate", text)
        rows = self.inventory["packages"]
        self.assertGreater(len(rows), 1000)
        for row in rows:
            self.assertEqual(set(row), PACKAGE_KEYS)
        tld = [row for row in rows if row["name"] == "tld" and row["version"] == "0.13.2"]
        self.assertEqual(len(tld), 1)
        self.assertEqual(tld[0]["metadata_kind"], "expression")
        self.assertEqual(tld[0]["text"], TLD)
        self.assertNotEqual(tld[0]["notice_status"], "notice-file-present")

    def test_notices_file_entries_are_sha_bound_and_cover_the_apache_rows(self) -> None:
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        lg.set_policy_data(data)
        notices = json.loads((HERE / "notices.json").read_text())
        self.assertEqual(notices["format"], "notice-evidence-1")
        entries = notices["entries"]
        self.assertEqual(len(entries), notices["entry_count"])
        kinds = {}
        for entry in entries:
            self.assertEqual(
                set(entry),
                {
                    "name", "version", "ecosystem", "kind", "artifact_sha256",
                    "digest_verified", "member_count", "names_digest",
                    "source_file", "source_file_sha256", "text_sha256", "excerpt",
                },
            )
            self.assertIn(entry["kind"], lg.NOTICE_EVIDENCE_KINDS)
            self.assertIs(entry["digest_verified"], True)
            self.assertTrue(lg.valid_notice_entry(entry), f"invalid entry {entry['name']}@{entry['version']}")
            kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
        self.assertEqual(kinds, notices["kinds"])
        # every inventory row that needs a notice has a sha-bound entry or an
        # explicit notice-file-present status: no unexplained Apache row.
        indexed = {(e["name"].lower().replace("_", "-"), e["version"]) for e in entries}
        for row in self.inventory["packages"]:
            decision = lg.evaluate_metadata(row)
            if not (set(decision.ids) & lg.NOTICE_REQUIRED):
                continue
            key = (row["name"].lower().replace("_", "-"), row["version"])
            self.assertTrue(
                row["notice_status"] == "notice-file-present" or key in indexed,
                f"Apache row without notice evidence: {row['name']}@{row['version']}",
            )

    def test_run_gate_accepts_rows_through_notices_entries(self) -> None:
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        lg.set_policy_data(data)
        entry = {
            "name": "pkg", "version": "1.0.0", "ecosystem": "pypi",
            "kind": "attribution-license", "artifact_sha256": "a" * 64,
            "digest_verified": True, "member_count": 5, "names_digest": "b" * 64,
            "source_file": "pkg/dist-info/LICENSE", "source_file_sha256": "c" * 64,
            "text_sha256": "d" * 64, "excerpt": "Copyright 2020 Someone",
        }
        inventory = {
            "candidate_sha": "e" * 40, "lock_sha256": "f" * 64,
            "packages": [{"name": "pkg", "version": "1.0.0", "ecosystem": "pypi",
                          "metadata_kind": "expression", "text": "Apache-2.0",
                          "notice_status": "unknown"}],
        }
        doc = {"candidate_sha": "e" * 40, "lock_sha256": "f" * 64,
               "inventory": inventory, "notices": {"entries": [entry]}, "images": {"discovered": [], "contracts": {}}}
        code, report = lg.run_gate(doc)
        self.assertEqual(report["counts"]["notice_blocking"], 0)
        self.assertEqual(report["counts"]["expression_allowed"], 1)
        self.assertNotIn("notice-evidence", {f.get("reason") for f in report["findings"]})


class PublishedExtraTests(unittest.TestCase):
    """cuda-bindings stays out of the release image only while rerank and all do."""

    def test_live_digisearch_image_excludes_rerank_and_all(self) -> None:
        images = json.loads((HERE / "images.json").read_text())
        contract = images["contracts"]["digisearch"]
        self.assertEqual(contract["role"], "published-image")
        self.assertIs(contract["release_image"], True)
        self.assertFalse(set(contract["extras"]) & lg.FORBIDDEN_PUBLISHED_EXTRAS)
        self.assertIs(contract["selects_rerank"], False)
        self.assertIs(contract["selects_all"], False)
        dockerfile = (repo_root() / contract["path"]).read_text()
        selected = rlg.dockerfile_selected_extras(dockerfile)
        self.assertEqual(selected, set(contract["extras"]))
        self.assertFalse(selected & lg.FORBIDDEN_PUBLISHED_EXTRAS)
        rlg.reject_forbidden_published_extras(dockerfile, contract["path"], contract["extras"])
        rows = rlg.export_rows(
            repo_root(), contract["package"], sorted(selected), contract["export_args"]
        )
        names = {name for name, _version, _marker in rows}
        self.assertIn("pypdf", names)
        self.assertIn("certifi", names)
        self.assertIn("tqdm", names)
        # #134 landed on develop: trafilatura moved to web-extract, so the
        # published web-search selection no longer pulls courlan and tld.
        self.assertNotIn("tld", names)
        self.assertNotIn("cuda-bindings", names)
        self.assertNotIn("torch", names)
        self.assertNotIn("pandas", names)

    def test_dockerfile_that_selects_a_forbidden_extra_is_rejected(self) -> None:
        text = 'uv export --frozen --extra server --extra rerank\n-e ".[server,all]"\n'
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("all", raised.exception.detail)
        self.assertIn("rerank", raised.exception.detail)

    def test_equals_form_extra_is_rejected(self) -> None:
        text = "uv export --frozen --extra=rerank\n"
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("rerank", raised.exception.detail)

    def test_quoted_extra_is_rejected(self) -> None:
        text = 'uv pip install --system --extra "all"\n'
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("all", raised.exception.detail)

    def test_all_extras_flag_is_rejected(self) -> None:
        text = "uv export --frozen --all-extras\n"
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "unparsed-published-extra")
        self.assertIn("--all-extras", raised.exception.detail)

    def test_package_bracket_all_is_rejected(self) -> None:
        text = 'uv pip install --system "digisearch[all]"\n'
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("all", raised.exception.detail)

    def test_relative_package_bracket_rerank_is_rejected(self) -> None:
        text = "uv pip install --system -e ./digisearch[rerank]\n"
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("rerank", raised.exception.detail)

    def test_line_continued_extra_is_rejected(self) -> None:
        text = "uv export --frozen \\\n  --extra \\\n  rerank\n"
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(text, "digisearch/Dockerfile")
        self.assertEqual(raised.exception.reason, "forbidden-published-extra")
        self.assertIn("rerank", raised.exception.detail)

    def test_dockerfile_extras_that_differ_from_the_contract_are_rejected(self) -> None:
        text = (
            "uv export --frozen --extra server --extra web-extract\n"
            '-e ".[server,web-extract]"\n'
        )
        with self.assertRaises(lg.GateInputError) as raised:
            rlg.reject_forbidden_published_extras(
                text, "digisearch/Dockerfile", ["server", "ingestion"]
            )
        self.assertEqual(raised.exception.reason, "dockerfile-extras-differ")

    def test_a_comment_does_not_select_an_extra(self) -> None:
        text = "# --extra rerank\nuv export --frozen --extra server\n"
        self.assertEqual(rlg.dockerfile_selected_extras(text), {"server"})

    def test_pypdf_inventory_row_is_bsd3_expression(self) -> None:
        inventory = json.loads((HERE / "inventory.json").read_text())
        row = next(item for item in inventory["packages"] if item["name"] == "pypdf")
        self.assertEqual(row["version"], "7.1.1")
        self.assertEqual(row["metadata_kind"], "expression")
        self.assertEqual(row["text"], "BSD-3-Clause")
        self.assertEqual(row["notice_status"], "licence-file-present-no-notice")

    def test_accepted_dispositions_have_notice_entries(self) -> None:
        notices = json.loads((HERE / "notices.json").read_text())
        keys = {(entry["name"], entry["version"]) for entry in notices["entries"]}
        for key in (
            ("certifi", "2026.10.23"),
            ("tqdm", "4.70.0"),
            ("tld", "0.13.2"),
            ("pandas", "3.0.5"),
            ("caniuse-lite", "1.0.30001826"),
        ):
            self.assertIn(key, keys)
        tld = next(
            entry
            for entry in notices["entries"]
            if entry["name"] == "tld" and entry["version"] == "0.13.2"
        )
        self.assertIn("MPL-1.1", tld["excerpt"])
        # #245: cuda-bindings is Apache-2.0 since the >=13.4.1 floor (lock
        # resolves 13.5.0), so its Apache row needs sha-bound notice evidence
        # like cuda-pathfinder's. Before the floor it was proprietary
        # LicenseRef-NVIDIA and carried no entry.
        self.assertIn("cuda-bindings", {entry["name"] for entry in notices["entries"]})


class ShippedDigisearchNoticeTests(unittest.TestCase):
    """The real digisearch/NOTICE carries every evidenced closure row line (#135)."""

    def test_live_notice_carries_every_evidenced_closure_row(self) -> None:
        document = rlg.load_document(repo_root())
        contract = document["images"]["contracts"]["digisearch"]
        self.assertEqual(contract["notice_path"], "digisearch/NOTICE")
        shipped = document["shipped_notices"]["digisearch"]
        self.assertIsNotNone(shipped)
        self.assertEqual(lg.shipped_notice_findings(contract, shipped), [])
        lines = [lg.notice_evidence_line(row) for row in contract["closure"]]
        evidenced = [line for line in lines if line is not None]
        self.assertGreater(len(evidenced), 0)
        shipped_lines = {line.strip() for line in shipped.splitlines()}
        self.assertTrue(set(evidenced) <= shipped_lines)


if __name__ == "__main__":
    unittest.main()
