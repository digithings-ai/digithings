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

Findings fixed 2026-11-15 against the independent review
(release-qa-policy-review-20261115.md): H1 coverage is proven not assumed,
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


def evaluate_expression(text: str) -> Decision:
    try:
        node = _parse(text)
    except ParseError:
        return Decision(False, "not-an-expression")
    decision = _decide(node)
    ids, exceptions = _walk(node)
    return Decision(decision.accepted, decision.reason, decision.normalized, ids, exceptions)


def evaluate_metadata(record: dict) -> Decision:
    kind = record.get("metadata_kind")
    text = record.get("text") or ""
    if kind == "expression":
        return evaluate_expression(text)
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


def notice_gate(decision: Decision, notice_status: str | None, notice_entry=None) -> Notice:
    """L2: the ids that need notice evidence are explicit data.

    A row is evidenced when the inventory records a NOTICE file present in
    the artifact, or when the image notices file carries a valid sha-bound
    entry for this exact package (Chris 2026-11-18 ruling). An invalid or
    absent entry never satisfies; "unknown" stays unknown.
    """
    if not (set(decision.ids) & NOTICE_REQUIRED):
        return Notice("not-applicable", False)
    if notice_status == "notice-file-present" or valid_notice_entry(notice_entry):
        return Notice("evidenced", False)
    if notice_status == "unknown":
        return Notice("unknown", True)
    return Notice("gap", True)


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


def aggregate_image_notice(rows) -> Notice | None:
    """H2: the image's own notice evidence, aggregated over its closure.

    Rows are (decision, notice_status) or (decision, notice_status,
    notice_entry) tuples; the entry, when present, is the image notices-file
    evidence for that row. Returns None when no closure row was evaluated.
    """
    if not rows:
        return None
    required = []
    for item in rows:
        decision, status = item[0], item[1]
        entry = item[2] if len(item) > 2 else None
        if set(decision.ids) & NOTICE_REQUIRED:
            required.append(notice_gate(decision, status, entry))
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
    if package.get("metadata_kind"):
        return evaluate_metadata(package)
    return evaluate_expression(package.get("text") or "")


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
    for package in raw_closure or []:
        if not isinstance(package, dict):
            findings.append({"reason": "inventory-invalid", "detail": f"closure row {package!r} is not a mapping"})
            continue
        decision = _decision_for_row(package)
        rows.append((decision, package.get("notice_status"), package.get("notice_entry")))
        if not decision.accepted:
            findings.append(
                {
                    "reason": "closure-not-allowed",
                    "name": package.get("name"),
                    "detail": decision.reason,
                }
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


def evaluate_inventory_packages(inventory: dict, notices=None) -> list[tuple[dict, Decision, Notice]]:
    """Evaluate every inventory row. Structured error, never KeyError (M3)."""
    packages = inventory.get("packages")
    if not isinstance(packages, list):
        raise GateInputError("inventory-invalid", "inventory.packages is not a list")
    evaluated = []
    for row in packages:
        if not isinstance(row, dict):
            raise GateInputError("inventory-invalid", f"inventory row {row!r} is not a mapping")
        decision = evaluate_metadata(row)
        entry = None
        if notices is not None:
            entry = notices.get((norm(str(row.get("name"))), str(row.get("version"))))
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
    packages = evaluate_inventory_packages(inventory, notices) if isinstance(inventory, dict) else []
    for row, decision, notice in packages:
        if not decision.accepted:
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
        # H4: a published image that is not accepted must reach exit 1 even when
        # its expression contract passed (e.g. only its NOTICE evidence failed).
        # excluded/runner-download are deliberately unaccepted, never failures.
        already_failed = result.published_image_failed and bool(result.findings)
        if not acceptance.accepted and acceptance.reason not in NON_FAILURE_IMAGE_REASONS and not already_failed:
            findings.append(
                {"image": name, "reason": "release-not-accepted", "detail": acceptance.reason}
            )
    allowed = sum(1 for _, decision, _ in packages if decision.accepted)
    blocking = sum(1 for _, _, notice in packages if notice.blocks)
    report = {
        "exit": 0,
        "counts": {
            "packages": len(packages),
            "expression_allowed": allowed,
            "notice_blocking": blocking,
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
        f"errors={len(report['errors'])} findings={len(report['findings'])}"
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
