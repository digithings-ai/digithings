"""Run the product licence gate from a checkout.

The published closure is ``uv export --frozen`` for the extras the
published Dockerfile installs. Install lines are read after ``\\``
continuations are joined. Only allowlisted extras syntax is accepted, and
the parsed set must equal the contract's extras list. The contract's export
args still have to appear in that Dockerfile (``--no-hashes
--no-emit-project``). Package counts come from that export. Notice status
is copied from the committed inventory per name and version. A name the
export contains and the inventory does not is a missing row, not a dropped
row.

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
import tomllib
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


def assert_policy(policy: dict, data: lg.PolicyData, root: Path) -> None:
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
    # B1/H2/M5/L3: the tier encoding is DATA. The committed policy file is the
    # runtime source of truth: it is structurally validated and injected into
    # the gate here, so a malformed record is exit 2, never a silent edit.
    tiers = lg.set_tier_policy(policy)
    # M6: every disposition points at committed, reviewable evidence. A
    # reference into scratch (.agent-tmp) or a deleted file fails the gate.
    for table, kind in (
        (tiers.tier_b, "tier_b_acceptances"),
        (tiers.interim, "interim_acceptances"),
        (tiers.not_shipped, "not_shipped"),
    ):
        for key, record in table.items():
            record_path = root / str(record["necessity_record"])
            if not record_path.is_file():
                raise lg.GateInputError(
                    "necessity-record-missing",
                    f"{kind}[{key}] {record['necessity_record']}",
                )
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


def lock_artifact_hashes(root: Path) -> dict[str, list[str]]:
    """B1/M5/L3: every artifact sha256 the lock pins, keyed name@version.

    The tier dispositions bind to one exact artifact; this map lets the gate
    fail when the bound sha256 is no longer among the lock's artifacts for
    that name@version (a re-lock, a platform drift or a substituted wheel).
    Read-only: the lock is never rewritten.
    """
    lock = tomllib.loads((root / "uv.lock").read_text())
    artifacts: dict[str, list[str]] = {}
    for package in lock.get("package", []):
        hashes = []
        sdist = package.get("sdist") or {}
        digest = sdist.get("hash", "")
        if digest.startswith("sha256:"):
            hashes.append(digest[len("sha256:"):])
        for wheel in package.get("wheels", []):
            digest = wheel.get("hash", "")
            if digest.startswith("sha256:"):
                hashes.append(digest[len("sha256:"):])
        if hashes:
            artifacts[f"{norm(str(package.get('name')))}@{package.get('version')}"] = hashes
    return artifacts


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


def closure_for(parsed: list[tuple[str, str | None, str | None]], index: dict[tuple[str, str], dict], artifacts: dict[str, list[str]]) -> list[dict]:
    rows = []
    for name, version, marker in parsed:
        # Release-image marker rule: a row whose environment marker is
        # provably false on the release target (linux/cpython) does not
        # ship in the image and is not evaluated (Chris/PM 2026-11-18).
        if not lg.marker_holds_on_release_target(marker):
            continue
        # B1/M5: the lock's artifact hashes for this exact name@version bind
        # any tier disposition on the row to the artifacts that actually ship.
        sha256s = artifacts.get(f"{norm(name)}@{version}")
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
                    "artifact_sha256s": sha256s,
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
                "artifact_sha256s": sha256s,
            }
        )
    return rows


def names_of(parsed: list[tuple[str, str | None, str | None]]) -> set[tuple[str, str | None]]:
    return {(name, version) for name, version, _ in parsed}


_EXTRA_NAME = r"[A-Za-z0-9][A-Za-z0-9_-]*"
# Allowlisted syntax, after continuations are joined:
#   --extra NAME, --extra=NAME, and either form with single or double quotes
#   .[a,b], pkg[a], ./pkg[a] (quotes around the token are fine)
# Anything else that is extras syntax (--all-extras, --extras, a bare
# --extra, a bracket list that is not names) is rejected.
_EXTRA_OPTION = re.compile(
    rf"(?<![A-Za-z0-9])--extra(?![A-Za-z0-9])"
    rf"(?:[ \t]*=[ \t]*|[ \t]+)"
    rf"(?:(?P<q>['\"])(?P<quoted>{_EXTRA_NAME})(?P=q)|(?P<bare>{_EXTRA_NAME})(?![A-Za-z0-9_-]))"
)
_BRACKET_EXTRAS = re.compile(
    r"(?<![A-Za-z0-9_./-])"
    r"(?:\.[A-Za-z0-9_./-]*|[A-Za-z0-9][A-Za-z0-9_./-]*)"
    r"\[(?P<body>[^\]]*)\]"
)
_EXTRAS_SYNTAX = re.compile(
    r"(?<![A-Za-z0-9])--(?:all-extras|extras|extra)(?![A-Za-z0-9])"
    r"|"
    r"(?<![A-Za-z0-9_./-])(?:\.[A-Za-z0-9_./-]*|[A-Za-z0-9][A-Za-z0-9_./-]*)\["
)
_NAME_EXACT = re.compile(rf"{_EXTRA_NAME}\Z")


def _join_continuations(text: str) -> str:
    """Join a trailing backslash with the next line, as Docker does.

    A space replaces the backslash-newline so ``--extra\\`` and the name on
    the next line stay separate words.
    """
    return re.sub(r"\\\r?\n", " ", text)


def _blank(line: str, spans: list[tuple[int, int]]) -> str:
    chars = list(line)
    for start, end in spans:
        for index in range(start, end):
            chars[index] = " "
    return "".join(chars)


def _unparsed(token: str) -> lg.GateInputError:
    return lg.GateInputError("unparsed-published-extra", f"unparsed extras syntax: {token}")


def dockerfile_selected_extras(text: str) -> set[str]:
    """Extras named by allowlisted syntax on install lines.

    Comment lines are not install lines. A non-comment line that still
    contains extras syntax after the allowlisted forms are removed is an
    error: the gate does not treat an unparsed form as "no extras".
    """
    selected: set[str] = set()
    for raw in _join_continuations(text).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _EXTRAS_SYNTAX.search(line) is None:
            continue
        spans: list[tuple[int, int]] = []
        for match in _EXTRA_OPTION.finditer(line):
            if match.end() < len(line) and line[match.end()] == ",":
                raise _unparsed(match.group(0))
            selected.add(match.group("quoted") or match.group("bare"))
            spans.append(match.span())
        for match in _BRACKET_EXTRAS.finditer(_blank(line, spans)):
            parts = [part.strip() for part in match.group("body").split(",")]
            if not parts or any(_NAME_EXACT.fullmatch(part) is None for part in parts):
                raise _unparsed(match.group(0))
            selected.update(parts)
            spans.append(match.span())
        leftover = _EXTRAS_SYNTAX.search(_blank(line, spans))
        if leftover:
            raise _unparsed(leftover.group(0))
    return selected


def reject_forbidden_published_extras(
    text: str, path: str, contract_extras: list[str] | None = None
) -> set[str]:
    """Published images keep the rerank and all extras out.

    cuda-bindings is accepted only while this holds. The set returned is
    what the Dockerfile installs. When ``contract_extras`` is given, that
    set must equal the images.json list: the closure is not resolved from
    the contract alone.
    """
    selected = dockerfile_selected_extras(text)
    forbidden = sorted(selected & lg.FORBIDDEN_PUBLISHED_EXTRAS)
    if forbidden:
        raise lg.GateInputError(
            "forbidden-published-extra",
            f"{path} selects {', '.join(forbidden)}",
        )
    if contract_extras is not None:
        if not isinstance(contract_extras, list) or not all(
            isinstance(item, str) for item in contract_extras
        ):
            raise lg.GateInputError("missing-extras", path)
        expected = set(contract_extras)
        if selected != expected:
            got = ", ".join(sorted(selected)) or "(none)"
            want = ", ".join(sorted(expected)) or "(none)"
            raise lg.GateInputError(
                "dockerfile-extras-differ",
                f"{path} installs {got}; images.json lists {want}",
            )
    return selected


def fill_published(root: Path, contract: dict, index: dict[tuple[str, str], dict], artifacts: dict[str, list[str]]) -> None:
    path = root / str(contract.get("path"))
    text = path.read_text()
    declared = contract.get("extras")
    if not isinstance(declared, list) or not declared:
        raise lg.GateInputError("missing-extras", str(contract.get("path")))
    # The export uses the Dockerfile's extras. Equality with images.json is
    # required first, so a bypass that the contract does not list cannot
    # resolve a clean closure.
    extras = sorted(
        reject_forbidden_published_extras(text, str(contract.get("path") or path), declared)
    )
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
    contract["closure"] = closure_for(full, index, artifacts)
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


def pending_replacements(contracts: dict) -> list[dict]:
    """L2: interim acceptances that still ship, with their replacement plan.

    A published closure that carries an interim acceptance is green but not
    settled; the report names it so the replacement PR is visible in CI.
    """
    pending = []
    for name, contract in contracts.items():
        if not isinstance(contract, dict) or contract.get("role") != "published-image":
            continue
        for row in contract.get("closure") or []:
            if not isinstance(row, dict):
                continue
            key = f"{lg.norm(str(row.get('name')))}@{row.get('version')}"
            record = lg.tier_policy().interim.get(key)
            if record is not None:
                pending.append(
                    {"image": name, "package": key, "replacement": record["replacement"]}
                )
    return pending


def read_shipped_notice(root, notice_path):
    """Return the shipped NOTICE text, or None when the file is absent."""
    try:
        return (root / notice_path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def load_document(root) -> dict:
    policy = load_json(HERE / "licence-policy.json")
    # The committed lists keep licenseListVersion and the ids. The
    # personal-data scan treats every tracked JSON file as a seed payload.
    data = lg.load_policy_data(HERE / "spdx-licenses.json", HERE / "spdx-exceptions.json")
    lg.set_policy_data(data)
    assert_policy(policy, data, root)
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
    # B1/M5/L3: bind the tier dispositions to the lock's artifact hashes.
    artifacts = lock_artifact_hashes(root)
    # Attach the image notices-file evidence per closure row (Chris
    # 2026-11-18 ruling). The lookup is by normalized name + version; a
    # row with no entry carries None and keeps its inventory notice
    # status as the only evidence path.
    notices_index = lg.index_notices(notices)
    for contract in contracts.values():
        if contract.get("role") == "published-image":
            fill_published(root, contract, index, artifacts)
            for closure_row in contract.get("closure") or []:
                if isinstance(closure_row, dict):
                    closure_row["notice_entry"] = notices_index.get(
                        (lg.norm(str(closure_row.get("name"))), str(closure_row.get("version")))
                    )
    # The shipped NOTICE text per contract that declares notice_path. None
    # means the file is absent; the gate reports that as a finding.
    shipped_notices = {
        name: read_shipped_notice(root, contract["notice_path"])
        for name, contract in contracts.items()
        if isinstance(contract, dict) and contract.get("notice_path")
    }
    candidate_sha, lock_sha256 = lock_ids(root)
    return {
        "candidate_sha": candidate_sha,
        "lock_sha256": lock_sha256,
        "inventory": inventory,
        "notices": notices,
        "lock_artifacts": artifacts,
        "images": {"discovered": discover(root), "contracts": contracts},
        "shipped_notices": shipped_notices,
    }


def main() -> int:
    try:
        document = load_document(repo_root())
        contracts = document["images"]["contracts"]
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
        "findings": report["findings"],
        "tld_closure_not_allowed": tld,
        "pending_replacements": pending_replacements(contracts),
        "images": report["images"],
    }
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
