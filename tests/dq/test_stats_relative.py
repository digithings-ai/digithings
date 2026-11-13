"""digiquant.stats.relative: benchmark alignment, beta, information ratio."""

from __future__ import annotations

import pytest
from digiquant.stats.continuity import NavPoint, continuity_index_series
from digiquant.stats.relative import (
    MIN_OVERLAP_DAYS,
    BenchmarkPoint,
    RelativeMetrics,
    information_ratio_from_daily,
    ols_beta,
    overlapping_daily_returns,
    pick_benchmark_points,
    relative_metrics_from_return_series,
)

from tests.dq.kpi_fixtures import aligned_series

pytestmark = pytest.mark.unit


def test_overlap_pair_count_aligned_45():
    navs, bench = aligned_series(45)
    port, b = overlapping_daily_returns(navs, bench)
    assert (len(navs), len(port), len(b)) == (33, 32, 32)


def test_beta_ir_golden_aligned_45():
    port, b = overlapping_daily_returns(*aligned_series(45))
    assert ols_beta(port, b) == pytest.approx(0.16914402870322903, abs=1e-9)
    assert information_ratio_from_daily(port, b) == pytest.approx(38.70587275220004, abs=1e-9)


def test_beta_ir_none_below_min_overlap():
    port, b = overlapping_daily_returns(*aligned_series(25))
    assert len(port) < MIN_OVERLAP_DAYS
    assert ols_beta(port, b) is None and information_ratio_from_daily(port, b) is None


def test_ir_none_when_tracking_error_zero():
    xs = [0.001] * 25
    assert information_ratio_from_daily(xs, xs) is None


def test_sparse_benchmark_forward_fills():
    navs, bench = aligned_series(60)
    port, b = overlapping_daily_returns(navs, bench[::4])
    assert len(port) >= MIN_OVERLAP_DAYS and len(b) == len(port)


def test_relative_metrics_from_return_series_golden():
    navs, bench = aligned_series(45)
    port_cum = [p.nav - 100 for p in continuity_index_series(navs)]
    b0 = bench[0].price
    bench_cum = [(p.price / b0 - 1) * 100 for p in bench]
    m = relative_metrics_from_return_series(
        4.682948141835186, 2.2542250674299824, port_cum, bench_cum
    )
    assert m.excess_return_pct == pytest.approx(2.4287230744052035, abs=1e-9)
    assert m.relative_gain_pct == m.excess_return_pct
    assert m.alpha_pct == pytest.approx(4.301659432327013, abs=1e-9)
    assert m.information_ratio == pytest.approx(38.705872752198005, abs=1e-9)


def test_relative_metrics_null_inputs():
    m = relative_metrics_from_return_series(None, 2.0, [], [])
    assert m == RelativeMetrics(
        excess_return_pct=None, relative_gain_pct=None, alpha_pct=None, information_ratio=None
    )


def test_pick_benchmark_points_window_and_guards():
    h = [BenchmarkPoint(date=f"2026-06-0{d}", price=float(d)) for d in (1, 3, 5)]
    got = pick_benchmark_points(h, "2026-06-02", "2026-06-06")
    assert got is not None and (got[0].date, got[1].date) == ("2026-06-03", "2026-06-05")
    assert pick_benchmark_points(h, "2026-06-06", "2026-06-09") is None
    assert pick_benchmark_points(h, "2026-06-05", "2026-06-03") is None
    bad = [
        BenchmarkPoint(date="2026-06-01", price=0.0),
        BenchmarkPoint(date="2026-06-02", price=1.0),
    ]
    assert pick_benchmark_points(bad, "2026-06-01", "2026-06-02") is None


def test_non_positive_benchmark_price_keeps_prior_benchmark():
    navs = [NavPoint(date=f"2026-06-0{d}", nav=100.0 + d) for d in (1, 2, 3)]
    bench = [
        BenchmarkPoint(date="2026-06-01", price=100.0),
        BenchmarkPoint(date="2026-06-02", price=0.0),
        BenchmarkPoint(date="2026-06-03", price=110.0),
    ]
    port, b = overlapping_daily_returns(navs, bench)
    # Day 2 is skipped (bad price); day 3 compares against the day-1 benchmark.
    assert len(port) == 1
    assert b[0] == pytest.approx(110.0 / 100.0 - 1)
    assert port[0] == pytest.approx(103.0 / 102.0 - 1)


def test_overlap_needs_two_nav_and_two_bench_rows():
    navs, bench = aligned_series(10)
    assert overlapping_daily_returns(navs[:1], bench) == ([], [])
    assert overlapping_daily_returns(navs, bench[:1]) == ([], [])
