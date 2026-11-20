"""Make the gate module importable when pytest collects this directory.

CI runs these tests through ``python3 -m unittest discover -s ci/licence-gate``,
which puts this directory on ``sys.path``. pytest's rootdir is the repository
root, so the directory is not importable there by default; insert it here
rather than adding a gate-specific path to the shared ``pytest.ini``.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.insert(0, HERE)
