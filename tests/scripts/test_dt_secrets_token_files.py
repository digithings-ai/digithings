"""dt-secrets reads mapped token files by exact path (digithings #513).

The fake value in these tests must never appear on stdout or stderr.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO_ROOT / "scripts" / "dt-secrets"
_VALUE = "fixture-token-value-not-for-output"
_REVIEWER = "FORGEJO_REVIEWER_BOT_TOKEN"
_REVIEWER_REL = "forgejo-tokens/reviewer-bot.token"

pytestmark = pytest.mark.unit


def _load():
    loader = importlib.machinery.SourceFileLoader("dt_secrets_under_test", str(_SCRIPT))
    spec = importlib.util.spec_from_file_location("dt_secrets_under_test", _SCRIPT, loader=loader)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _install_fake_security(monkeypatch, tmp_path, *, vault: Path | None = None, script: str | None = None) -> Path:
    """A helper that only answers exact -s/-a lookups. Default: item missing (44)."""
    vault = vault or (tmp_path / "fake-keychain")
    vault.mkdir(exist_ok=True)
    helper = tmp_path / "fake-security"
    body = script or """#!/usr/bin/env python3
import os, sys
from pathlib import Path
vault = Path(os.environ["DT_SECRETS_FAKE_VAULT"])
args = sys.argv[1:]
if not args or args[0] != "find-generic-password":
    sys.exit(2)
service = account = None
want_value = False
for i, arg in enumerate(args):
    if arg == "-s" and i + 1 < len(args):
        service = args[i + 1]
    elif arg == "-a" and i + 1 < len(args):
        account = args[i + 1]
    elif arg == "-w":
        want_value = True
if not service or not account:
    sys.exit(2)
path = vault / f"{service}::{account}"
if not path.is_file():
    sys.exit(44)
if want_value:
    sys.stdout.write(path.read_text(encoding="utf-8"))
