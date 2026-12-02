"""Register built-in orchestrator tools and skills. Import this module to populate the registry."""

from __future__ import annotations

from typing import Any

from digigraph import hooks

# Agent runners re-exported for test patches on builtin.run_*_agent
from digigraph.agents.analysis.runner import run_analysis_agent  # noqa: F401
from digigraph.agents.analysis.schema import ANALYSIS_AGENT_TOOL
from digigraph.agents.data_engineer.runner import run_data_engineer_agent  # noqa: F401
from digigraph.agents.data_engineer.schema import DATA_ENGINEER_AGENT_TOOL
from digigraph.agents.data_manipulation.runner import run_data_manipulation_agent  # noqa: F401
from digigraph.agents.data_manipulation.schema import DATA_MANIPULATION_AGENT_TOOL
from digigraph.agents.data_prep.runner import run_data_prep_agent  # noqa: F401
from digigraph.agents.data_prep.schema import DATA_PREP_AGENT_TOOL
from digigraph.agents.visualization.runner import run_visualization_agent  # noqa: F401
from digigraph.agents.visualization.schema import VISUALIZATION_AGENT_TOOL
from digigraph.orchestration.agent_tools import (
    _handle_analysis,
    _handle_data_engineer,
    _handle_data_manipulation,
    _handle_data_prep,
    _handle_visualization,
)
from digigraph.orchestration.digisearch_tools import (
    _handle_digisearch,
    _handle_digisearch_fetch_all,
    _handle_digisearch_research_delegate,
    _schema_digisearch_research_delegate,
    _schema_from_digisearch_manifest,
)
from digigraph.orchestration.digistore_tools import (
    DIGISTORE_LIST_TOOL,
    DIGISTORE_PROFILE_TOOL,
    _handle_digistore_list,
    _handle_digistore_profile,
)
from digigraph.orchestration.digivault_tools import (  # noqa: F401
    _DIGIVAULT_GET_NOTE_NO_PREFIX_ERROR,
    _DIGIVAULT_SEARCH_NO_PREFIX_ERROR,
    _handle_digivault_backlinks,
    _handle_digivault_get_note,
    _handle_digivault_search,
    _handle_digivault_search_tag,
    _note_to_result_and_payload,
    _schema_from_digivault_manifest,
)
from digigraph.orchestration.planning_tools import (
    CREATE_PLAN_TOOL,
    TODO_TOOL,
    _handle_create_plan,
    _handle_todo,
)
from digigraph.orchestration.plugins import load_entrypoint_tools
from digigraph.orchestration.registry import register_skill, register_tool
from digigraph.orchestration.session_prefs_tools import (
    SESSION_TOOL_NAMES,
    SESSION_TOOL_SCHEMAS,
    session_tool_handler,
)
from digigraph.orchestration.tool_common import (  # noqa: F401
    _LLM_SEARCH_PREVIEW_CHARS,
    _LLM_SEARCH_PREVIEW_ROWS,
    _digisearch_available,
    _digivault_available,
    _mark_truncated_excerpts,
    _merged_digisearch_filters,
    _preview_field,
    _search_payload_for_llm,
)
from digigraph.orchestration.web_search_tools import (
    WEB_SEARCH_TOOL,
    WEB_SEARCH_TOOL_NAME,
    _handle_web_search,
    _web_search_available,
)
from digigraph.policy import code_execution_allowed, federated_hub_enabled
from digigraph.skill_library.tools import (
    SKILL_LIBRARY_SKILL_ID,
    SKILL_LIBRARY_TOOL_NAMES,
    SKILL_LIBRARY_TOOL_SCHEMAS,
    skill_library_tool_handler,
)

