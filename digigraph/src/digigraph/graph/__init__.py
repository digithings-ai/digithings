"""LangGraph orchestration: supervisor + sub-graph pattern (Phase 1+)."""

from typing import Any

from digigraph.graph.graph import build_workflow_graph

# L2 of the r3 licence SPLIT PLAN: the product_graphs re-exports resolve lazily
# via PEP 562 so ``import digigraph.graph`` does not pull the commercial
# product_graphs module. L4 moved that module into digigraph.commercial and
# retargeted this shim; L9 deletes it (downstream compat re-exports live in the
# commercial package).
_PRODUCT_GRAPH_EXPORTS = frozenset(
    {
        "ProductGraphRunRequest",
        "ProductGraphRunState",
        "ProductGraphSpec",
        "build_research_portfolio_product_graph",
        "get_product_graph_spec",
        "list_product_graphs",
        "run_product_graph",
    }
)

__all__ = [
    "build_workflow_graph",
    "ProductGraphSpec",
    "ProductGraphRunRequest",
    "ProductGraphRunState",
    "list_product_graphs",
    "get_product_graph_spec",
    "build_research_portfolio_product_graph",
    "run_product_graph",
]


def __getattr__(name: str) -> Any:  # PEP 562 lazy re-export shim
    """Resolve the product_graphs re-exports on first access (PEP 562).

    Keeps ``import digigraph.graph`` free of the commercial product_graphs
    import while ``from digigraph.graph import ProductGraphRunRequest`` keeps
    working.
    """
    if name in _PRODUCT_GRAPH_EXPORTS:
        from digigraph.commercial import product_graphs

        value = getattr(product_graphs, name)
        globals()[name] = value  # cache so subsequent lookups skip this shim
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
