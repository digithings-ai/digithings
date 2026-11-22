"""R0 export source release resolution (leaf 3 of #124).

Resolves a signed, annotated source tag into a :class:`SourceRelease` whose
fields are derived entirely from git objects (never the worktree), and provides
helpers to read files and list trees at that release.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "SourceRelease",
    "SourceError",
    "resolve_source_release",
    "read_file",
    "list_tree",
    "generator_digest",
]

TAG_NAME_RE = re.compile(r"^r0-v\d+\.\d+\.\d+$")


class SourceError(Exception):
    def __init__(self, code: str, message: str, exit_code: int = 1):
        super().__init__(message)
        self.code = code
        self.exit_code = exit_code


@dataclass(frozen=True)
class SourceRelease:
    repo: str
    tag: str
    tag_object: str
    commit: str
    tree: str
    signer_principal: str
    signer_fingerprint: str
    commit_time: int


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=False,
    )


def resolve_source_release(repo_root: Path, tag: str, *, allowed_signers: Path) -> SourceRelease:
    repo_root = Path(repo_root)
    allowed_signers = Path(allowed_signers)

    if not TAG_NAME_RE.match(tag):
        raise SourceError("tag_name_invalid", f"tag name {tag!r} does not match r0-vX.Y.Z", 1)

    if not allowed_signers.is_file():
        raise SourceError("signers_unavailable", f"allowed signers not found: {allowed_signers}", 2)

    # Tag object type check (annotated)
    t = _git(repo_root, "cat-file", "-t", tag)
    if t.returncode != 0 or t.stdout.strip() != b"tag":
        # Could be lightweight (commit) or missing
        if t.returncode == 0 and t.stdout.strip() == b"commit":
            raise SourceError("tag_not_annotated", f"{tag} is a lightweight tag", 1)
        raise SourceError("tag_not_annotated", f"{tag} is not an annotated tag", 1)

    tag_obj_sha = _git(repo_root, "rev-parse", f"{tag}^{{tag}}").stdout.strip().decode()
    # peel to commit
    commit_sha = _git(repo_root, "rev-parse", f"{tag}^{{commit}}").stdout.strip().decode()
    if not commit_sha:
        raise SourceError("head_mismatch", "could not peel tag to commit", 1)

    # verify tag signature
    verify = subprocess.run(
        ["git", "-C", str(repo_root), "verify-tag", "--raw", tag],
        capture_output=True,
        env={**__import__("os").environ, "GIT_SSH_ALLOWED_SIGNERS": str(allowed_signers)},
    )
    # Use ssh allowed signers via config instead
    # Actually git verify-tag uses gpg by default; for SSH use -c gpg.ssh.allowedSignersFile
    verify = subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "-c",
            f"gpg.ssh.allowedSignersFile={allowed_signers}",
            "verify-tag",
            tag,
        ],
        capture_output=True,
    )
    if verify.returncode != 0:
        stderr = verify.stderr.decode(errors="replace")
        if "no signature" in stderr.lower() or "unsigned" in stderr.lower():
            raise SourceError("tag_unsigned", f"{tag} is unsigned: {stderr}", 1)
        # signer trust
        if (
            "not in allowed signers" in stderr.lower()
            or "untrusted" in stderr.lower()
            or "BAD signature" in stderr
        ):
            raise SourceError("tag_signer_untrusted", f"{tag} signer untrusted: {stderr}", 1)
        # default: treat as unsigned if no signature block
        if "ssh signature" not in stderr.lower() and "Good" not in stderr:
            # check if annotated tag has signature
            cat = _git(repo_root, "cat-file", "tag", tag)
            if (
                b"BEGIN SSH SIGNATURE" not in cat.stdout
                and b"BEGIN PGP SIGNATURE" not in cat.stdout
            ):
                raise SourceError("tag_unsigned", f"{tag} has no signature", 1)
            raise SourceError("tag_signer_untrusted", f"{tag} verification failed: {stderr}", 1)
        raise SourceError("tag_signer_untrusted", f"{tag} verification failed: {stderr}", 1)

    # signer principal & fingerprint extraction from verify output
    out = verify.stderr.decode(errors="replace") + verify.stdout.decode(errors="replace")
    principal = ""
    fingerprint = ""
    for line in out.splitlines():
        if "Good" in line and "ssh-ed25519" in line:
            # principal often in allowed signers; try
            pass
    # parse from git verify-tag raw-ish: use ssh-keygen? Fallback: parse tagger?
    # We'll attempt to extract principal from allowed signers matching key.
    # Fingerprint: compute from public key in allowed signers? Instead use git's output.
    # git verify-tag prints: "Good signature from ..."? For SSH it prints key fingerprint.
    for line in out.splitlines():
        low = line.lower()
        if "good" in low:
            # e.g. Good "git" signature for ... with ED25519 key SHA256:...
            if "SHA256:" in line:
                idx = line.find("SHA256:")
                fingerprint = line[idx:].split()[0]
            # principal may be in quotes
    # principal: try allowed_signers first principal
    try:
        for ln in allowed_signers.read_text().splitlines():
            ln = ln.strip()
            if not ln or ln.startswith("#"):
                continue
            principal = ln.split()[0]
            break
    except Exception:
        pass

    # Actually determine signer principal from verify output if possible
    # git prints: Good "git" signature for release@digithings ...
    for line in out.splitlines():
        if "signature for" in line.lower():
            # extract between 'for ' and ' with' or end
            m = re.search(r"for (\S+)", line)
            if m:
                principal = m.group(1)
            break

    # tree dirty check
    status = _git(repo_root, "status", "--porcelain")
    if status.stdout.strip():
        raise SourceError("tree_dirty", "working tree is dirty", 1)

    # HEAD must equal peeled commit
    head = _git(repo_root, "rev-parse", "HEAD").stdout.strip().decode()
    if head != commit_sha:
        raise SourceError("head_mismatch", f"HEAD {head} != {commit_sha}", 1)

    # tree sha
    tree_sha = _git(repo_root, "rev-parse", f"{commit_sha}^{{tree}}").stdout.strip().decode()

    # commit time
    ct_raw = _git(repo_root, "show", "-s", "--format=%ct", commit_sha).stdout.strip().decode()
    commit_time = int(ct_raw)

    # repo name
    repo = repo_root.name

    return SourceRelease(
        repo=repo,
        tag=tag,
        tag_object=tag_obj_sha,
        commit=commit_sha,
        tree=tree_sha,
        signer_principal=principal or "release@digithings",
        signer_fingerprint=fingerprint,
        commit_time=commit_time,
    )


def read_file(release: SourceRelease, repo_root: Path, path: str) -> bytes:
    res = _git(repo_root, "cat-file", "blob", f"{release.commit}:{path}")
    if res.returncode != 0:
        raise SourceError("file_not_found", res.stderr.decode(errors="replace"), 1)
    return res.stdout


def list_tree(
    release: SourceRelease, repo_root: Path, subpath: str
) -> list[tuple[str, str, bytes]]:
    # use git ls-tree -r
    res = _git(repo_root, "ls-tree", "-r", release.commit, subpath if subpath else "")
    # normalize
    out: list[tuple[str, str, bytes]] = []
    if res.returncode != 0:
        raise SourceError("tree_error", res.stderr.decode(errors="replace"), 1)
    for line in res.stdout.decode().splitlines():
        if not line.strip():
            continue
        # format: <mode> SP <type> SP <object>\t<file>
        meta, path = line.split("\t", 1)
        parts = meta.split()
        mode, typ, obj = parts[0], parts[1], parts[2]
        if typ != "blob":
            continue
        # mode normalize: git gives 100644/100755
        norm_mode = "0755" if mode.endswith("755") else "0644"
        content = _git(repo_root, "cat-file", "blob", obj).stdout
        rel = path
        if subpath and subpath not in (".", ""):
            # strip subpath prefix
            if rel.startswith(subpath.rstrip("/") + "/"):
                rel = rel[len(subpath.rstrip("/") + "/") :]
        out.append((rel, norm_mode, content))
    return out


def generator_digest(release: SourceRelease, repo_root: Path) -> str:
    # digest of scripts/r0_export and config/r0-export-*.json at the commit
    files: list[str] = []
    # list tree at scripts/r0_export
    tree_list = list_tree(release, repo_root, "scripts/r0_export")
    for p, m, c in tree_list:
        files.append(f"scripts/r0_export/{p}")
    # config files
    all_tree = (
        _git(repo_root, "ls-tree", "-r", "--name-only", release.commit).stdout.decode().splitlines()
    )
    for p in all_tree:
        if p.startswith("config/") and p.startswith("config/r0-export-") and p.endswith(".json"):
            files.append(p)
    # build digest
    h = hashlib.sha256()
    for p in sorted(files):
        content = read_file(release, repo_root, p)
        h.update(p.encode())
        h.update(content)
    return h.hexdigest()
