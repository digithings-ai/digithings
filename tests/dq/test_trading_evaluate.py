"""Evaluate: split, run the engine through an injected runner, honesty floors."""

import pytest
from digiquant.models import BacktestResult
from digiquant.trading.contracts import SetupCandidate
from digiquant.trading.evaluate import (
    FLOOR_REFUSE,
    FLOOR_WARN,
    EngineUnavailable,
    evaluate,
)

pytestmark = pytest.mark.unit


def _candidate() -> SetupCandidate:
    return SetupCandidate(
        candidate_id="BTC-USD:a:1",
        instrument="BTC-USD",
        family="a",
        direction="long",
        params={"x": 1},
    )


def _result(trades: int) -> BacktestResult:
    return BacktestResult(
        run_id="r1",
        strategy_name="a",
        symbols=["BTC-USD"],
        start_time="2026-01-01",
        end_time="2026-06-01",
        total_pnl=12.5,
        total_return_pct=1.25,
        sharpe_ratio=1.1,
        max_drawdown_pct=-3.2,
        num_trades=trades,
    )


def _runner(trades: int, seen: list | None = None):
    def run(bars, params, direction):
        if seen is not None:
            seen.append((len(bars), params, direction))
        return _result(trades)

    return run


def test_every_figure_traces_to_the_backtest_result() -> None:
    ev = evaluate(_candidate(), bars=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10], runner=_runner(40))
    assert ev.in_sample.total_return_pct == 1.25
    assert ev.held_out.sharpe_ratio == 1.1
    assert ev.in_sample.max_drawdown_pct == -3.2
    assert ev.refused is False and ev.warn is False


def test_below_the_floor_it_refuses_and_says_why() -> None:
    ev = evaluate(
        _candidate(), bars=list(range(FLOOR_REFUSE - 1)), runner=_runner(FLOOR_REFUSE - 1)
    )
    assert ev.refused is True
    assert "10" in (ev.refused_reason or "")


def test_between_the_floor_and_the_warning_it_warns_but_keeps() -> None:
    ev = evaluate(_candidate(), bars=list(range(FLOOR_WARN - 1)), runner=_runner(FLOOR_WARN - 1))
    assert ev.refused is False
    assert ev.warn is True


def test_the_runner_sees_both_halves_and_the_candidate() -> None:
    seen: list = []
    evaluate(_candidate(), bars=list(range(10)), runner=_runner(40, seen), split=0.7)
    assert len(seen) == 2
    assert seen[0][0] == 7 and seen[1][0] == 3
    assert seen[0][1] == {"x": 1} and seen[0][2] == "long"


def test_a_missing_runner_is_an_error_not_a_zero() -> None:
    """The engine path cannot honour the split, so it refuses rather than pretend."""
    with pytest.raises(EngineUnavailable):
        evaluate(_candidate(), bars=list(range(10)), runner=None)


def test_bars_are_sorted_before_the_split() -> None:
    """Positional slicing on unsorted bars leaks the future into the in-sample half."""
    halves: list[list[str]] = []

    def capture(bars, params, direction):
        halves.append([bar["date"] for bar in bars])
        return _result(40)

    unsorted_bars = [
        {"date": "2026-11-21", "close": 100.0},
        {"date": "2026-11-19", "close": 100.0},
        {"date": "2026-11-20", "close": 100.0},
        {"date": "2026-11-22", "close": 100.0},
    ]
    evaluate(_candidate(), bars=unsorted_bars, runner=capture, split=0.5)
    assert halves[0] == ["2026-11-19", "2026-11-20"]
    assert halves[1] == ["2026-11-21", "2026-11-22"]


def test_a_partly_dated_series_warns_instead_of_guessing() -> None:
    bars = [{"date": "2026-11-19", "close": 100.0}, {"close": 100.0}]
    with pytest.warns(UserWarning, match="partly dated"):
        evaluate(_candidate(), bars=bars, runner=_runner(40, []), split=0.5)
