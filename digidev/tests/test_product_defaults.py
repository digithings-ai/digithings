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
        assert not PERSONAL.search(body)
        assert not MODEL_ID.search(body)
