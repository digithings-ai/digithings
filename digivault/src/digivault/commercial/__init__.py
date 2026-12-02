"""digivault.commercial — the proprietary half of the r3 licence split (decision X-53).

This package is where the tenant-scope and MCP-tenant verification modules land
(L8 of ``licence-criteria-applied.md``). At L3 it holds only
:mod:`digivault.commercial.hooks`, which registers the MIT hook implementations
from their *current* module paths; L8 moves those modules in here and only
retargets the imports in that file.

It is never imported by the MIT side. ``digivault/hooks.py`` declares the hook
names and their refuse-closed defaults, and this package fills them in through
the ``digivault.commercial_hooks`` entry-point group declared in
``digivault/pyproject.toml`` — an entry-point load is data, so no MIT module
gains an import edge to this one and ``lint-imports`` keeps the contract.

Everything here is proprietary: see ``LICENSE`` beside this file.
"""
