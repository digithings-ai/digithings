"""The app half of the legacy invite seam.

The gate itself lives in digithings-stack (apps/digichat-cloudflare/src/
legacy-invite-gate.ts) and is covered there by legacy-invite-gate.test.ts,
legacy-invite-embed-gate.worker.test.ts and legacy-invite-route.contract.test.ts.
Its rewrite target is this repo's embed route, so the two halves only work
together; this pins the half we own.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
APP = REPO / "apps" / "digichat" / "src"


def test_the_embed_route_the_gate_rewrites_to_exists() -> None:
    route = APP / "app" / "(digichat)" / "embed" / "page.tsx"
    assert route.is_file(), f"the R5 gate rewrites to a route that does not exist: {route}"


def test_the_app_reads_the_embed_token_header_the_gate_sets() -> None:
    consumers = [
        path
        for path in APP.rglob("*")
        if path.suffix in {".ts", ".tsx"} and "x-embed-token" in path.read_text(encoding="utf-8")
    ]
    assert consumers, (
        "nothing in the app reads x-embed-token: the edge would set a header the "
        "container ignores, and the invite would never authenticate a turn"
    )
