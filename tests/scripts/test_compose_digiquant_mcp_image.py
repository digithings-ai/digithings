"""compose keeps ``digiquant-mcp`` on the full (nautilus) image, on purpose.

``digiquant/Dockerfile`` is the glibc image with NautilusTrader (ADR 0033).
The ``digiquant-mcp`` service builds from it and serves the full MCP scope:
the backtest/export tools need nautilus at call time, so pointing the service
at the Alpine image (``digiquant/Dockerfile.mcp``, read scope, the Workers
image) would silently drop working tools. ``digiquant-mcp-lite`` is the
opt-in service that runs the Alpine image, so it is built and run locally too.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
COMPOSE = REPO_ROOT / "docker-compose.yml"


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def _environment(service: dict) -> list[str]:
    environment = service.get("environment") or []
    if isinstance(environment, dict):
        return [f"{key}={value}" for key, value in environment.items()]
    return [str(item) for item in environment]


def test_default_digiquant_mcp_stays_on_the_full_nautilus_image() -> None:
    service = _services()["digiquant-mcp"]
    assert service["build"]["dockerfile"] == "digiquant/Dockerfile"
    assert not any(e.startswith("DIGIQUANT_MCP_SCOPE=") for e in _environment(service)), (
        "the default service serves the full scope; do not pin read here"
    )


def test_lite_service_is_the_alpine_read_scope_image() -> None:
    service = _services()["digiquant-mcp-lite"]
    dockerfile = service["build"]["dockerfile"]
    assert dockerfile == "digiquant/Dockerfile.mcp"
    assert (REPO_ROOT / dockerfile).is_file()
    assert "DIGIQUANT_MCP_SCOPE=read" in _environment(service)


def test_lite_service_is_opt_in_and_does_not_collide_with_the_default() -> None:
    services = _services()
    lite, full = services["digiquant-mcp-lite"], services["digiquant-mcp"]
    assert lite["profiles"] == ["quant-lite"], "lite must not join quant/core/all"
    assert lite["ports"] == ["127.0.0.1:8770:8770"]
    assert "DIGIQUANT_MCP_PORT=8770" in _environment(lite)
    assert lite["container_name"] != full["container_name"]
    assert lite["image"] != full["image"]
    assert lite["ports"] != full["ports"]
