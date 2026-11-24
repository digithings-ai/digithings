"""Package-level tests: public surface and the lazy (playwright-free) import.

The headline guarantee: ``import digifetch`` must NOT import playwright, so the
package is usable on a machine without a browser installed (CI, the dev venv).
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

import pytest

pytestmark = pytest.mark.unit


def test_import_digifetch_does_not_import_playwright() -> None:
    """Importing the package pulls only the light deps — never playwright.

    Measured in a fresh interpreter, and that is a correctness requirement, not
    a style choice. The previous version deleted ``digifetch`` from
    ``sys.modules`` and reimported it inside the shared pytest process. That left
    ``sys.modules["digifetch"]`` holding a *new* ``HttpFetcher`` while every
    module that had imported it at collection time still held the old one, so any
    later test that patches the seam (the digisearch Exa suite patches
    ``HttpFetcher.fetch``) patched a class nothing used and went to the live API
    instead. Measured: ``pytest digifetch/tests tests/ds`` in this order gave 23
    failures, all green when the two directories ran separately.
    """
    code = textwrap.dedent(
        """
        import sys
        import digifetch  # noqa: F401 — importing for its side effect

        leaked = sorted(m for m in sys.modules if m == "playwright" or m.startswith("playwright."))
        assert not leaked, "import digifetch must not import playwright: " + repr(leaked)
        assert "digifetch.browser" not in sys.modules
        """
    )
    # Forward the parent's import paths so the child resolves the same digifetch
    # (a worktree src on sys.path), not whatever is editable-installed.
    env = dict(os.environ)
    parent_paths = [p for p in sys.path if p]
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = os.pathsep.join(parent_paths + ([existing] if existing else ""))
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr


def test_public_api_exports_present() -> None:
    import digifetch

    for name in (
        "RetryPolicy",
        "with_retry",
        "RateLimiter",
        "HttpFetcher",
        "FetchResult",
        "DownloadResult",
        "DownloadTooLargeError",
        "cookies_from_playwright",
        "DEFAULT_TIMEOUT",
        "BrowserConfig",
        "browser_session",
        "Page",
        "BrowserContext",
        "BrowserNotAvailableError",
    ):
        assert hasattr(digifetch, name), f"missing public export: {name}"
        assert name in digifetch.__all__, f"{name} not advertised in __all__"


def test_lazy_browser_symbol_resolves_on_access() -> None:
    import digifetch

    # Accessing a browser export triggers the PEP 562 __getattr__ shim, which
    # imports digifetch.browser on demand (still no playwright at this point).
    assert digifetch.browser_session is not None
    assert "digifetch.browser" in sys.modules
    assert "playwright" not in sys.modules


def test_unknown_attribute_raises_attribute_error() -> None:
    import digifetch

    with pytest.raises(AttributeError, match="no attribute 'nope'"):
        _ = digifetch.nope


def test_version_is_set() -> None:
    import digifetch

    assert digifetch.__version__ == "0.1.0"
