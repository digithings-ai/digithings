"""Strict resume for a saved D1 checkpoint.

The helper refuses to start a graph unless a checkpoint tuple is already stored.
Missing, corrupt, wrong-owner, and unknown checkpoint failures come from the
saver before ``graph.invoke`` runs.
"""

from __future__ import annotations

from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver


class CheckpointResumeError(RuntimeError):
    """No saved checkpoint is available for a strict resume."""


def resume_graph(
    graph: Any,
    *,
    checkpointer: BaseCheckpointSaver,
    config: RunnableConfig,
) -> object:
    """Resume ``graph`` from a stored checkpoint. Never starts a fresh run."""
    if checkpointer.get_tuple(config) is None:
        raise CheckpointResumeError("missing checkpoint")
    return graph.invoke(None, config)
