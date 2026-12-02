"""Bad-env fail-closed test for the MCP web_search tool (offline, mocked).

Uses the real `mcp` SDK so import-time Art. 9 surface screening sees a genuine
FastMCP tool manager.
"""

from __future__ import annotations

import sys

import pytest


def _load_mcp_server(monkeypatch: pytest.MonkeyPatch):
    """Import digisearch.mcp_server against the real MCP SDK (offline, no network)."""
    monkeypatch.delitem(sys.modules, "digisearch.mcp_server", raising=False)
    import digisearch.mcp_server as mod

    return mod


@pytest.mark.unit
def test_mcp_web_search_bad_backend_is_clean_message(monkeypatch: pytest.MonkeyPatch):
    """Bad DIGISEARCH_WEB_SEARCH_BACKEND → clean unavailable message, never raise."""
    mod = _load_mcp_server(monkeypatch)
    monkeypatch.setenv("DIGISEARCH_WEB_SEARCH_BACKEND", "bogus")
    out = mod.web_search(query="etf flows")
    assert out.startswith("[web_search unavailable:")
    assert "bogus" in out
    assert "Traceback" not in out


@pytest.mark.unit
def test_mcp_web_search_good_env_passthrough(monkeypatch: pytest.MonkeyPatch):
    """Good env still returns the service JSON (happy path unchanged)."""
    import digisearch.web_search.service as svc
    from digisearch.web_search.models import WebSearchResponse

    mod = _load_mcp_server(monkeypatch)
    monkeypatch.delenv("DIGISEARCH_WEB_SEARCH_BACKEND", raising=False)
    monkeypatch.setattr(
        svc,
        "run_web_search",
        lambda req: WebSearchResponse(query=req.query, results=[], provider="searxng"),
    )
    out = mod.web_search(query="etf flows")
    assert not out.startswith("[web_search")
    assert "searxng" in out
