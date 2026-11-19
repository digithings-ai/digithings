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
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        self.assertEqual(data.licenses_version, "8791eda")
        self.assertEqual(data.exceptions_version, policy["spdx_license_list_version"])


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


if __name__ == "__main__":
    unittest.main()