# Re-export hub invoke helpers so existing tests can patch
# ``digigraph.orchestration.builtin.invoke_*`` — handlers themselves call through
# their own modules, so prefer patching digisearch_tools / digivault_tools /
# federated_tools. These aliases keep older import paths working.
from digigraph.vertical_orchestrator import (  # noqa: F401
    fetch_digisearch_tool_dicts,
    fetch_digivault_tool_dicts,
    invoke_digisearch_tool,
    invoke_digivault_tool,
)

# L2 of the r3 licence SPLIT PLAN: the two digiquant symbols resolve lazily via
# PEP 562 so populating the tool registry does not pull the commercial
# digiquant hub through the vertical_orchestrator package. L4 retargets them at
# digigraph.commercial; L9 deletes this shim with the rest of the licence seams.
_DIGIQUANT_HUB_REEXPORTS = frozenset({"fetch_digiquant_tool_dicts", "invoke_digiquant_tool"})


def __getattr__(name: str) -> Any:  # PEP 562 lazy re-export shim
    """Resolve the digiquant hub re-exports on first access (PEP 562).

    Resolves through ``digigraph.vertical_orchestrator`` (which owns its own L2
    shim) rather than importing ``digiquant_hub`` directly: the licence contract
    pins the one package-level edge, so no shim here adds an edge of its own.
    """
    if name in _DIGIQUANT_HUB_REEXPORTS:
        from digigraph import vertical_orchestrator

        value = getattr(vertical_orchestrator, name)
        globals()[name] = value  # cache so subsequent lookups skip this shim
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


DELEGATE_TAGS = {"delegate", "parallel_safe"}


def _federated_delegate_tool_names() -> list[str]:
    if not federated_hub_enabled():
        return []
    return ["digisearch_research_delegate", "digiquant_pipeline_delegate"]


def _register_tools() -> None:
    register_tool(
        "digisearch",
        None,
        _handle_digisearch,
        schema_factory=lambda ctx: _schema_from_digisearch_manifest(ctx, "digisearch"),
    )
    register_tool(
        "digisearch_fetch_all",
        None,
        _handle_digisearch_fetch_all,
        schema_factory=lambda ctx: _schema_from_digisearch_manifest(ctx, "digisearch_fetch_all"),
    )
    register_tool(
        "digivault_search_notes",
        None,
        _handle_digivault_search,
        schema_factory=lambda ctx: _schema_from_digivault_manifest(ctx, "digivault_search_notes"),
    )
    register_tool(
        "digivault_get_note",
        None,
        _handle_digivault_get_note,
        schema_factory=lambda ctx: _schema_from_digivault_manifest(ctx, "digivault_get_note"),
    )
    # The other two tools digivault's orchestrator manifest advertises (its
    # build_orchestrator_tool_manifest lists four; only search_notes and get_note
    # were wired). A tenant research prompt names digivault_search_tag and
    # digivault_backlinks explicitly, so leaving them unregistered made the model
    # call tools that resolved to "Unknown tool". Both are read-only.
    register_tool(
        "digivault_search_tag",
        None,
        _handle_digivault_search_tag,
        schema_factory=lambda ctx: _schema_from_digivault_manifest(ctx, "digivault_search_tag"),
    )
    register_tool(
        "digivault_backlinks",
        None,
        _handle_digivault_backlinks,
        schema_factory=lambda ctx: _schema_from_digivault_manifest(ctx, "digivault_backlinks"),
    )
    register_tool(
        "visualization_agent",
        VISUALIZATION_AGENT_TOOL,
        _handle_visualization,
        tags=DELEGATE_TAGS,
    )
    register_tool(
        "analysis_agent",
        ANALYSIS_AGENT_TOOL,
        _handle_analysis,
        tags=DELEGATE_TAGS,
    )
    register_tool(
        "data_prep_agent",
        DATA_PREP_AGENT_TOOL,
        _handle_data_prep,
        tags=DELEGATE_TAGS,
    )
    register_tool(
        "data_manipulation_agent",
        DATA_MANIPULATION_AGENT_TOOL,
        _handle_data_manipulation,
        tags=DELEGATE_TAGS,
    )
    if code_execution_allowed():
        register_tool(
            "data_engineer_agent",
            DATA_ENGINEER_AGENT_TOOL,
            _handle_data_engineer,
            tags=DELEGATE_TAGS,
        )
    register_tool(
        "digistore_list",
        DIGISTORE_LIST_TOOL,
        _handle_digistore_list,
    )
    register_tool(
        "digistore_profile",
        DIGISTORE_PROFILE_TOOL,
        _handle_digistore_profile,
    )
    register_tool(
        "todo",
        TODO_TOOL,
        _handle_todo,
    )
    register_tool(
        "create_plan",
        CREATE_PLAN_TOOL,
        _handle_create_plan,
    )
    register_tool(
        WEB_SEARCH_TOOL_NAME,
        WEB_SEARCH_TOOL,
        _handle_web_search,
    )
    for name, schema in SESSION_TOOL_SCHEMAS:
        register_tool(name, schema, session_tool_handler(name))
    for name, schema in SKILL_LIBRARY_TOOL_SCHEMAS:
        register_tool(name, schema, skill_library_tool_handler(name))
    if federated_hub_enabled():
        register_tool(
            "digisearch_research_delegate",
            None,
            _handle_digisearch_research_delegate,
            tags=DELEGATE_TAGS,
            schema_factory=_schema_digisearch_research_delegate,
        )
        # L3: the digiquant delegate tool is commercial. The MIT default
        # registers nothing, and L5's commercial package registers the real
        # handler through the same hook.
        hooks.register_delegate_tools(register_tool)


