"""Contracts for the offline trading core.

Hash idiom follows the forecast registry: a content hash over the payload, so
the same id with the same payload is a no-op and the same id with different
payload is a conflict. Nothing here can place, stage or propose an order.
"""

import pytest
from digiquant.trading.contracts import (
    DISCLAIMER,
    ScoreTerms,
    SetupCandidate,
    SuggestionOutcome,
    TradeSuggestion,
    content_hash,
)
from pydantic import ValidationError

pytestmark = pytest.mark.unit


def test_content_hash_is_stable_and_order_independent() -> None:
    assert content_hash({"a": 1, "b": [2, 3]}) == content_hash({"b": [2, 3], "a": 1})


def test_content_hash_changes_when_the_payload_changes() -> None:
    assert content_hash({"a": 1}) != content_hash({"a": 2})


def test_candidate_carries_a_content_hash_of_its_own_fields() -> None:
    c = SetupCandidate(
        candidate_id="BTC-USD:rsi_meanrev:1",
        instrument="BTC-USD",
        family="rsi_meanrev",
        direction="long",
        params={"rsi_length": 14.0},
    )
    assert c.content_hash == content_hash(
        {
            "candidate_id": "BTC-USD:rsi_meanrev:1",
            "instrument": "BTC-USD",
            "family": "rsi_meanrev",
            "direction": "long",
            "params": {"rsi_length": 14.0},
        }
    )


def test_a_different_payload_under_the_same_id_is_a_different_hash() -> None:
    a = SetupCandidate(
        candidate_id="BTC-USD:rsi_meanrev:1",
        instrument="BTC-USD",
        family="rsi_meanrev",
        direction="long",
        params={"rsi_length": 14.0},
    )
    b = a.model_copy(update={"params": {"rsi_length": 21.0}})
    assert a.content_hash != b.content_hash


def test_the_suggestion_carries_the_disclaimer_and_no_order_fields() -> None:
    s = TradeSuggestion(
        suggestion_id="BTC-USD-2026-11-19",
        instrument="BTC-USD",
        candidate_id="BTC-USD:rsi_meanrev:1",
        direction="long",
        entry=100.0,
        stop=95.0,
        targets=[110.0],
        terms=ScoreTerms.of(0.5, 0.2, 0.3),
        reason="trend 0.50, sample 0.30",
    )
    assert s.disclaimer == DISCLAIMER
    for forbidden in ("quantity", "qty", "order_type", "venue", "route", "lots"):
        assert forbidden not in s.model_dump()


def test_score_terms_total_must_match_its_parts() -> None:
    with pytest.raises(ValidationError):
        ScoreTerms(trend=0.5, volatility=0.2, sample=0.3, total=0.99)


def test_an_outcome_is_pending_until_prices_exist() -> None:
    o = SuggestionOutcome(suggestion_id="s1", status="pending")
    assert o.entry_fix is None and o.exit_fix is None and o.ret is None
