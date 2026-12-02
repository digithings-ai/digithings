"""Optional supervisor entry node — MIT home (L3 of the r3 SPLIT PLAN).

``supervisor_node`` is generic trace/depth logic with no List X symbol or
commercial import in it, so it belongs in the MIT layer; ``graph/nodes.py``
re-imports it from here (commercial → MIT is the legal direction) and keeps
exporting the name until L5 moves that module into ``digigraph.commercial``.
"""

from __future__ import annotations

import os
from typing import Any  # score:allow untyped any — graph state updates are plain dicts

from digigraph.graph.research import _safe_get_store, _safe_stream_writer
from digigraph.graph.state import WorkflowState
from digigraph.trace_events import TraceEventV1


def supervisor_node(state: WorkflowState) -> dict:
    """Optional entry node: trace span + depth budget (set DIGI_SUPERVISOR=1)."""
    max_d = int(os.environ.get("DIGI_SUPERVISOR_MAX_DEPTH", "8"))
    depth = state.get("supervisor_depth_remaining")
    if depth is None:
        depth = max_d
    writer = _safe_stream_writer()
    ev = TraceEventV1(
        type="span",
        workflow_id=state.get("workflow_id"),
        request_id=state.get("request_id"),
        session_id=state.get("session_id"),
        payload={"node": "supervisor", "depth_remaining": depth},
    )
    writer(("trace", ev.model_dump()))

    updates: dict[str, Any] = {}
    subject = state.get("digi_subject")
    if subject:
        # _safe_get_store() mirrors _safe_stream_writer(): outside a real graph
        # invocation get_store() raises RuntimeError, and inside a graph compiled
        # without a store it returns None -- either way, a bare store.put()/.get()
        # would raise. Skip the store logic entirely when unavailable, same as if
        # `subject` were falsy.
        store = _safe_get_store()
        if store is not None:
            namespace = (subject, "prefs")
            if state.get("response_language"):
                # Explicit this-turn value -- persist it for future threads.
                store.put(namespace, "response_language", {"language": state["response_language"]})
            else:
                # No value this turn -- fall back to a prior thread's preference, if any.
                item = store.get(namespace, "response_language")
                if item is not None:
                    updates["response_language"] = item.value.get("language")

    if depth <= 0:
        return {
            **updates,
            "error": "supervisor: max routing depth exceeded",
            "supervisor_depth_remaining": 0,
        }
    return {**updates, "supervisor_depth_remaining": depth - 1, "supervisor_route": "research"}
