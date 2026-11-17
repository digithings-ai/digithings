"""The consolidated startup check names every missing required variable at once."""

from __future__ import annotations

import pytest
from digikey.startup_env import assert_required_startup_env, missing_required_env

pytestmark = pytest.mark.unit

_COMPLETE = {
    "DIGIKEY_DATABASE_URL": "postgresql://u:p@h/db",
    "DIGIKEY_PRIVATE_KEY_PEM": "test-private-key-pem-placeholder",
}


def test_complete_env_reports_nothing() -> None:
    assert missing_required_env(_COMPLETE) == []
    assert_required_startup_env(_COMPLETE)  # does not raise


def test_lists_key_and_database_together_in_one_message() -> None:
    with pytest.raises(RuntimeError) as ctx:
        assert_required_startup_env({})
    message = str(ctx.value)
    assert "DIGIKEY_DATABASE_URL" in message
    assert "DIGIKEY_PRIVATE_KEY_PEM" in message
    # One raise, not two: the operator sees both at once.
    assert message.count("digikey cannot start") == 1


def test_ephemeral_flag_satisfies_the_key_requirement() -> None:
    env = {
        "DIGIKEY_DATABASE_URL": "sqlite:////data/digikey.db",
        "DIGIKEY_ALLOW_EPHEMERAL_KEY": "1",
    }
    assert missing_required_env(env) == []
    assert_required_startup_env(env)


def test_pem_satisfies_the_key_requirement_without_the_flag() -> None:
    env = {"DIGIKEY_DATABASE_URL": "sqlite:////data/digikey.db", "DIGIKEY_PRIVATE_KEY_PEM": "x"}
    assert missing_required_env(env) == []


def test_only_the_missing_var_is_listed() -> None:
    env = {"DIGIKEY_ALLOW_EPHEMERAL_KEY": "1"}  # key satisfied, database unset
    assert missing_required_env(env) == ["DIGIKEY_DATABASE_URL"]