sys.exit(0)
"""
    helper.write_text(body, encoding="utf-8")
    helper.chmod(0o755)
    monkeypatch.setenv("DT_SECRETS_SECURITY_BIN", str(helper))
    monkeypatch.setenv("DT_SECRETS_FAKE_VAULT", str(vault))
    return vault


@pytest.fixture
def tokens(monkeypatch, tmp_path):
    home = tmp_path / "home"
    root = home / ".config" / "digithings"
    root.mkdir(parents=True)
    root.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    # Never talk to the real Keychain in tests.
    _install_fake_security(monkeypatch, tmp_path)
    return _load(), home, root


def _write(root: Path, relative: str, value: str, mode: int = 0o600) -> Path:
    path = root.joinpath(*Path(relative).parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    path.write_text(value + "\n", encoding="utf-8")
    path.chmod(mode)
    return path


def _captured(capsys) -> str:
    out = capsys.readouterr()
    return out.out + out.err


def test_present_file_returns_the_value_and_does_not_print_it(tokens, capsys):
    mod, _home, root = tokens
    _write(root, _REVIEWER_REL, _VALUE)
    assert mod.read_token(_REVIEWER) == _VALUE
    assert _VALUE not in _captured(capsys)


def test_missing_file_fails_closed_with_name_and_relative_path(tokens, capsys):
    mod, _home, _root = tokens
    assert mod.read_token(_REVIEWER) is None
    captured = _captured(capsys)
    assert f"dt-secrets: missing token {_REVIEWER} ({_REVIEWER_REL})" in captured
    assert _VALUE not in captured


def test_wrong_mode_refuses_the_file_and_does_not_print_the_value(tokens, capsys):
    mod, _home, root = tokens
    _write(root, _REVIEWER_REL, _VALUE, mode=0o644)
    assert mod.read_token(_REVIEWER) is None
    captured = _captured(capsys)
    assert "mode is not 0600" in captured
    assert _REVIEWER in captured
    assert _VALUE not in captured


def test_wrong_owner_is_refused_when_the_current_user_does_not_match(tokens, capsys, monkeypatch):
    mod, _home, root = tokens
    _write(root, _REVIEWER_REL, _VALUE)
    real = os.getuid()
    monkeypatch.setattr(mod.os, "getuid", lambda: real + 1)
    assert mod.read_token(_REVIEWER) is None
    captured = _captured(capsys)
    assert "not owned by the current user" in captured
    assert _VALUE not in captured


def test_unknown_name_is_an_error_and_does_not_guess_a_path(tokens, capsys):
    mod, _home, root = tokens
    _write(root, "forgejo-tokens/not-a-token.token", _VALUE)
    with pytest.raises(mod.TokenError, match="unknown token NOT_A_TOKEN"):
        mod.read_token("NOT_A_TOKEN")
    captured = _captured(capsys)
    assert _VALUE not in captured
    assert "not-a-token.token" not in captured


def test_symlink_out_of_the_tree_is_refused(tokens, capsys, tmp_path):
    mod, _home, root = tokens
    outside = tmp_path / "outside"
    outside.write_text(_VALUE + "\n", encoding="utf-8")
    outside.chmod(0o600)
    link = root / "forgejo-tokens"
    link.mkdir()
    (link / "reviewer-bot.token").symlink_to(outside)
    assert mod.read_token(_REVIEWER) is None
    captured = _captured(capsys)
    assert "symlink" in captured
    assert _VALUE not in captured


def test_contract_lookup_reports_an_unmapped_name_as_absent(tokens):
    mod, _home, _root = tokens
    assert mod.from_stores("SOME_UNMAPPED_SECRET", ("digithings/",), False) is None


def test_check_tokens_reports_status_by_name_and_path_only(tokens):
    mod, home, root = tokens
    _write(root, _REVIEWER_REL, _VALUE)
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "check-tokens"],
        cwd=_REPO_ROOT,
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    combined = proc.stdout + proc.stderr
    assert f"file: {_REVIEWER} ({_REVIEWER_REL})" in proc.stdout
    assert "missing: FORGEJO_RUNNERS_READ_TOKEN " in proc.stdout
    assert "missing: FORGEJO_PAPERCLIP_WEBHOOK_SECRET " in proc.stdout
    assert "missing: MISTRAL_USAGE_API_KEY (secrets/MISTRAL_USAGE_API_KEY.env)" in proc.stdout
    assert _VALUE not in combined
    assert proc.returncode == 1
    assert "find-generic-password" not in mod.TOKEN_FILES["FORGEJO_RUNNERS_READ_TOKEN"]


def test_helper_keychain_lookups_are_exact_name_only():
    text = _SCRIPT.read_text(encoding="utf-8")
    assert "dump-keychain" not in text
    assert "find-generic-password" in text
    assert "list-keychains" not in text
    # Lookups must pass both -s and -a; never a bare find.
    assert '"find-generic-password", "-s", service, "-a", account' in text


def test_mode_bits_ignore_the_file_type(tokens, capsys):
    mod, _home, root = tokens
    path = _write(root, _REVIEWER_REL, _VALUE)
    mode = path.stat().st_mode
    assert stat.S_ISREG(mode)
    assert stat.S_IMODE(mode) == 0o600
    assert mod.read_token(_REVIEWER) == _VALUE
    assert _VALUE not in _captured(capsys)


# Author identities (overlay#174 AUTHOR_TOKEN_FILES): each opens its own pull
# request through its own file, and an identity that is not mapped fails closed.
_AUTHOR_TOKEN_FILES = {
    "FORGEJO_T3_CODE_TOKEN": "forgejo-tokens/t3-code.token",
    "FORGEJO_CLAUDE_AGENT_TOKEN": "forgejo-tokens/claude-agent.token",
    "FORGEJO_CURSOR_AGENT_TOKEN": "forgejo-tokens/cursor-agent.token",
}


@pytest.mark.parametrize(("name", "relative"), sorted(_AUTHOR_TOKEN_FILES.items()))
def test_author_identity_resolves_from_its_own_token_file(tokens, capsys, name, relative):
    mod, _home, root = tokens
    assert mod.TOKEN_FILES[name] == relative
    _write(root, relative, _VALUE)
    assert mod.read_token(name) == _VALUE
    captured = _captured(capsys)
    assert _VALUE not in captured
    assert relative not in captured


def test_no_author_identity_reads_the_reviewer_bot_file(tokens):
    mod, _home, _root = tokens
    relatives = [mod.TOKEN_FILES[name] for name in _AUTHOR_TOKEN_FILES]
    assert _REVIEWER_REL not in relatives
    assert len(set(relatives)) == len(relatives)


def test_unmapped_author_identity_fails_closed_with_its_name(tokens, capsys):
    mod, _home, root = tokens
    _write(root, "forgejo-tokens/teamcity-agent.token", _VALUE)
    with pytest.raises(mod.TokenError, match="unknown token FORGEJO_TEAMCITY_AGENT_TOKEN"):
        mod.read_token("FORGEJO_TEAMCITY_AGENT_TOKEN")
    captured = _captured(capsys)
    assert _VALUE not in captured
    assert "teamcity-agent.token" not in captured
