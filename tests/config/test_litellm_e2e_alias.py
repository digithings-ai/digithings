"""The module e2e alias is wired to OpenCode Go by reference, with a cap (#e2e).

Locks the contract that end-to-end suites depend on: one alias name, one
upstream, a credential *reference* (never a literal key anywhere), and a rate
cap. Also locks the compose pass-through that lets the value stay in the
Keychain instead of a file.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[2]
LITELLM = REPO_ROOT / "config" / "litellm.yaml"
COMPOSE = REPO_ROOT / "docker-compose.yml"


def _models() -> dict[str, dict]:
    data = yaml.safe_load(LITELLM.read_text(encoding="utf-8"))
    return {entry["model_name"]: entry for entry in data["model_list"]}


def test_e2e_alias_points_at_the_opencode_go_flash_route() -> None:
    entry = _models()["e2e-default"]
    params = entry["litellm_params"]
    assert params["model"] == "openai/deepseek-v4.1-flash"
    assert params["api_base"] == "https://opencode.ai/zen/go/v1"


def test_e2e_alias_credential_is_a_reference_not_a_value() -> None:
    params = _models()["e2e-default"]["litellm_params"]
    assert params["api_key"] == "os.environ/OPENCODE_GO_API_KEY"

    # Every credential in the tracked router config is a reference. A literal
    # key would break this invariant for whichever route carried it.
    for name, entry in _models().items():
        key = (entry.get("litellm_params") or {}).get("api_key")
        if key is not None:
            assert str(key).startswith("os.environ/"), name
    assert "Bearer " not in LITELLM.read_text(encoding="utf-8")


def test_e2e_alias_carries_a_request_cap() -> None:
    params = _models()["e2e-default"]["litellm_params"]
    assert isinstance(params.get("rpm"), int) and params["rpm"] > 0
    assert isinstance(params.get("max_parallel_requests"), int)
    assert 0 < params["max_parallel_requests"] <= 4


def test_e2e_alias_sends_the_go_session_header() -> None:
    """The OpenCode Go gateway rejects a request with no x-opencode-session."""
    params = _models()["e2e-default"]["litellm_params"]
    assert params["extra_headers"]["x-opencode-session"] == "e2e-default"


def test_compose_passes_the_key_through_instead_of_inlining_it() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    environment = data["services"]["digillm"]["environment"]
    # Bare entry = compose copies the launching shell's value into the container.
    assert "OPENCODE_GO_API_KEY" in environment
    # And it is never given a value in the compose file itself.
    assert not any(str(item).startswith("OPENCODE_GO_API_KEY=") for item in environment)
