"""CLI tests for the documented digillm entry point: ``python -m digillm.mcp_server``.

No ``pytest.importorskip("mcp")`` here on purpose: ``--version`` must work on a
host that never installed the ``[mcp]`` extra, which is exactly why
``digillm.mcp_server`` guards its FastMCP import.
"""

from __future__ import annotations

import pytest

from digillm import __version__
from digillm.mcp_server import main

pytestmark = pytest.mark.unit


def test_version_flag_prints_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    """`--version` exits 0 and reads `digillm.__version__` (no second hard-coded string)."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"digillm {__version__}"
