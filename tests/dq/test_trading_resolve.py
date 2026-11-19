"""Resolve: an outcome for every candidate on later bars, pending when prices are missing.

Rules: bars on or before the run date never fill a suggestion; the first eligible
bar fills; stop and target are checked on the bars after the fill; an open
position that touches neither is ``unresolved``, not a guess.
"""

import pytest
from digiquant.trading.contracts import ScoreTerms, TradeSuggestion
from digiquant.trading.resolve import resolve

pytestmark = pytest.mark.unit


def _suggestion(entry=100.0, stop=95.0, target=110.0) -> TradeSuggestion:
    return TradeSuggestion(
        suggestion_id="s1",
        instrument="BTC-USD",
        candidate_id="BTC-USD:a:1",
        direction="long",
        entry=entry,
        stop=stop,
        targets=[target],
        terms=ScoreTerms.of(0.5, 0.2, 0.3),
        reason="trend 0.50",
    )


def _bar(date: str, close: float) -> dict:
    return {"date": date, "close": close}


def test_pending_when_no_bar_follows_the_run() -> None:
    out = resolve(_suggestion(), [_bar("2026-11-18", 99.0)], run_date="2026-11-19")
    assert out.status == "pending"
    assert out.ret is None and out.as_of == "2026-11-18"


def test_bars_from_the_run_date_are_excluded() -> None:
    bars = [_bar("2026-11-18", 90.0), _bar("2026-11-19", 120.0), _bar("2026-11-20", 101.0)]
    out = resolve(_suggestion(), bars, run_date="2026-11-19")
    assert out.entry_fix == 101.0  # the run's own 120 never fills it
    assert out.status == "unresolved"


def test_a_target_hit_resolves_with_a_positive_return() -> None:
    bars = [
        _bar("2026-11-18", 90.0),
        _bar("2026-11-19", 100.0),
        _bar("2026-11-20", 101.0),
        _bar("2026-11-21", 111.0),
    ]
    out = resolve(_suggestion(), bars, run_date="2026-11-19")
    assert out.status == "resolved"
    assert out.entry_fix == 101.0
    assert out.exit_fix == 111.0
    assert out.ret == pytest.approx(111 / 101 - 1)
    assert out.hit is True


def test_a_stop_hit_resolves_negative() -> None:
    bars = [
        _bar("2026-11-18", 90.0),
        _bar("2026-11-19", 100.0),
        _bar("2026-11-20", 100.0),
        _bar("2026-11-21", 94.0),
    ]
    out = resolve(_suggestion(), bars, run_date="2026-11-19")
    assert out.status == "resolved"
    assert out.hit is False
    assert out.ret == pytest.approx(-0.06)


def test_a_short_suggestion_inverts_the_comparisons() -> None:
    short = _suggestion(stop=105.0, target=90.0).model_copy(update={"direction": "short"})
    bars = [
        _bar("2026-11-18", 100.0),
        _bar("2026-11-19", 100.0),
        _bar("2026-11-20", 100.0),
        _bar("2026-11-21", 89.0),
    ]
    out = resolve(short, bars, run_date="2026-11-19")
    assert out.status == "resolved"
    assert out.hit is True
    assert out.ret == pytest.approx(0.11)


def test_a_stop_on_the_wrong_side_is_refused_not_resolved() -> None:
    bad = _suggestion().model_copy(update={"direction": "short"})  # stop 95 is below the fill
    with pytest.raises(ValueError):
        resolve(bad, [_bar("2026-11-19", 100.0), _bar("2026-11-20", 99.0)], run_date="2026-11-19")


def test_open_but_unhit_is_unresolved_not_a_guess() -> None:
    bars = [_bar("2026-11-18", 90.0), _bar("2026-11-19", 100.0), _bar("2026-11-20", 101.0)]
    out = resolve(_suggestion(), bars, run_date="2026-11-19")
    assert out.status == "unresolved"
    assert out.hit is None
    assert out.as_of == "2026-11-20"


def test_a_missing_close_on_the_fill_bar_stays_pending() -> None:
    bars = [_bar("2026-11-19", 100.0), {"date": "2026-11-20", "close": None}]
    out = resolve(_suggestion(), bars, run_date="2026-11-19")
    assert out.status == "pending"
    assert out.as_of == "2026-11-20"
