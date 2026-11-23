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
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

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
    except Exception as exc:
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


# ---------------------------------------------------------------------------
# Central record store (port of the private gate's identity contract).
#
# The repo-local record above answers "was this checkout reviewed?". A workspace
# with many repositories also needs "is this exact commit, in this exact
# repository, approved?" — identity first, then a record keyed by it. Every
# fact is injected: the canonical origin, the state root and whether the tree
# must match.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class GateConfig:
    canonical_origin: str
    state_root: Path
    require_tree: bool = True


def _netloc(parts):
    """Host[:port] only. Userinfo is never part of a repository identity."""
    host = parts.hostname or ""
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return host + (f":{parts.port}" if parts.port else "")


def canonical_url(url, origin):
    """Return url rewritten onto the configured origin, or "" when unusable.

    localhost, 127.0.0.1 and private LAN addresses all name the same local
    forge; userinfo and a trailing ".git" or slash are noise. A URL on another
    host is returned unchanged (normalised), so callers can still see it.
    """
    if not isinstance(url, str) or not url.strip():
        return ""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    try:
        parts.port
    except ValueError:
        return ""
    base = urlsplit(origin.strip())
    if not base.scheme or not base.hostname:
        return ""
    local = {
        "localhost",
        "127.0.0.1",
        "::1",
        base.hostname.lower(),
    }
    host = parts.hostname.lower()
    on_local = host in local or host.startswith("192.168.") or host.startswith("10.")
    path = parts.path.rstrip("/")
    if path.endswith(".git"):
        path = path[:-4]
    if not on_local:
        return urlunsplit((parts.scheme, _netloc(parts), path, "", ""))
    return urlunsplit((base.scheme, _netloc(base), path, "", ""))


def identity(repo_path, origin):
    """Canonical identity for this checkout, or ValueError when there is none."""
    result = subprocess.run(
        ["git", "-C", str(repo_path), "remote", "get-url", "origin"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode:
        raise ValueError(f"no origin remote in {repo_path}")
    canonical = canonical_url(result.stdout.strip(), origin)
    if not canonical:
        raise ValueError(f"origin is not a canonical remote: {result.stdout.strip()}")
    expected = urlsplit(canonical_url(origin, origin))
    actual = urlsplit(canonical)
    if (actual.scheme, actual.hostname, actual.port) != (
        expected.scheme,
        expected.hostname,
        expected.port,
    ):
        raise ValueError(f"origin is not on the canonical host: {result.stdout.strip()}")
    parts = urlsplit(canonical)
    if len([p for p in parts.path.split('/') if p]) != 2:
        raise ValueError(f"origin is not owner/name: {canonical}")
    return canonical


def repo_name(ident):
    return str(ident).rstrip("/").rsplit("/", 1)[-1]


def record_file(state_root, ident, sha):
    key = sha256(str(ident).encode()).hexdigest()[:20]
    return Path(state_root) / key / f"{str(sha).lower()}.json"


def check_record(record, sha, tree="", require_tree=False):
    """Validate one record against a commit. Returns (exit code, message)."""
    if not isinstance(record, dict):
        return 1, "review record is not an object"
    recorded = record.get("head")
    if not isinstance(recorded, str):
        return 1, "review record has no head"
    if recorded.lower() != str(sha).lower():
        return 1, f"review record is for {recorded or 'an unknown revision'}, head is {sha}"
    if str(record.get("verdict") or "") != "approved":
        return 1, f"verdict is {record.get('verdict')!r}, not approved"
    reviewer = record.get("reviewer")
    if not isinstance(reviewer, str) or not reviewer.strip():
        return 1, "review record has no reviewer"
    if require_tree:
        recorded_tree = record.get("tree")
        if not isinstance(recorded_tree, str) or not recorded_tree:
            return 1, "review record has no tree; a tree match is required"
        if not tree:
            return 1, "no head tree supplied; a tree match is required"
        if recorded_tree != tree:
            return 1, f"review record is for tree {recorded_tree}, head tree is {tree}"
    findings = record.get("findings")
    if not isinstance(findings, list):
        return 1, "review record has no findings list"
    for finding in findings:
        if not isinstance(finding, dict):
            return 1, f"finding {finding!r} is not an object"
        ident = finding.get("id", "?")
        raw_severity = finding.get("severity")
        if not isinstance(raw_severity, str):
            return 1, f"finding {ident} has no severity"
        severity = raw_severity.strip().lower()
        disposition = finding.get("disposition")
        if not isinstance(disposition, str):
            return 1, f"finding {ident} ({severity}) has no disposition"
        disposition = disposition.strip()
        if severity not in SEVERITIES:
            return 1, f"finding {ident} has unknown severity {severity!r}"
        if not disposition:
            return 1, f"finding {ident} ({severity}) has no disposition"
        if severity in MUST_FIX and not re.search(r"^fixed\s+[0-9a-f]{7,}", disposition):
            return 1, (
                f"finding {ident} is {severity} but its disposition is {disposition!r}; "
                "blocker and high must be 'fixed <sha>'"
            )
    return 0, f"{len(findings)} finding(s) resolved"


def check_identity(repo_path, sha, config):
    """Check the central store for this repository identity and commit."""
    try:
        ident = identity(repo_path, config.canonical_origin)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return 1, str(exc)
    path = record_file(config.state_root, ident, sha)
    if not path.is_file():
        return 1, f"no review record for {repo_name(ident)}@{sha}"
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return 1, f"review record is not valid JSON: {exc}"
    tree = ""
    if config.require_tree:
        try:
            shown = subprocess.run(
                ["git", "-C", str(repo_path), "rev-parse", f"{sha}^{{tree}}"],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return 1, f"cannot read the head tree: {exc}"
        tree = shown.stdout.strip() if shown.returncode == 0 else ""
        if not tree:
            return 1, f"cannot resolve the tree of {sha}"
    return check_record(record, sha, tree, config.require_tree)