def _project_rag_tool_names() -> list[str]:
    names = [
        "digisearch",
        "digisearch_fetch_all",
        "digistore_list",
        "digistore_profile",
        "visualization_agent",
        "analysis_agent",
        "data_prep_agent",
        "data_manipulation_agent",
    ]
    if code_execution_allowed():
        names.append("data_engineer_agent")
    names.extend(["todo", "create_plan", *_federated_delegate_tool_names()])
    return names


def _register_skills() -> None:
    search_bundle = ["digisearch", "digisearch_fetch_all", *_federated_delegate_tool_names()[:1]]
    register_skill(
        "search",
        search_bundle,
        when=lambda ctx: _digisearch_available(ctx),
    )
    register_skill(
        "project_rag",
        _project_rag_tool_names(),
        when=lambda ctx: ctx.has_run_data_dir,
    )
    register_skill(
        "digivault",
        # All four manifest tools: registration alone does not expose a tool — the
        # model only sees tools its active skills bundle (registry.get_tools), so the
        # tag/backlink lookups must be listed here or they stay invisible.
        [
            "digivault_search_notes",
            "digivault_get_note",
            "digivault_search_tag",
            "digivault_backlinks",
        ],
        when=lambda ctx: _digivault_available(ctx),
    )
    register_skill(
        "web",
        [WEB_SEARCH_TOOL_NAME],
        when=_web_search_available,
    )
    register_skill(
        "session",
        sorted(SESSION_TOOL_NAMES),
    )
    register_skill(
        SKILL_LIBRARY_SKILL_ID,
        sorted(SKILL_LIBRARY_TOOL_NAMES),
        # Tenant-scoped (REF-2637): a tenant with no skill documents gets no
        # list_skills/get_skill at all, rather than two tools that can only
        # answer "none" — and no other tenant's documents are reachable through
        # them, because the handlers read only this tenant's pack.
        when=lambda ctx: ctx.has_skills,
    )


# L3: register the commercial hook implementations before the tool registry is
# populated — `register_delegate_tools` is called from `_register_tools` below,
# and a non-server import of this module (a CLI, a test, a worker) never reaches
# digigraph.server to do it. `ensure_entrypoint_hooks` is the once-only latch.
hooks.ensure_entrypoint_hooks()

_register_tools()
_register_skills()
load_entrypoint_tools()
