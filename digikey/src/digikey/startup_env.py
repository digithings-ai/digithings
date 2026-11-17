"""Consolidated digikey startup requirement check.

A clean host should be able to fix every missing required variable in one pass.
Previously the signing-key guard named only the key and the database guard fired
separately on the next boot, so the first run revealed one missing variable at a
time. This collects them into one operator-facing message.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

_EPHEMERAL_VALUES = frozenset({"1", "true", "yes"})


def missing_required_env(env: Mapping[str, str] | None = None) -> list[str]:
    """Every required startup variable that is unset, as operator-facing names."""
    e = os.environ if env is None else env
    missing: list[str] = []
    if not (e.get("DIGIKEY_DATABASE_URL") or "").strip():
        missing.append("DIGIKEY_DATABASE_URL")
    pem = (e.get("DIGIKEY_PRIVATE_KEY_PEM") or "").strip()
    allow = (e.get("DIGIKEY_ALLOW_EPHEMERAL_KEY") or "").strip().lower() in _EPHEMERAL_VALUES
    if not pem and not allow:
        missing.append("DIGIKEY_PRIVATE_KEY_PEM (or DIGIKEY_ALLOW_EPHEMERAL_KEY=1 for local dev)")
    return missing


def assert_required_startup_env(env: Mapping[str, str] | None = None) -> None:
    """Raise one RuntimeError naming every missing required startup variable."""
    missing = missing_required_env(env)
    if not missing:
        return
    raise RuntimeError(
        "digikey cannot start; set every required variable in one pass:\n  - "
        + "\n  - ".join(missing)
        + "\nLocal dev: .env.example ships DIGIKEY_ALLOW_EPHEMERAL_KEY=1. "
        "Production: set a stable DIGIKEY_PRIVATE_KEY_PEM."
    )
