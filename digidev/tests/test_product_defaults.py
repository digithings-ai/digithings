"""Product defaults carry plan-then-run and the one delegation sentence."""

import re
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
FILES = (
    KIT / "templates" / "AGENTS.md",
    KIT / "docs" / "agents" / "WORKFLOW.md",
    KIT / "AGENT_GUIDE.md",
)
PERSONAL = re.compile(r"/Users/|/home/|\$HOME/|~/Code|~/\.|personal-ops|nomadis|apollo|gaia|zeus", re.I)
MODEL_ID = re.compile(
    r"\b(?:claude|gpt|gemini|deepseek|glm|grok|llama|mistral|qwen|sonnet|opus|haiku)[-_. ]?\d",
    re.I,
)


def test_each_default_has_plan_approve_run_and_the_leaf_rule():
    for path in FILES:
        body = path.read_text(encoding="utf-8")
        lowered = body.lower()
        assert "plan" in lowered and "approv" in lowered and "stop point" in lowered
        assert "blockers" in lowered and "credentials" in lowered and "decisions" in lowered
        assert "does not delegate further" in lowered
        assert "scout" in lowered and "read-only" in lowered
        assert "one or two files" in lowered
        assert "one-file" not in lowered
        assert "question card" in lowered and "open items" in lowered
        assert "blocking" in lowered and "non-blocking" in lowered
        assert "stops before" in lowered
        assert "deploys" in lowered and "destructive" in lowered
        assert not PERSONAL.search(body)
        assert not MODEL_ID.search(body)


LANE = "a lane is a long-running workstream thread that owns one area and splits work into leaves"


def test_lane_is_defined_once_in_the_guide():
    guide = (KIT / "AGENT_GUIDE.md").read_text(encoding="utf-8").lower()
    assert LANE in guide
    for path in FILES:
        if path.name == "AGENT_GUIDE.md":
            continue
        assert LANE not in path.read_text(encoding="utf-8").lower()


def test_defaults_do_not_contradict_seats_orchestrator_or_body():
    seats = (KIT / "reference" / "seats" / "seats.md").read_text(encoding="utf-8").lower()
    orchestrator = (KIT / "reference" / "hub" / "orchestrator.md").read_text(encoding="utf-8").lower()
    body = (KIT / "reference" / "hub" / "body.md").read_text(encoding="utf-8").lower()
    assert "one or two files" in seats
    assert "more than two files" in orchestrator
    assert "never spawns children" in orchestrator
    assert "question card" in body
    assert "touching credentials" in body
    for path in FILES:
        lowered = path.read_text(encoding="utf-8").lower()
        assert "one or two files" in lowered
        assert "one-file" not in lowered
        assert "does not delegate further" in lowered
        assert "question card" in lowered
        assert "stops before" in lowered and "credentials" in lowered
