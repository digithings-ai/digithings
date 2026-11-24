"""REM-064: SSRF allowlist for web-scrape hrefs."""

from __future__ import annotations

import socket

import pytest
from digisearch.ingestion import web_scrape
from digisearch.ingestion.web_scrape import filter_scrape_hrefs, is_allowed_scrape_url


@pytest.fixture
def public_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve every host to a deterministic public address (no real DNS)."""

    def _fake_getaddrinfo(host, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))]

    monkeypatch.setattr(web_scrape.socket, "getaddrinfo", _fake_getaddrinfo)


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1/admin",
        "http://localhost/secret",
        "http://169.254.169.254/latest/meta-data/",
        "javascript:alert(1)",
    ],
)
def test_is_allowed_scrape_url_blocks_unsafe(url: str) -> None:
    assert is_allowed_scrape_url(url) is False


@pytest.mark.unit
def test_is_allowed_scrape_url_allows_public_https(public_dns: None) -> None:
    assert is_allowed_scrape_url("https://example.com/doc") is True


@pytest.mark.unit
def test_filter_scrape_hrefs(public_dns: None) -> None:
    hrefs = [
        "https://example.com/a",
        "file:///etc/passwd",
        "http://127.0.0.1/x",
    ]
    assert filter_scrape_hrefs(hrefs) == ["https://example.com/a"]
