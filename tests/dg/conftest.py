"""digigraph unit tests: enable opt-in HTTP routes by default (see server gated_sensitive_endpoints)."""

from __future__ import annotations

import pytest

# L3 of the r3 licence SPLIT PLAN: the hook layer. Each digigraph violation site
# now calls ``digigraph.hooks``, whose default is no-op or refuse-closed; the
# implementations still live at their current paths until L4-L8 move them, so
# this directory registers them from there. Idempotent, and the repo-root
# ``tests/conftest.py`` registers both packages' hooks for the suites outside
# this directory (tests/digigraph, tests/integration).
from tests.commercial_hooks import register_digigraph as _register_digigraph_hooks

_register_digigraph_hooks()


@pytest.fixture(autouse=True)
def _digigraph_enable_sensitive_http_routes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DIGI_ENABLE_DEBUG_ENDPOINTS", "1")
    monkeypatch.setenv("DIGI_ENABLE_THREAD_API", "1")


@pytest.fixture(autouse=True)
def _digigraph_skills_dir_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep skill packs on the in-package library unless a test sets the env."""
    monkeypatch.delenv("DIGIGRAPH_SKILLS_DIR", raising=False)
