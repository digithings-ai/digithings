"""HTTP integration with vertical orchestrator APIs (manifest + invoke)."""

from typing import Any

from digigraph.vertical_orchestrator.digisearch_hub import (
    fetch_digisearch_tool_dicts,
    invoke_digisearch_tool,
)
from digigraph.vertical_orchestrator.digivault_hub import (
    fetch_digivault_tool_dicts,
    invoke_digivault_tool,
)

# L2 of the r3 licence SPLIT PLAN: the digiquant hub symbols resolve lazily via
# PEP 562 so ``import digigraph.vertical_orchestrator`` does not pull the
# commercial digiquant_hub module. L4 moves that module into
# digigraph.commercial and retargets this shim; L9 deletes it. The digisearch
# and digivault re-exports stay eager -- those hubs are MIT.
_DIGIQUANT_EXPORTS = frozenset({"fetch_digiquant_tool_dicts", "invoke_digiquant_tool"})

__all__ = [
    "fetch_digisearch_tool_dicts",
    "invoke_digisearch_tool",
    "fetch_digiquant_tool_dicts",
    "invoke_digiquant_tool",
    "fetch_digivault_tool_dicts",
    "invoke_digivault_tool",
]


def __getattr__(name: str) -> Any:  # PEP 562 lazy re-export shim
    """Resolve the digiquant hub re-exports on first access (PEP 562)."""
    if name in _DIGIQUANT_EXPORTS:
        from digigraph.vertical_orchestrator import digiquant_hub

        value = getattr(digiquant_hub, name)
        globals()[name] = value  # cache so subsequent lookups skip this shim
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
