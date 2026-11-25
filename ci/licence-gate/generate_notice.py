"""Generate the Python-package section of each shipped NOTICE (stdlib only).

The section sits between BEGIN and END marker lines. Everything above BEGIN is
the hand-written base (for digisearch: the base-image section) and is never
read for content or rewritten. Output is deterministic: no timestamps, rows
sorted by normalized name then version.

Usage:
    python3 ci/licence-gate/generate_notice.py           # write the sections
    python3 ci/licence-gate/generate_notice.py --check   # exit 1 on drift

Exit codes: 0 clean (or written), 1 drift (--check only), 2 cannot evaluate.
Computing the closure needs `uv`, via run_licence_gate.load_document.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import licence_gate as lg
import run_licence_gate as rlg

BEGIN = "=== BEGIN GENERATED PYTHON PACKAGE NOTICES (ci/licence-gate/generate_notice.py) ==="
END = "=== END GENERATED PYTHON PACKAGE NOTICES ==="

EXIT_OK = 0
EXIT_DRIFT = 1
EXIT_CANNOT = 2


class NoticeError(Exception):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _sort_key(row: dict) -> tuple[str, str]:
    return (lg.norm(str(row.get("name"))), str(row.get("version")))


def render_block(closure: list[dict]) -> str:
    """The generated section, BEGIN and END lines included, ending in a newline.

    Pure: the same closure always renders the same bytes, with no uv needed.
    """
    rows = sorted((row for row in closure if isinstance(row, dict)), key=_sort_key)
    evidenced = [(row, lg.notice_evidence_line(row)) for row in rows]
    lines_with_evidence = [line for _, line in evidenced if line is not None]
    unevidenced = [row for row, line in evidenced if line is None]
    target = lg.RELEASE_TARGET
    body = [
        BEGIN,
        "Python packages in this image (generated from ci/licence-gate/notices.json; do not edit).",
        (
            "Scope: the closure of `uv export --frozen --package digisearch` with the image's "
            f"declared extras, for sys_platform={target['sys_platform']}, "
            f"python {target['python_version']}."
        ),
        f"Rows: {len(rows)}. With NOTICE evidence: {len(lines_with_evidence)}. "
        f"Without: {len(unevidenced)}.",
        "",
        "Evidence lines (the licence gate requires each one verbatim):",
        *lines_with_evidence,
        "",
        "Rows without NOTICE evidence (no line is required for these):",
        *[f"{row.get('name')} {row.get('version')}" for row in unevidenced],
        END,
    ]
    return "\n".join(body) + "\n"


def splice(existing: str, block: str) -> str:
    """Replace the generated section, or append it when no markers exist yet.

    Only the lines from BEGIN through END are replaced. Everything above BEGIN is
    kept byte-for-byte, so the hand-written base cannot change.
    """
    lines = existing.splitlines(keepends=True)
    begins = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == BEGIN]
    ends = [i for i, line in enumerate(lines) if line.rstrip("\r\n") == END]
    if not begins and not ends:
        base = existing if existing.endswith("\n") or not existing else existing + "\n"
        return base + ("\n" if base else "") + block
    if len(begins) != 1 or len(ends) != 1 or ends[0] < begins[0]:
        raise NoticeError("markers-malformed", "expected one BEGIN then one END marker line")
    return "".join(lines[: begins[0]]) + block + "".join(lines[ends[0] + 1 :])


def _generate(root: Path) -> list[tuple[Path, str, str]]:
    """Return (path, existing text, desired text) for each NOTICE that declares notice_path."""
    document = rlg.load_document(root)
    contracts = document["images"]["contracts"]
    targets = [
        (name, contract)
        for name, contract in sorted(contracts.items())
        if isinstance(contract, dict) and contract.get("notice_path")
    ]
    if not targets:
        raise NoticeError("no-notice-target", "no image contract declares notice_path")
    results = []
    for _, contract in targets:
        path = root / contract["notice_path"]
        try:
            existing = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise NoticeError("notice-unreadable", f"{path}: {error}") from error
        desired = splice(existing, render_block(contract.get("closure") or []))
        results.append((path, existing, desired))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if a NOTICE differs")
    args = parser.parse_args(argv)
    try:
        root = rlg.repo_root()
        results = _generate(root)
    except (NoticeError, lg.GateInputError) as error:
        reason = getattr(error, "reason", "cannot-evaluate")
        print(json.dumps({"exit": EXIT_CANNOT, "reason": reason, "detail": str(error)}), file=sys.stderr)
        return EXIT_CANNOT
    drift = False
    for path, existing, desired in results:
        if desired == existing:
            continue
        if args.check:
            drift = True
            print(f"drift: {path}", file=sys.stderr)
        else:
            path.write_bytes(desired.encode("utf-8"))
            print(f"wrote: {path}")
    if args.check:
        print("notice generator check: " + ("drift" if drift else "clean"))
        return EXIT_DRIFT if drift else EXIT_OK
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
