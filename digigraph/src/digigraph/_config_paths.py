"""Where the config files digigraph needs at import time actually live (#364).

Three files are resolved through a ``__file__``-relative guess at the repository's
``config/`` directory: ``model-policy.json`` and ``byok-providers.json`` (both bound at
import, so a missing one crashes the process) and ``mcp_servers.yaml``. That guess is
right in a checkout and in the container image, which bakes ``config/`` into the same
layout — and wrong in a plain ``pip install``, where ``parents[3]`` is the install prefix,
so an installed digigraph could not even be imported without ``DIGI_CONFIG_PATH``.

Every resolver therefore keeps its own order — operator override, then the repository or
image copy — and falls back to the copy shipped inside the wheel. The packaged copy is
last on purpose: an operator who supplies a file must never be shadowed by the default we
ship.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path


def packaged_config_path(filename: str) -> Path:
    """``config/<filename>`` as shipped inside this package (``digigraph/config/``).

    Read through ``importlib.resources`` so it resolves in an editable checkout and in an
    installed wheel alike. A wheel is extracted, so the ``Traversable`` is a real path and
    the returned ``Path`` is usable with ``read_text``/``exists``.
    """
    return Path(str(resources.files("digigraph").joinpath("config", filename)))
