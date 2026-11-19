"""CLI tests for the ``digibot`` entry point (argparse, ``digibot.cli:main``)."""

from __future__ import annotations

import pytest
from digibot.cli import main

from digibot import __version__

pytestmark = pytest.mark.unit


def test_version_flag_prints_package_version(capsys: pytest.CaptureFixture[str]) -> None:
    """`--version` exits 0 and reads `digibot.__version__` (no second hard-coded string)."""
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"digibot {__version__}"
