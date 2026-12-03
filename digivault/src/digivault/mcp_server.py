"""digivault MCP server — exposes vault management as MCP tools for digigraph.

Run: ``python -m digivault.mcp_server`` (streamable HTTP, default 127.0.0.1:8769).
Operates on the vault directory named by ``DIGIVAULT_ROOT``.

Tool registration is owned by :mod:`digivault.tool_dispatch` — this module only
opens the vault and starts the transport. Do not add ``@mcp.tool`` handlers here.
"""

from __future__ import annotations

import argparse
import logging
import os

from mcp.server.fastmcp import FastMCP

from digivault import hooks
from digivault.tool_dispatch import register_mcp_tools
from digivault.vault import Vault, VaultError

# L3: the tenant binding and scope check are commercial hooks, so they must be
# registered before the first tool call — including when this module is imported
# without `run_mcp`. `ensure_entrypoint_hooks` is the once-only latch.
hooks.ensure_entrypoint_hooks()

logger = logging.getLogger(__name__)

mcp = FastMCP("digivault", json_response=True)


def _open_vault() -> Vault:
    root = (os.environ.get("DIGIVAULT_ROOT") or "").strip()
    if not root:
        raise VaultError("DIGIVAULT_ROOT is not configured")
    return Vault(root)


# Single registration path — register_mcp_tools advertises the MCP surface name
# of every VAULT_HANDLERS entry (canonical ids stay internal; digigraph adds the
# `{server_id}_` prefix on its side).
register_mcp_tools(mcp, _open_vault)


def run_mcp(
    transport: str = "streamable-http",
    host: str | None = None,
    port: int = 8769,
) -> None:
    """Run the MCP server. Default: streamable HTTP on 127.0.0.1:8769."""
    bind = host or os.environ.get("DIGIVAULT_MCP_HOST", "127.0.0.1")
    mcp.settings.host = bind
    # FastMCP fixes its DNS-rebinding allowlist to loopback at construction; a
    # container bind to all interfaces must also accept the compose service name or every
    # in-network call is refused 421. Extra hosts via DIGIVAULT_MCP_ALLOWED_HOSTS.
    if bind not in ("127.0.0.1", "localhost", "::1"):
        from mcp.server.transport_security import TransportSecuritySettings

        extra = os.environ.get("DIGIVAULT_MCP_ALLOWED_HOSTS", "digivault-mcp:*")
        hosts = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
        hosts += [h.strip() for h in extra.split(",") if h.strip()]
        mcp.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=hosts
        )
    mcp.settings.port = port
    mcp.run(transport=transport)


def main(argv: list[str] | None = None) -> None:
    """CLI entry point: ``python -m digivault.mcp_server [--stdio]``."""
    parser = argparse.ArgumentParser(description="digivault MCP server (vault tools)")
    parser.add_argument("--stdio", action="store_true", help="Use stdio transport")
    parser.add_argument("--host", default=None, help="Bind host (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8769, help="Bind port (default 8769)")
    args = parser.parse_args(argv)
    if args.stdio:
        run_mcp(transport="stdio")
    else:
        run_mcp(transport="streamable-http", host=args.host, port=args.port)


if __name__ == "__main__":  # pragma: no cover
    main()
