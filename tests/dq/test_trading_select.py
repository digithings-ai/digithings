"""Select: exactly one suggestion or 'no setup' per instrument, reason from the terms."""

import pytest
from digiquant.trading.contracts import DISCLAIMER, ScoreTerms, SetupCandidate
from digiquant.trading.evaluate import Evaluation, SideSummary
from digiquant.trading.select import score_candidate, select

pytestmark = pytest.mark.unit


def _candidate(cid: str, instrument: str = "BTC-USD") -> SetupCandidate:
    return SetupCandidate(
        candidate_id=cid,
        instrument=instrument,
        family="a",
        direction="long",
        params={"entry": 100.0, "stop": 95.0, "target": 110.0},
    )


def _eval(cid: str, *, refused: bool = False, warn: bool = False) -> Evaluation:
    side = SideSummary(num_trades=40, total_return_pct=2.0, sharpe_ratio=1.0, max_drawdown_pct=-3.0)
    return Evaluation(
        candidate_id=cid,
        in_sample=side,
        held_out=side,
        refused=refused,
        refused_reason="4 trades" if refused else None,
        warn=warn,
    )


def test_one_suggestion_or_no_setup_per_instrument() -> None:
    candidates = [_candidate("c1"), _candidate("c2"), _candidate("d1", "AAPL")]
    evals = {c.candidate_id: _eval(c.candidate_id) for c in candidates}
    selections = select(candidates, evals, run_date="2026-11-19")
    assert len(selections) == 2
    assert {s.instrument for s in selections} == {"BTC-USD", "AAPL"}
    assert all((s.suggestion is not None) or s.reason.startswith("no setup") for s in selections)


def test_a_higher_score_wins_and_the_reason_lists_the_terms() -> None:
    low = _candidate("low")
    high = _candidate("high")
    evals = {"low": _eval("low"), "high": _eval("high")}
    terms = {"low": ScoreTerms.of(0.1, 0.1, 0.1), "high": ScoreTerms.of(0.9, 0.5, 0.9)}
    picked = select([low, high], evals, run_date="2026-11-19", terms=terms)[0]
    assert picked.suggestion is not None
    assert picked.suggestion.candidate_id == "high"
    assert "trend" in picked.reason and "sample" in picked.reason


def test_when_every_candidate_is_refused_it_says_no_setup() -> None:
    c = _candidate("c1")
    picked = select([c], {"c1": _eval("c1", refused=True)}, run_date="2026-11-19")[0]
    assert picked.suggestion is None
    assert picked.reason.startswith("no setup")
    assert "refused" in picked.reason


def test_the_suggestion_never_carries_an_order_and_always_carries_the_disclaimer() -> None:
    c = _candidate("c1")
    s = select([c], {"c1": _eval("c1")}, run_date="2026-11-19")[0].suggestion
    assert s is not None
    assert s.disclaimer == DISCLAIMER
    assert s.levels == {"entry": 100.0, "stop": 95.0, "targets": [110.0]}
    assert "quantity" not in s.model_dump()


def test_scoring_is_bounded_and_zero_for_an_empty_sample() -> None:
    assert 0.0 <= score_candidate(_eval("c1")) <= 1.0
    empty = Evaluation(
        candidate_id="c1",
        in_sample=SideSummary(
            num_trades=0, total_return_pct=0.0, sharpe_ratio=None, max_drawdown_pct=None
        ),
        held_out=SideSummary(
            num_trades=0, total_return_pct=0.0, sharpe_ratio=None, max_drawdown_pct=None
        ),
        refused=True,
        refused_reason="0 trades",
    )
    assert score_candidate(empty) == 0.0


def test_scoring_uses_the_in_sample_half_not_the_holdout() -> None:
    """Selecting on the holdout turns it into the selection set and biases it."""
    weak_in = _eval("weak")
    strong_out = Evaluation(
        candidate_id="strong",
        in_sample=SideSummary(
            num_trades=40, total_return_pct=2.0, sharpe_ratio=0.1, max_drawdown_pct=-9.0
        ),
        held_out=SideSummary(
            num_trades=40, total_return_pct=9.0, sharpe_ratio=2.0, max_drawdown_pct=-0.5
        ),
    )
    a = _candidate("weak")
    b = _candidate("strong")
    picked = select([a, b], {"weak": weak_in, "strong": strong_out}, run_date="2026-11-19")[0]
    assert picked.suggestion is not None
    assert picked.suggestion.candidate_id == "weak"


def test_the_reason_carries_the_heldout_numbers_it_did_not_choose_on() -> None:
    ev = Evaluation(
        candidate_id="c1",
        in_sample=SideSummary(
            num_trades=40, total_return_pct=5.0, sharpe_ratio=1.0, max_drawdown_pct=-3.0
        ),
        held_out=SideSummary(
            num_trades=12, total_return_pct=1.25, sharpe_ratio=0.5, max_drawdown_pct=-2.5
        ),
    )
    picked = select([_candidate("c1")], {"c1": ev}, run_date="2026-11-19")[0]
    assert "held-out (not used to choose)" in picked.reason
    assert "12 trades" in picked.reason


def test_a_missing_heldout_figure_reads_as_unreported_not_as_zero() -> None:
    ev = Evaluation(
        candidate_id="c1",
        in_sample=SideSummary(num_trades=40, total_return_pct=5.0, sharpe_ratio=1.0, max_drawdown_pct=-3.0),
        held_out=SideSummary(num_trades=12, total_return_pct=1.25, sharpe_ratio=None, max_drawdown_pct=None),
    )
    picked = select([_candidate("c1")], {"c1": ev}, run_date="2026-11-19")[0]
    assert "not reported" in picked.reason
    assert "0.00 sharpe" not in picked.reason
