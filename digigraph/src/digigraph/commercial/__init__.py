"""digigraph.commercial — the proprietary half of the r3 licence split (decision X-53).

This package is where the digiquant- and digikey-dependent modules land, one leaf
at a time (L4-L7 of ``licence-criteria-applied.md``). L3 added
:mod:`digigraph.commercial.hooks`, which registers the MIT hook implementations
from this side of the seam. L4 moved cluster A in:
:mod:`~digigraph.commercial.product_graphs`,
:mod:`~digigraph.commercial.digiquant_hub`,
:mod:`~digigraph.commercial.federated_tools` and
:mod:`~digigraph.commercial.trading_profile`; the public names of those modules
are re-exported below so one stable import path exists for downstream callers.
This is the *only* compat shim in the split — the MIT-side seams in
``digigraph.graph`` / ``digigraph.vertical_orchestrator`` /
``digigraph.orchestration.builtin`` are transitional and L9 deletes them.

It is never imported by the MIT side. ``digigraph/hooks.py`` declares the hook
names and their refuse-closed defaults, and this package fills them in through
the ``digigraph.commercial_hooks`` entry-point group declared in
``digigraph/pyproject.toml`` — an entry-point load is data, so no MIT module
gains an import edge to this one and ``lint-imports`` keeps the contract.

The re-exports below resolve lazily for the same reason the MIT seams do: the
hook registry is loaded at server startup, and ``import
digigraph.commercial.hooks`` must not drag in the product-graph LangGraph, the
digiquant hub and the trading-profile models just to read a registration.

Everything here is proprietary: see ``LICENSE`` beside this file.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any

# Re-exported public name -> the module of this package that defines it.
_MOVED_EXPORTS: dict[str, str] = {
    # cluster A, moved in L4 from graph/product_graphs.py
    "ProductGraphSpec": "product_graphs",
    "ProductGraphRunRequest": "product_graphs",
    "ProductGraphRunState": "product_graphs",
    "build_research_portfolio_product_graph": "product_graphs",
    "get_product_graph_spec": "product_graphs",
    "list_product_graphs": "product_graphs",
    "run_product_graph": "product_graphs",
    # cluster A, moved in L4 from vertical_orchestrator/digiquant_hub.py
    "fetch_digiquant_tool_dicts": "digiquant_hub",
    "invoke_digiquant_tool": "digiquant_hub",
    # cluster A, moved in L4 from trading_profile.py
    "TradingProfile": "trading_profile",
    "optimization_constraints_dict_from_profile": "trading_profile",
    "profiling_questions_for_workflow": "trading_profile",
    "trading_profile_from_state": "trading_profile",
}

__all__ = list(_MOVED_EXPORTS)


def __getattr__(name: str) -> Any:  # PEP 562 lazy re-export shim
    """Resolve a moved module's public name on first access (PEP 562)."""
    module_name = _MOVED_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f"{__name__}.{module_name}"), name)
    globals()[name] = value  # cache so subsequent lookups skip this shim
    return value
