import math

import pytest
from digiquant.stats import (
    MIN_NAV_HISTORY_ROWS,
    NavRiskMetrics,
    annualized_sharpe,
    annualized_volatility_pct,
    daily_simple_returns,
    max_drawdown_pct,
    nav_risk_metrics,
)

pytestmark = pytest.mark.unit

A = [100.0, 102.0, 99.0, 101.0, 97.0, 103.0, 104.0, 100.0]
B = [
    100.0,
    101.0,
    99.5,
    102.0,
    100.5,
    103.0,
    101.5,
    104.0,
    102.5,
    105.0,
    103.5,
    106.0,
    104.5,
    107.0,
    105.5,
    108.0,
    106.5,
    109.0,
    107.5,
    110.0,
]  # 20 rows


def test_daily_simple_returns_matches_hand_values():
    assert daily_simple_returns(A)[:2] == pytest.approx([0.02, -0.029411764706], abs=1e-12)
    assert len(daily_simple_returns(A)) == 7


def test_daily_simple_returns_skips_non_positive_prior():
    assert daily_simple_returns([100.0, 0.0, 50.0, 60.0]) == pytest.approx([-1.0, 0.2])


def test_sharpe_vol_dd_golden_series_a():
    r = daily_simple_returns(A)
    assert round(annualized_sharpe(r), 6) == 0.276885
    assert round(annualized_volatility_pct(r), 6) == 55.76674
    assert round(max_drawdown_pct(A), 6) == -4.901961


def test_flat_series_sharpe_is_zero_not_none():
    r = daily_simple_returns([100.0] * 20)
    assert annualized_sharpe(r) == 0.0
    assert annualized_volatility_pct(r) == 0.0


def test_short_inputs_are_none():
    assert annualized_sharpe([0.01]) is None
    assert annualized_volatility_pct([]) is None
    assert max_drawdown_pct([]) is None
    assert max_drawdown_pct([100.0]) == 0.0


def test_max_drawdown_is_negative_percent():
    assert max_drawdown_pct([100.0, 0.0, 50.0, 60.0]) == -100.0


def test_nav_risk_metrics_golden_series_b():
    assert nav_risk_metrics(B) == NavRiskMetrics(
        sharpe=4.403795, volatility_pct=29.779489, max_drawdown_pct=-1.485149
    )


def test_nav_risk_metrics_gated_below_min_rows():
    assert MIN_NAV_HISTORY_ROWS == 20
    assert nav_risk_metrics(B[:19]) is None
    assert nav_risk_metrics(A, min_rows=2) is not None


def test_nav_risk_metrics_none_on_non_finite():
    assert nav_risk_metrics(B[:-1] + [math.nan]) is None
    assert nav_risk_metrics(B[:-1] + [math.inf]) is None


def test_nav_risk_metrics_none_when_fewer_than_two_returns():
    assert nav_risk_metrics([0.0] * 19 + [100.0]) is None
    # Exactly one usable return (not zero): still gated to None.
    assert len(daily_simple_returns([0.0] * 18 + [100.0, 110.0])) == 1
    assert nav_risk_metrics([0.0] * 18 + [100.0, 110.0]) is None


def test_convention_differs_from_nautilus_on_purpose():
    # Population std (ddof=0) and flat->0.0 are the stored portfolio_metrics contract;
    # nautilus_runner uses ddof=1 and returns None on zero dispersion. Do not harmonize
    # without a migration of stored KPIs.
    r = daily_simple_returns(A)
    mean = sum(r) / len(r)
    sample_std = math.sqrt(sum((x - mean) ** 2 for x in r) / (len(r) - 1))
    assert annualized_sharpe(r) != pytest.approx(mean / sample_std * math.sqrt(252))
