"""The review gate. Its entire contract is an exit code.

A gate that prints a score and exits 0 is decoration, and decoration is ignored.
This one returns 1 for anything unresolved, so it can be a required check.

Rules:
  - a record must exist for the current HEAD;
  - `blocker` and `high` must be dispositioned `fixed <sha>`;
  - every other finding must carry some disposition;
  - an unknown severity, a malformed record or a missing record all fail.

`wont-fix` is legitimate for a medium, low or nit finding. It is never
legitimate for a blocker or high: those are the two severities that must be
fixed before merge.

The file is copied into each repository rather than called from the kit
(decision 8), so it imports nothing outside the standard library and assumes
nothing about digidev being installed.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

RECORD = ".digidev/review.json"
# The old path lived under .agent-tmp, which several setups prune on a timer,
# so a record written there could vanish and the gate could never pass. Read it
# if it is what a repo already has; write the new path.
LEGACY_RECORD = ".agent-tmp/digidev/review.json"
SEVERITIES = ("blocker", "high", "medium", "low", "nit")
MUST_FIX = ("blocker", "high")


def head_sha(repo):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout.strip() if result.returncode == 0 else ""


def load(repo):
    path = Path(repo) / RECORD
    if not path.is_file():
        legacy = Path(repo) / LEGACY_RECORD
        if legacy.is_file():
            path = legacy
    if not path.is_file():
        return None, f"no review record at {RECORD}; run a review first"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - any parse failure is a failure
        return None, f"review record is not valid JSON: {exc}"
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        return None, "review record has no findings list"
    return data, ""


def check(repo_dir):
    """Return (exit code, one line of explanation). 0 means the gate passes."""
    data, error = load(repo_dir)
    if error:
        return 1, error

    head = head_sha(repo_dir)
    if not head:
        return 1, "cannot determine HEAD; the gate needs a git repository"
    recorded = str(data.get("head") or "")
    if recorded != head:
        return 1, f"review record is for {recorded or 'an unknown revision'}, HEAD is {head}"

    for finding in data["findings"]:
        if not isinstance(finding, dict):
            return 1, f"finding {finding!r} is not an object"
        ident = finding.get("id", "?")
        severity = str(finding.get("severity", "")).strip().lower()
        disposition = str(finding.get("disposition") or "").strip()

        if severity not in SEVERITIES:
            return 1, f"finding {ident} has unknown severity {severity!r}"
        if not disposition:
            return 1, f"finding {ident} ({severity}) has no disposition"
        if severity in MUST_FIX and not re.search(r"^fixed\s+[0-9a-f]{7,}", disposition or ""):
            return 1, (
                f"finding {ident} is {severity} but its disposition is {disposition!r}; "
                "blocker and high must be 'fixed <sha>'"
            )

    return 0, f"{len(data['findings'])} finding(s) resolved"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    repo = argv[0] if argv else "."
    code, message = check(repo)
    print(message, file=sys.stderr if code else sys.stdout)
    return code


if __name__ == "__main__":
    sys.exit(main())
