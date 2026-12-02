"""digigraph.commercial — the proprietary half of the r3 licence split (decision X-53).

This package is where the digiquant- and digikey-dependent modules land, one leaf
at a time (L4-L7 of ``licence-criteria-applied.md``). At L3 it holds only
:mod:`digigraph.commercial.hooks`, which registers the MIT hook
implementations from their *current* module paths; the later leaves move
those modules in here and only retarget the imports in that file.

It is never imported by the MIT side. ``digigraph/hooks.py`` declares the hook
names and their refuse-closed defaults, and this package fills them in through
the ``digigraph.commercial_hooks`` entry-point group declared in
``digigraph/pyproject.toml`` — an entry-point load is data, so no MIT module
gains an import edge to this one and ``lint-imports`` keeps the contract.

Everything here is proprietary: see ``LICENSE`` beside this file.
"""
