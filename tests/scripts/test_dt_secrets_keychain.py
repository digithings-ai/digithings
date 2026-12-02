"""dt-secrets keychain-first reads, with token files as fallback.

Fake values in these tests must never appear on stdout or stderr.
Tests never touch the real macOS Keychain.
"""

from __future__ import annotations

import importlib.machinery
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.scripts.test_dt_secrets_token_files import (
    _VALUE,
    _REVIEWER,
    _REVIEWER_REL,
    _captured,
    _install_fake_security,
    _load,
    _write,
    _SCRIPT,
    _REPO_ROOT,
)

pytestmark = pytest.mark.unit

_SERVICE = "digithings-agent.forgejo-reviewer-bot"
_ACCOUNT = "reviewer-bot"
_KC_VALUE = "fixture-keychain-value-not-for-output"


def _put(vault: Path, service: str, account: str, value: str) -> None:
    (vault / f"{service}::{account}").write_text(value + "\n", encoding="utf-8")


@pytest.fixture
def kc(monkeypatch, tmp_path):
    home = tmp_path / "home"
    root = home / ".config" / "digithings"
    root.mkdir(parents=True)
    root.chmod(0o700)
    monkeypatch.setenv("HOME", str(home))
    vault = _install_fake_security(monkeypatch, tmp_path)
    return _load(), home, root, vault


def test_keychain_hit_is_preferred_over_a_present_file(kc, capsys):
    mod, _home, root, vault = kc
    _write(root, _REVIEWER_REL, _VALUE)
    _put(vault, _SERVICE, _ACCOUNT, _KC_VALUE)
    assert mod.read_token(_REVIEWER) == _KC_VALUE
    captured = _captured(capsys)
    assert _KC_VALUE not in captured
    assert _VALUE not in captured


def test_file_is_used_when_the_keychain_item_is_missing(kc, capsys):
    mod, _home, root, _vault = kc
    _write(root, _REVIEWER_REL, _VALUE)
    assert mod.read_token(_REVIEWER) == _VALUE
    assert _VALUE not in _captured(capsys)


def test_agents_keychain_is_preferred_over_the_default_search_list(kc, capsys, monkeypatch, tmp_path):
    mod, home, _root, default_vault = kc
    agents = home / "Library" / "Keychains"
    agents.mkdir(parents=True)
    agents_db = agents / "digithings-agents.keychain-db"
    agents_db.write_text("placeholder", encoding="utf-8")  # existence only; fake helper keys off path suffix
    # Rebuild the fake helper so a keychain path picks a different vault.
    agents_vault = tmp_path / "agents-vault"
    agents_vault.mkdir()
    default_vault_value = "default-keychain-value-not-for-output"
    agents_value = "agents-keychain-value-not-for-output"
    _put(default_vault, _SERVICE, _ACCOUNT, default_vault_value)
    _put(agents_vault, _SERVICE, _ACCOUNT, agents_value)

    script = """#!/usr/bin/env python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
service = account = None
want_value = False
keychain = None
i = 1
parts = args
# argv already without binary
idx = 0
while idx < len(args):
    arg = args[idx]
    if arg == "-s":
        service = args[idx + 1]; idx += 2; continue
    if arg == "-a":
        account = args[idx + 1]; idx += 2; continue
    if arg == "-w":
        want_value = True; idx += 1; continue
    if arg == "find-generic-password":
        idx += 1; continue
    if not arg.startswith("-"):
        keychain = arg; idx += 1; continue
    idx += 1
if not service or not account:
    sys.exit(2)
if keychain and "digithings-agents.keychain-db" in keychain:
    vault = Path(os.environ["DT_SECRETS_FAKE_AGENTS_VAULT"])
else:
    vault = Path(os.environ["DT_SECRETS_FAKE_VAULT"])
path = vault / f"{service}::{account}"
if not path.is_file():
    sys.exit(44)
if want_value:
    sys.stdout.write(path.read_text(encoding="utf-8"))
sys.exit(0)
"""
    helper = tmp_path / "fake-security-split"
    helper.write_text(script, encoding="utf-8")
    helper.chmod(0o755)
    monkeypatch.setenv("DT_SECRETS_SECURITY_BIN", str(helper))
    monkeypatch.setenv("DT_SECRETS_FAKE_AGENTS_VAULT", str(agents_vault))
    # reload not required; env + helper path are read each call
    assert mod.read_token(_REVIEWER) == agents_value
    captured = _captured(capsys)
    assert agents_value not in captured
    assert default_vault_value not in captured


def test_locked_keychain_falls_back_to_the_file(kc, capsys, monkeypatch, tmp_path):
    mod, _home, root, _vault = kc
    _write(root, _REVIEWER_REL, _VALUE)
    helper = tmp_path / "locked-security"
    helper.write_text("#!/bin/sh\nexit 36\n", encoding="utf-8")
    helper.chmod(0o755)
    monkeypatch.setenv("DT_SECRETS_SECURITY_BIN", str(helper))
    assert mod.read_token(_REVIEWER) == _VALUE
    assert _VALUE not in _captured(capsys)


def test_check_tokens_reports_keychain_source_without_the_value(kc, capsys):
    mod, home, _root, vault = kc
    _put(vault, _SERVICE, _ACCOUNT, _KC_VALUE)
    proc = subprocess.run(
        [sys.executable, str(_SCRIPT), "check-tokens", "--name", _REVIEWER],
        cwd=_REPO_ROOT,
        env={**os.environ, "HOME": str(home)},
        capture_output=True,
        text=True,
        check=False,
    )
    combined = proc.stdout + proc.stderr
    assert f"keychain: {_REVIEWER} ({_SERVICE})" in proc.stdout
    assert _KC_VALUE not in combined
    assert proc.returncode == 0


def test_store_keychain_refuses_when_the_agents_keychain_is_absent(kc, capsys):
    mod, _home, _root, _vault = kc
    code = mod.store_keychain(_REVIEWER, _KC_VALUE)
    assert code == 1
    captured = _captured(capsys)
    assert "agents keychain is not present" in captured
    assert _KC_VALUE not in captured


def test_store_keychain_uses_the_framework_helper_and_does_not_print_the_value(
    kc, capsys, monkeypatch
):
    mod, home, _root, _vault = kc
    agents = home / "Library" / "Keychains"
    agents.mkdir(parents=True)
    (agents / "digithings-agents.keychain-db").write_text("placeholder", encoding="utf-8")
    seen: dict[str, str] = {}

    def fake_store(service, account, value, keychain):
        seen["service"] = service
        seen["account"] = account
        seen["value"] = value
        seen["keychain"] = str(keychain)

    monkeypatch.setattr(mod, "_store_keychain_via_security_framework", fake_store)
    assert mod.store_keychain(_REVIEWER, _KC_VALUE) == 0
    captured = _captured(capsys)
    assert f"stored: {_REVIEWER} ({_SERVICE})" in captured
    assert _KC_VALUE not in captured
    assert seen["service"] == _SERVICE
    assert seen["account"] == _ACCOUNT
    assert seen["value"] == _KC_VALUE
    assert seen["keychain"].endswith("digithings-agents.keychain-db")


def test_unknown_store_name_is_refused(kc, capsys):
    mod, _home, _root, _vault = kc
    assert mod.store_keychain("NOT_A_TOKEN", _KC_VALUE) == 2
    assert _KC_VALUE not in _captured(capsys)
