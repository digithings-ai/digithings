"""Run the product licence gate from a checkout.

The published closure is ``uv export --frozen`` for the extras declared on
each published-image contract, with that contract's export args. Those args
match digisearch/Dockerfile (``--no-hashes --no-emit-project``). Package
counts come from that export. Notice status is copied from the committed
inventory per name and version. A name the export contains and the inventory
does not is a missing row, not a dropped row.

``inventory.candidate_sha`` is the git blob oid of uv.lock (``git hash-object``),
not the commit SHA. ``inventory.lock_sha256`` is the sha256 of the uv.lock
bytes. This process computes both from the checkout and does not write them
back. check_candidate.py is not part of this tree.

Exit codes are the gate's: 0 clean, 1 findings, 2 cannot evaluate.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import licence_gate as lg

HERE = Path(__file__).resolve().parent


def repo_root() -> Path:
    for parent in HERE.parents:
        if (parent / "uv.lock").is_file() and (parent / "ci" / "licence-gate").is_dir():
            return parent
    raise lg.GateInputError("repo-root-missing", "uv.lock not found above ci/licence-gate")


def cannot(reason: str, detail: str = "") -> int:
    print(json.dumps({"exit": 2, "errors": [{"reason": reason, "detail": detail}]}))
    return 2


def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as error:
        raise lg.GateInputError("cannot-read-input", f"{path.name}: {error}") from error
    if not isinstance(data, dict):
        raise lg.GateInputError("invalid-input", f"{path.name} is not an object")
    return data


def assert_policy(policy: dict, data: lg.PolicyData) -> None:
    approved = policy.get("approved")
    aliases = policy.get("exact_aliases")
    notice = policy.get("notice_required")
    forbidden = policy.get("forbidden_published_extras")
    if set(approved or []) != set(lg.APPROVED):
        raise lg.GateInputError("policy-drift", "approved ids differ from licence_gate.APPROVED")
    if aliases != lg.EXACT_ALIASES:
        raise lg.GateInputError("policy-drift", "exact_aliases differ from licence_gate.EXACT_ALIASES")
    if set(notice or []) != set(lg.NOTICE_REQUIRED):
        raise lg.GateInputError("policy-drift", "notice_required differs from licence_gate.NOTICE_REQUIRED")
    if set(forbidden or []) != set(lg.FORBIDDEN_PUBLISHED_EXTRAS):
        raise lg.GateInputError("policy-drift", "forbidden extras differ from licence_gate.FORBIDDEN_PUBLISHED_EXTRAS")
    pinned = policy.get("spdx_license_list_version")
    if data.licenses_version != pinned or data.exceptions_version != pinned:
        raise lg.GateInputError(
            "policy-drift",
            f"SPDX {data.licenses_version}/{data.exceptions_version} != policy {pinned}",
        )
    counts = policy.get("exact_alias_row_counts")
    if counts != {"Apache 2.0": 11, "Apache License 2.0": 3}:
        raise lg.GateInputError("policy-drift", "recorded alias row counts changed")


def discover(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--", "*Dockerfile*"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise lg.GateInputError("image-discovery-missing", result.stderr.strip())
    return sorted(line for line in result.stdout.splitlines() if line.endswith("Dockerfile") or "Dockerfile." in line)


def lock_ids(root: Path) -> tuple[str, str]:
    lock = root / "uv.lock"
    blob = subprocess.run(
        ["git", "hash-object", "uv.lock"],
        cwd=root,
        check=False,
        capture_output=True,
        text=True,
    )
    if blob.returncode != 0 or len(blob.stdout.strip()) != 40:
        raise lg.GateInputError("binding-expected-missing", "git hash-object uv.lock failed")
    digest = hashlib.sha256(lock.read_bytes()).hexdigest()
    return blob.stdout.strip(), digest


def norm(name: str) -> str:
    return name.lower().replace("_", "-")


def export_rows(root: Path, package: str, extras: list[str], args: list[str]) -> list[tuple[str, str | None, str | None]]:
    uv = os.environ.get("LICENCE_GATE_UV") or "uv"
    command = [uv, "export", "--frozen", "--package", package, *args]
    for extra in extras:
        command.extend(["--extra", extra])
    env = os.environ.copy()
    env.setdefault("UV_OFFLINE", "1")
    env.setdefault("UV_NO_PROGRESS", "1")
    result = subprocess.run(command, cwd=root, check=False, capture_output=True, text=True, env=env)
    if result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-5:]
        raise lg.GateInputError("uv-export-failed", " ".join(tail))
    parsed = lg.parse_uv_export(result.stdout)
    # Keep counts and the closure consistent: rows whose environment marker
    # is provably false on the release target do not ship and are not
    # counted (Chris/PM 2026-11-18; the marker already lives in uv.lock).
    return [row for row in parsed if lg.marker_holds_on_release_target(row[2])]


def index_inventory(packages: list[dict]) -> dict[tuple[str, str], dict]:
    index: dict[tuple[str, str], dict] = {}
    for row in packages:
        if row.get("ecosystem") != "pypi":
            continue
        index[(norm(str(row.get("name"))), str(row.get("version")))] = row
    return index


def closure_for(parsed: list[tuple[str, str | None, str | None]], index: dict[tuple[str, str], dict]) -> list[dict]:
    rows = []
    for name, version, marker in parsed:
        # Release-image marker rule: a row whose environment marker is
        # provably false on the release target (linux/cpython) does not
        # ship in the image and is not evaluated (Chris/PM 2026-11-18).
        if not lg.marker_holds_on_release_target(marker):
            continue
        found = index.get((norm(name), str(version)))
        if found is None:
            rows.append(
                {
                    "name": name,
                    "version": version,
                    "ecosystem": "pypi",
                    "metadata_kind": "missing",
                    "text": "",
                    "notice_status": "unknown",
                }
            )
            continue
        rows.append(
            {
                "name": found.get("name"),
                "version": found.get("version"),
                "ecosystem": "pypi",
                "metadata_kind": found.get("metadata_kind"),
                "text": found.get("text") or "",
                "notice_status": found.get("notice_status"),
            }
        )
    return rows


def names_of(parsed: list[tuple[str, str | None, str | None]]) -> set[tuple[str, str | None]]:
    return {(name, version) for name, version, _ in parsed}


_EXTRA_FLAG = re.compile(r"--extra\s+([A-Za-z0-9][A-Za-z0-9_-]*)")
_BRACKET_EXTRAS = re.compile(r"\.\[([^\]]+)\]")


def dockerfile_selected_extras(text: str) -> set[str]:
    """Extras the image install lines actually select.

    Covers ``uv export --extra <name>`` and a ``.[name,name]`` install list.
    """
    selected = set(_EXTRA_FLAG.findall(text))
    for group in _BRACKET_EXTRAS.findall(text):
        for part in group.split(","):
            name = part.strip()
            if name:
                selected.add(name)
    return selected


def reject_forbidden_published_extras(text: str, path: str) -> None:
    """Published images keep the rerank and all extras out.

    cuda-bindings is accepted only while this holds. A Dockerfile that
    selects either extra is not a release image, so the gate stops before
    it resolves that closure.
    """
    forbidden = sorted(dockerfile_selected_extras(text) & lg.FORBIDDEN_PUBLISHED_EXTRAS)
    if forbidden:
        raise lg.GateInputError(
            "forbidden-published-extra",
            f"{path} selects {', '.join(forbidden)}",
        )


def fill_published(root: Path, contract: dict, index: dict[tuple[str, str], dict]) -> None:
    path = root / str(contract.get("path"))
    text = path.read_text()
    reject_forbidden_published_extras(text, str(contract.get("path") or path))
    extras = contract.get("extras")
    if not isinstance(extras, list) or not extras:
        raise lg.GateInputError("missing-extras", str(contract.get("path")))
    for extra in extras:
        if f"--extra {extra}" not in text:
            raise lg.GateInputError("contract-inconsistent", f"{path.name} has no --extra {extra}")
    args = contract.get("export_args")
    if not isinstance(args, list) or not all(isinstance(item, str) for item in args):
        raise lg.GateInputError("contract-inconsistent", "export_args missing")
    for arg in args:
        if arg not in text:
            raise lg.GateInputError("contract-inconsistent", f"{path.name} has no {arg}")
    package = contract.get("package")
    if not isinstance(package, str) or not package:
        raise lg.GateInputError("contract-inconsistent", "package missing")
    full = export_rows(root, package, extras, args)
    base = export_rows(root, package, [], args)
    base_names = names_of(base)
    counts = {}
    for extra in extras:
        alone = export_rows(root, package, [extra], args)
        counts[extra] = len(names_of(alone) - base_names)
    contract["closure"] = closure_for(full, index)
    contract["expected_package_count"] = len(full)
    contract["extra_package_counts"] = counts


def assert_runner_commands(root: Path, contracts: dict) -> None:
    workflow = (root / ".github/workflows" / "public-ci.yml").read_text()
    for name, contract in contracts.items():
        if contract.get("role") != "runner-download":
            continue
        fragments = contract.get("command_fragments")
        if not isinstance(fragments, list) or not fragments:
            raise lg.GateInputError("contract-inconsistent", f"{name} has no command_fragments")
        for fragment in fragments:
            if fragment not in workflow:
                raise lg.GateInputError("command-drift", f"{name} missing {fragment}")


def main() -> int:
    try:
        root = repo_root()
        policy = load_json(HERE / "licence-policy.json")
        # The committed lists keep licenseListVersion and the ids. The
        # personal-data scan treats every tracked JSON file as a seed payload.
        data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
        lg.set_policy_data(data)
        assert_policy(policy, data)
        inventory = load_json(HERE / "inventory.json")
        images = load_json(HERE / "images.json")
        notices = load_json(HERE / "notices.json")
        contracts = images.get("contracts")
        if not isinstance(contracts, dict):
            raise lg.GateInputError("invalid-input", "images.contracts is not an object")
        assert_runner_commands(root, contracts)
        packages = inventory.get("packages")
        if not isinstance(packages, list):
            raise lg.GateInputError("inventory-invalid", "inventory.packages is not a list")
        index = index_inventory(packages)
        # Attach the image notices-file evidence per closure row (Chris
        # 2026-11-18 ruling). The lookup is by normalized name + version; a
        # row with no entry carries None and keeps its inventory notice
        # status as the only evidence path.
        notices_index = lg.index_notices(notices)
        for contract in contracts.values():
            if contract.get("role") == "published-image":
                fill_published(root, contract, index)
                for closure_row in contract.get("closure") or []:
                    if isinstance(closure_row, dict):
                        closure_row["notice_entry"] = notices_index.get(
                            (lg.norm(str(closure_row.get("name"))), str(closure_row.get("version")))
                        )
        candidate_sha, lock_sha256 = lock_ids(root)
        document = {
            "candidate_sha": candidate_sha,
            "lock_sha256": lock_sha256,
            "inventory": inventory,
            "notices": notices,
            "images": {"discovered": discover(root), "contracts": contracts},
        }
    except lg.GateInputError as error:
        return cannot(error.reason, error.detail)
    code, report = lg.run_gate(document)
    reasons = Counter(item.get("reason") for item in report["findings"])
    tld = [
        item
        for item in report["findings"]
        if item.get("name") == "tld" and item.get("reason") == "closure-not-allowed"
    ]
    summary = {
        "exit": code,
        "counts": report["counts"],
        "errors": report["errors"],
        "finding_reasons": dict(reasons),
        "tld_closure_not_allowed": tld,
        "images": report["images"],
    }
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
