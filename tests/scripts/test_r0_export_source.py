"""Unit tests for the signed source-release gate."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.r0_export.source import (
    SourceError,
    generator_digest,
    read_file,
    resolve_source_release,
)

pytestmark = pytest.mark.unit


def _run(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=check,
        capture_output=True,
        text=True,
    )
    return result


def _key(tmp: Path, name: str) -> Path:
    path = tmp / name
    subprocess.run(
        ["ssh-keygen", "-t", "ed25519", "-f", str(path), "-N", "", "-C", name],
        check=True,
        capture_output=True,
    )
    return path


def _signers(path: Path, principal: str, public_key: Path) -> None:
    key_type, key_data, *_rest = public_key.read_text().split()
    path.write_text(f'{principal} namespaces="git" {key_type} {key_data}\n')


def _init(repo: Path, signing_key: Path) -> None:
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    _run(repo, "config", "user.email", "release@digithings")
    _run(repo, "config", "user.name", "release")
    _run(repo, "config", "gpg.format", "ssh")
    _run(repo, "config", "user.signingkey", str(signing_key) + ".pub")
    (repo / "scripts" / "r0_export").mkdir(parents=True)
    (repo / "scripts" / "r0_export" / "inventory.py").write_text("print('inventory')\n")
    (repo / "config").mkdir()
    (repo / "config" / "r0-export-members.json").write_text("{}\n")
    _run(repo, "add", ".")
    _run(repo, "commit", "-m", "init")


def _signed(repo: Path, tag: str) -> None:
    _run(repo, "tag", "-s", "-m", tag, tag)


def test_valid_signed_tag_resolves(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _signed(repo, "r0-v1.2.3")
    release = resolve_source_release(repo, "r0-v1.2.3", allowed_signers=signers)
    assert release.tag == "r0-v1.2.3"
    assert release.tag_object == _run(repo, "rev-parse", "r0-v1.2.3^{tag}").stdout.strip()
    assert release.commit == _run(repo, "rev-parse", "r0-v1.2.3^{commit}").stdout.strip()
    assert release.tree == _run(repo, "rev-parse", "r0-v1.2.3^{tree}").stdout.strip()
    assert release.signer_principal == "release@digithings"
    assert release.signer_fingerprint.startswith("SHA256:")


def test_lightweight_tag_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _run(repo, "tag", "r0-v1.0.0")
    with pytest.raises(SourceError) as caught:
        resolve_source_release(repo, "r0-v1.0.0", allowed_signers=signers)
    assert caught.value.code == "tag_not_annotated"
    assert caught.value.exit_code == 1


def test_unsigned_annotated_tag_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _run(repo, "tag", "-a", "-m", "unsigned", "r0-v1.0.1")
    with pytest.raises(SourceError) as caught:
        resolve_source_release(repo, "r0-v1.0.1", allowed_signers=signers)
    assert caught.value.code == "tag_unsigned"
    assert caught.value.exit_code == 1


def test_signature_by_unlisted_key_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    signer = _key(tmp_path, "signer")
    other = _key(tmp_path, "other")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", other.with_suffix(".pub"))
    _init(repo, signer)
    _signed(repo, "r0-v1.0.2")
    with pytest.raises(SourceError) as caught:
        resolve_source_release(repo, "r0-v1.0.2", allowed_signers=signers)
    assert caught.value.code == "tag_signer_untrusted"
    assert caught.value.exit_code == 1


@pytest.mark.parametrize("tag", ["v1", "r0-v1.2", "release-1"])
def test_name_pattern_enforced(tmp_path: Path, tag: str) -> None:
    with pytest.raises(SourceError) as caught:
        resolve_source_release(tmp_path, tag, allowed_signers=tmp_path / "missing")
    assert caught.value.code == "tag_name_invalid"
    assert caught.value.exit_code == 1


def test_dirty_or_untracked_tree_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _signed(repo, "r0-v1.2.3")
    (repo / "notes.txt").write_text("untracked\n")
    with pytest.raises(SourceError) as caught:
        resolve_source_release(repo, "r0-v1.2.3", allowed_signers=signers)
    assert caught.value.code == "tree_dirty"
    assert caught.value.exit_code == 1


def test_head_not_peeled_commit_rejected(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _signed(repo, "r0-v1.2.3")
    (repo / "scripts" / "r0_export" / "later.py").write_text("later\n")
    _run(repo, "add", ".")
    _run(repo, "commit", "-m", "later")
    with pytest.raises(SourceError) as caught:
        resolve_source_release(repo, "r0-v1.2.3", allowed_signers=signers)
    assert caught.value.code == "head_mismatch"
    assert caught.value.exit_code == 1


def test_missing_allowed_signers_is_unavailable_exit_2(tmp_path: Path) -> None:
    with pytest.raises(SourceError) as caught:
        resolve_source_release(tmp_path, "r0-v1.2.3", allowed_signers=tmp_path / "no-such-file")
    assert caught.value.code == "signers_unavailable"
    assert caught.value.exit_code == 2


def test_read_file_uses_objects_not_worktree(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _signed(repo, "r0-v1.2.3")
    release = resolve_source_release(repo, "r0-v1.2.3", allowed_signers=signers)
    target = repo / "scripts" / "r0_export" / "inventory.py"
    target.write_text("changed in the worktree\n")
    assert read_file(release, repo, "scripts/r0_export/inventory.py") == b"print('inventory')\n"


def test_generator_digest_changes_when_generator_file_changes(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    key = _key(tmp_path, "release")
    signers = tmp_path / "allowed_signers"
    _signers(signers, "release@digithings", key.with_suffix(".pub"))
    _init(repo, key)
    _signed(repo, "r0-v1.2.3")
    first = resolve_source_release(repo, "r0-v1.2.3", allowed_signers=signers)
    same = generator_digest(first, repo)
    assert generator_digest(first, repo) == same
    (repo / "scripts" / "r0_export" / "source.py").write_text("def changed():\n    return 1\n")
    _run(repo, "add", ".")
    _run(repo, "commit", "-m", "generator")
    _signed(repo, "r0-v1.2.4")
    second = resolve_source_release(repo, "r0-v1.2.4", allowed_signers=signers)
    assert generator_digest(second, repo) != same
