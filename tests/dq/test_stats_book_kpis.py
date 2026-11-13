"""digiquant.stats.book_kpis: live-position overlay and persisted headlines."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from digiquant.stats.book_kpis import (
    LivePerformanceKpis,
    PersistedPerformanceKpis,
    day_return_anchor_nav,
    live_performance_kpis,
    live_vs_mark_pct,
    nav_history_for_live_overlap,
    persisted_performance_kpis,
    price_as_of_date,
)
from digiquant.stats.continuity import NavPoint
from digiquant.stats.relative import MIN_OVERLAP_DAYS, BenchmarkPoint

from tests.dq.kpi_fixtures import (
    BOOK_BENCH,
    BOOK_NAV,
    POSITIONS,
    SEAM_BENCH,
    SEAM_NAV,
    aligned_series,
    persisted_seam_series,
)

pytestmark = pytest.mark.unit


def test_live_vs_mark_weights_live_legs_only():
    assert live_vs_mark_pct(POSITIONS) == pytest.approx(1.2, abs=1e-9)


def test_price_as_of_prefers_live_then_mark():
    assert price_as_of_date(POSITIONS) == "2026-08-27"
    stale = [p.model_copy(update={"is_live": False, "live_price_date": None}) for p in POSITIONS]
    assert price_as_of_date(stale) == "2026-08-26"


def test_metrics_as_of_timestamp_is_sliced_and_invalid_is_ignored():
    stale = [p.model_copy(update={"is_live": False, "live_price_date": None}) for p in POSITIONS]
    ts = [stale[0].model_copy(update={"metrics_as_of": "2026-08-28T16:00:00Z"})]
    assert price_as_of_date(ts) == "2026-08-28"
    bad = [stale[0].model_copy(update={"metrics_as_of": "not-a-date"})]
    assert price_as_of_date(bad) is None


def test_day_return_anchor_rules():
    nav = [NavPoint(date="2026-08-25", nav=102), NavPoint(date="2026-08-26", nav=103)]
    assert day_return_anchor_nav(nav, "2026-08-27") == 103
    assert day_return_anchor_nav(nav, "2026-08-26") == 102


def test_live_kpis_book_fixture():
    k = live_performance_kpis(
        positions=POSITIONS,
        nav_history=BOOK_NAV,
        benchmark_history=BOOK_BENCH,
        benchmark_ticker="SPY",
    )
    assert k.live_nav == pytest.approx(104.236, abs=1e-9)
    assert k.day_return_pct == pytest.approx(1.2, abs=1e-9)
    assert k.since_inception_pct == pytest.approx(4.236, abs=1e-9)
    assert k.benchmark_return_pct == pytest.approx(4.0, abs=1e-9)
    assert k.excess_return_pct == pytest.approx(0.236, abs=1e-9)
    assert k.relative_gain_pct == k.excess_return_pct
    assert (k.alpha_pct, k.information_ratio) == (None, None)
    assert (k.price_as_of_date, k.book_nav_date, k.since_inception_start_date) == (
        "2026-08-27",
        "2026-08-26",
        "2026-06-23",
    )


def test_live_kpis_golden_aligned_45():
    navs, bench = aligned_series(45)
    k = live_performance_kpis(
        positions=[], nav_history=navs, benchmark_history=bench, benchmark_ticker="SPY"
    )
    assert k.since_inception_pct == pytest.approx(4.682948141835186, abs=1e-9)
    assert k.benchmark_return_pct == pytest.approx(2.2542250674299824, abs=1e-9)
    assert k.excess_return_pct == pytest.approx(2.4287230744052035, abs=1e-9)
    assert k.alpha_pct == pytest.approx(4.301659432326271, abs=1e-9)
    assert k.information_ratio == pytest.approx(38.70587275220004, abs=1e-9)
    assert k.day_return_pct == pytest.approx(0.17999999999998018, abs=1e-9)
    assert k.live_nav == pytest.approx(104.78763108997697, abs=1e-9)
    assert (k.book_nav_date, k.live_vs_mark_pct, k.price_as_of_date) == ("2026-07-15", 0.0, None)


def test_live_kpis_seam_fixture_reads_index_not_level():
    k = live_performance_kpis(
        positions=POSITIONS,
        nav_history=SEAM_NAV,
        benchmark_history=SEAM_BENCH,
        benchmark_ticker="SPY",
    )
    assert k.since_inception_pct == pytest.approx(1.2070841416808031, abs=1e-9)
    assert k.excess_return_pct == pytest.approx(-1.7929158583191995, abs=1e-9)


def test_since_inception_needs_two_rows():
    k = live_performance_kpis(
        positions=POSITIONS,
        nav_history=[NavPoint(date="2026-10-01", nav=121.85)],
        benchmark_history=SEAM_BENCH,
        benchmark_ticker="SPY",
    )
    assert k.since_inception_pct is None


def test_empty_nav_all_null():
    k = live_performance_kpis(positions=POSITIONS, nav_history=[])
    nulls = (
        "live_nav",
        "day_return_pct",
        "since_inception_pct",
        "excess_return_pct",
        "alpha_pct",
        "information_ratio",
    )
    assert all(getattr(k, f) is None for f in nulls)


def test_missing_benchmark_fails_closed():
    k = live_performance_kpis(positions=POSITIONS, nav_history=BOOK_NAV, benchmark_ticker="SPY")
    assert (k.excess_return_pct, k.alpha_pct, k.information_ratio) == (None, None, None)


def test_stale_metrics_as_of_keeps_window():
    stale = [
        p.model_copy(
            update={"is_live": False, "live_price_date": None, "metrics_as_of": "2026-08-20"}
        )
        for p in POSITIONS
    ]
    nav = [NavPoint(date="2026-06-23", nav=100), NavPoint(date="2026-08-26", nav=103)]
    bench = [
        BenchmarkPoint(date="2026-06-23", price=500),
        BenchmarkPoint(date="2026-08-20", price=510),
        BenchmarkPoint(date="2026-08-26", price=520),
    ]
    k = live_performance_kpis(
        positions=stale, nav_history=nav, benchmark_history=bench, benchmark_ticker="SPY"
    )
    assert k.benchmark_return_pct == pytest.approx(4.0, abs=1e-9)


def test_live_tip_next_day_keeps_alpha_ir():
    full, spy = aligned_series(80)
    nav = full[:MIN_OVERLAP_DAYS]
    live_date = (date.fromisoformat(nav[-1].date) + timedelta(days=1)).isoformat()
    spy_plus = [p for p in spy if p.date <= nav[-1].date] + [
        BenchmarkPoint(date=live_date, price=spy[-1].price * 1.001)
    ]
    pos = [
        p.model_copy(
            update={"is_live": True, "live_price_date": live_date, "metrics_as_of": nav[-1].date}
        )
        for p in POSITIONS
    ]
    k = live_performance_kpis(
        positions=pos, nav_history=nav, benchmark_history=spy_plus, benchmark_ticker="SPY"
    )
    assert k.alpha_pct is not None and k.information_ratio is not None


def test_sparse_benchmark_keeps_pairs():
    navs, bench = aligned_series(60)
    k = live_performance_kpis(
        positions=[], nav_history=navs, benchmark_history=bench[::4], benchmark_ticker="SPY"
    )
    assert k.alpha_pct is not None and k.information_ratio is not None


def test_nav_history_for_live_overlap_append_and_replace():
    nav = [NavPoint(date="2026-06-23", nav=100), NavPoint(date="2026-06-24", nav=101)]
    appended = nav_history_for_live_overlap(nav, "2026-06-25", 102)
    assert [(p.date, p.nav) for p in appended] == [
        ("2026-06-23", 100),
        ("2026-06-24", 101),
        ("2026-06-25", 102),
    ]
    replaced = nav_history_for_live_overlap(nav, "2026-06-24", 101.5)
    assert [(p.date, p.nav) for p in replaced] == [("2026-06-23", 100), ("2026-06-24", 101.5)]


def test_persisted_kpis_contract_fixture():
    nav = [
        NavPoint(date="2026-01-02", nav=100),
        NavPoint(date="2026-01-05", nav=101, day_return_pct=1),
        NavPoint(date="2026-01-06", nav=102.01, day_return_pct=1),
    ]
    p = persisted_performance_kpis(nav_history=nav)
    assert p.since_inception_pct == pytest.approx(2.01, abs=1e-9)
    assert (p.since_inception_start_date, p.nav_as_of, p.day_return_pct) == (
        "2026-01-02",
        "2026-01-06",
        1,
    )
    assert (p.excess_return_pct, p.alpha_pct, p.information_ratio) == (None, None, None)


def test_persisted_kpis_seam_fixture():
    navs, bench = persisted_seam_series()
    p = persisted_performance_kpis(nav_history=navs, benchmark_history=bench)
    assert p.since_inception_pct == pytest.approx(
        6.178944998579627, abs=1e-9
    )  # chained FULL series
    assert p.since_inception_start_date == "2026-06-01"
    assert p.excess_return_pct == pytest.approx(2.5599273602584294, abs=1e-9)  # CURRENT run only
    assert p.alpha_pct == pytest.approx(4.897595445151594, abs=1e-9)
    assert p.information_ratio == pytest.approx(35.96556468432795, abs=1e-9)
    assert p.day_return_pct == pytest.approx((navs[-1].nav / navs[-2].nav - 1) * 100, abs=1e-12)


def test_wire_field_sets_are_pinned():
    assert list(LivePerformanceKpis.model_fields) == [
        "live_nav",
        "live_vs_mark_pct",
        "price_as_of_date",
        "day_return_pct",
        "since_inception_pct",
        "since_inception_start_date",
        "portfolio_return_pct",
        "benchmark_return_pct",
        "excess_return_pct",
        "relative_gain_pct",
        "alpha_pct",
        "information_ratio",
        "benchmark_ticker",
        "book_nav_date",
    ]
    assert list(PersistedPerformanceKpis.model_fields) == [
        "since_inception_pct",
        "since_inception_start_date",
        "day_return_pct",
        "nav_as_of",
        "excess_return_pct",
        "alpha_pct",
        "information_ratio",
    ]
