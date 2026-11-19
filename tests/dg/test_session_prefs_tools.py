"""Session preference tools (#3736, #4218)."""

from __future__ import annotations

import pytest
from digigraph.orchestration import builtin as _  # noqa: F401
from digigraph.orchestration.registry import ToolContext, execute, get_tools
from digigraph.orchestration.session_prefs_tools import (
    SESSION_PALETTES,
    SESSION_SET_DENSITY,
    SESSION_SET_SEARCH_ENGINE,
    SESSION_SET_THEME,
    SESSION_SET_THINKING,
    SESSION_SET_THINKING_TOOL,
    SESSION_SET_VIEW,
    SESSION_SET_VIEW_TOOL,
    SESSION_TOGGLE_TOOL,
    SESSION_TOOL_NAMES,
    SESSION_UPSERT_MCP,
)


@pytest.mark.unit
def test_session_palettes_mirror_palette_ids() -> None:
    from digivoice.themes import PALETTE_IDS

    assert SESSION_PALETTES[0] == "default"
    assert SESSION_PALETTES[1:] == PALETTE_IDS


def _ctx() -> ToolContext:
    return ToolContext(
        session_id="s",
        run_data_dir=None,
        index_name="default",
        index_config={},
        state={},
    )


def _session_tool_names(ctx: ToolContext) -> set[str]:
    names: set[str] = set()
    for t in get_tools(["session"], ctx):
        fn = t.get("function") if isinstance(t, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            names.add(fn["name"])
    return names


@pytest.mark.unit
def test_session_tools_echo_args() -> None:
    ctx = _ctx()
    out = execute("session_set_language", {"code": "nl"}, ctx)
    assert out == {"ok": True, "session_prefs": {"code": "nl"}}
    assert "session_set_language" in SESSION_TOOL_NAMES
    for name in SESSION_TOOL_NAMES:
        execute(name, {"id": "linear"}, ctx)


@pytest.mark.unit
def test_session_set_view_registered_in_session_skill() -> None:
    """#4218: the merged digichat view feature needs the server tool to exist."""
    assert SESSION_SET_VIEW in SESSION_TOOL_NAMES
    assert SESSION_SET_VIEW in _session_tool_names(_ctx())


@pytest.mark.unit
def test_session_set_view_accepts_every_view_mode() -> None:
    ctx = _ctx()
    for mode in ("quiet", "balanced", "verbose"):
        out = execute(SESSION_SET_VIEW, {"mode": mode}, ctx)
        assert out == {"ok": True, "session_prefs": {"mode": mode}}


@pytest.mark.unit
def test_session_set_view_folds_retired_ids() -> None:
    ctx = _ctx()
    for raw, mode in (("hidden", "quiet"), ("compact", "quiet"), ("detailed", "verbose")):
        assert execute(SESSION_SET_VIEW, {"mode": raw}, ctx) == {
            "ok": True,
            "session_prefs": {"mode": mode},
        }


@pytest.mark.unit
def test_session_set_view_rejects_unknown_mode() -> None:
    out = execute(SESSION_SET_VIEW, {"mode": "loud"}, _ctx())
    assert out.get("ok") is False
    assert "quiet, balanced, or verbose" in str(out.get("error"))


@pytest.mark.unit
def test_session_set_density_validates() -> None:
    ctx = _ctx()
    for d in ("compact", "default", "airy"):
        assert execute(SESSION_SET_DENSITY, {"density": d}, ctx) == {
            "ok": True,
            "session_prefs": {"density": d},
        }
    assert execute(SESSION_SET_DENSITY, {"density": "huge"}, ctx)["ok"] is False


@pytest.mark.unit
def test_session_set_theme_validates_mode_and_palette() -> None:
    ctx = _ctx()
    assert execute(SESSION_SET_THEME, {"mode": "dark"}, ctx) == {
        "ok": True,
        "session_prefs": {"mode": "dark"},
    }
    assert execute(SESSION_SET_THEME, {"palette": "nord", "mode": "light"}, ctx) == {
        "ok": True,
        "session_prefs": {"mode": "light", "palette": "nord"},
    }
    assert execute(SESSION_SET_THEME, {"mode": "neon"}, ctx)["ok"] is False
    assert execute(SESSION_SET_THEME, {"palette": "nope"}, ctx)["ok"] is False
    assert execute(SESSION_SET_THEME, {}, ctx)["ok"] is False


@pytest.mark.unit
def test_session_set_search_engine_validates() -> None:
    ctx = _ctx()
    assert execute(SESSION_SET_SEARCH_ENGINE, {"engine": "exa"}, ctx)["ok"] is True
    assert execute(SESSION_SET_SEARCH_ENGINE, {"engine": "bing"}, ctx)["ok"] is False


@pytest.mark.unit
def test_session_upsert_mcp_never_echoes_token() -> None:
    out = execute(SESSION_UPSERT_MCP, {"id": "x", "token": "secret-value"}, _ctx())
    assert "secret-value" not in str(out)
    assert out["session_prefs"]["token_set"] is True


@pytest.mark.unit
def test_new_session_tools_are_in_the_session_skill() -> None:
    names = _session_tool_names(_ctx())
    for name in (SESSION_SET_THEME, SESSION_SET_DENSITY, SESSION_SET_SEARCH_ENGINE):
        assert name in names


@pytest.mark.unit
def test_session_set_view_schema_requires_mode_enum() -> None:
    params = SESSION_SET_VIEW_TOOL["function"]["parameters"]
    assert params["required"] == ["mode"]
    assert params["properties"]["mode"]["enum"] == ["quiet", "balanced", "verbose"]


@pytest.mark.unit
def test_session_set_thinking_accepts_three_mode_call_shape() -> None:
    ctx = _ctx()
    for mode in ("auto", "collapsed", "open"):
        out = execute(SESSION_SET_THINKING, {"mode": mode}, ctx)
        assert out == {"ok": True, "session_prefs": {"mode": mode}}


@pytest.mark.unit
def test_session_set_thinking_keeps_boolean_back_compat() -> None:
    ctx = _ctx()
    assert execute(SESSION_SET_THINKING, {"enabled": True}, ctx) == {
        "ok": True,
        "session_prefs": {"enabled": True},
    }
    assert execute(SESSION_SET_THINKING, {"enabled": False}, ctx) == {
        "ok": True,
        "session_prefs": {"enabled": False},
    }


@pytest.mark.unit
def test_session_set_thinking_rejects_unknown_mode_and_empty_args() -> None:
    bad_mode = execute(SESSION_SET_THINKING, {"mode": "hidden"}, _ctx())
    assert bad_mode.get("ok") is False
    assert "auto, collapsed, or open" in str(bad_mode.get("error"))

    empty = execute(SESSION_SET_THINKING, {}, _ctx())
    assert empty.get("ok") is False
    assert "mode" in str(empty.get("error"))


@pytest.mark.unit
def test_session_toggle_tool_stays_registered_and_refuses() -> None:
    ctx = _ctx()
    assert SESSION_TOGGLE_TOOL in SESSION_TOOL_NAMES
    assert SESSION_TOGGLE_TOOL in _session_tool_names(ctx)
    out = execute(SESSION_TOGGLE_TOOL, {"id": "web_search", "enabled": False}, ctx)
    assert out == {"ok": False, "error": "Tools are changed in /tools."}


@pytest.mark.unit
def test_session_set_thinking_schema_offers_both_call_shapes() -> None:
    params = SESSION_SET_THINKING_TOOL["function"]["parameters"]
    assert params["required"] == []
    assert params["properties"]["mode"]["enum"] == ["auto", "collapsed", "open"]
    assert params["properties"]["enabled"]["type"] == "boolean"
