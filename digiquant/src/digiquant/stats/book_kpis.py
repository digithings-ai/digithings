"""House-book KPIs: live-position overlay and persisted headlines.

Ported from perf-math ``computeLivePerformanceKpis`` (and helpers) and contract
``persistedHeadlinesFromNav`` / ``persistedInsightMetrics`` (without the invested
fields, which stay in contract). Float parity rule: operation order matches the
TypeScript kernel and nothing is rounded. Stdlib ``math``, ``re`` and Pydantic v2
only.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from digiquant.stats.continuity import (
    IsoDate,
    NavPoint,
    continuity_index_series,
    current_nav_run,
    derived_day_return_pct,
    since_inception_pct_from_nav,
)
from digiquant.stats.relative import (
    BenchmarkPoint,
    information_ratio_from_daily,
    ols_beta,
    overlapping_daily_returns,
    pick_benchmark_points,
)

_ISO_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class LiveKpiPosition(BaseModel):
    """One book position with its published mark and best available price."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    ticker: str
    weight_pct: float
    mark_price: float | None
    effective_price: float | None
    is_live: bool
    #: Book mark date or timestamp; sliced to 10 chars and regex-checked on use.
    metrics_as_of: str | None = None
    live_price_date: IsoDate | None = None


class LivePerformanceKpis(BaseModel):
    """Live KPIs (percentage points; ``information_ratio`` dimensionless)."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    live_nav: float | None
    live_vs_mark_pct: float
    price_as_of_date: str | None
    day_return_pct: float | None
    since_inception_pct: float | None
    since_inception_start_date: str | None
    portfolio_return_pct: float | None
    benchmark_return_pct: float | None
    excess_return_pct: float | None
    relative_gain_pct: float | None
    alpha_pct: float | None
    information_ratio: float | None
    benchmark_ticker: str | None
    book_nav_date: str | None


class PersistedPerformanceKpis(BaseModel):
    """Headline and insight KPIs from the persisted NAV series (no live overlay)."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    since_inception_pct: float | None
    since_inception_start_date: str | None
    day_return_pct: float | None
    nav_as_of: str | None
    excess_return_pct: float | None
    alpha_pct: float | None
    information_ratio: float | None


def _as_date(iso: str | None) -> str | None:
    if not iso:
        return None
    d = iso[:10]
    return d if _ISO_DATE_RE.match(d) else None


def live_vs_mark_pct(positions: Sequence[LiveKpiPosition]) -> float:
    """Weighted live move vs published marks (percentage points)."""
    move = 0.0
    for p in positions:
        mark = p.mark_price
        price = p.effective_price
        if mark is None or mark <= 0 or price is None or price <= 0:
            continue
        if p.is_live:
            move += (p.weight_pct / 100) * (price / mark - 1)
    return move * 100


def price_as_of_date(positions: Sequence[LiveKpiPosition]) -> str | None:
    """Dominant price-as-of date: latest live quote date, else latest mark date."""
    live_max: str | None = None
    mark_max: str | None = None
    for p in positions:
        if p.is_live and p.live_price_date and (live_max is None or p.live_price_date > live_max):
            live_max = p.live_price_date
        mark_date = _as_date(p.metrics_as_of)
        if mark_date and (mark_max is None or mark_date > mark_max):
            mark_max = mark_date
    return live_max if live_max is not None else mark_max


def day_return_anchor_nav(sorted_nav: Sequence[NavPoint], price_as_of: str | None) -> float | None:
    """Day baseline: latest NAV when marks are after the book, else the prior row."""
    if not sorted_nav:
        return None
    latest = sorted_nav[-1]
    prior = sorted_nav[-2] if len(sorted_nav) >= 2 else None
    if price_as_of and latest.date and price_as_of > latest.date:
        return latest.nav if latest.nav > 0 else None
    if prior is not None and prior.nav > 0:
        return prior.nav
    return latest.nav if latest.nav > 0 else None


def nav_history_for_live_overlap(
    sorted_nav: Sequence[NavPoint], end_date: str, live_nav: float
) -> list[NavPoint]:
    """NAV series for overlap returns: append the live tip, or replace a same-day book row."""
    if not sorted_nav:
        return [NavPoint(date=end_date, nav=live_nav)]
    last = sorted_nav[-1]
    if end_date == last.date:
        return [*sorted_nav[:-1], NavPoint(date=end_date, nav=live_nav)]
    if end_date > last.date:
        return [*sorted_nav, NavPoint(date=end_date, nav=live_nav)]
    return list(sorted_nav)


def live_performance_kpis(
    *,
    positions: Sequence[LiveKpiPosition],
    nav_history: Sequence[NavPoint],
    benchmark_history: Sequence[BenchmarkPoint] = (),
    benchmark_ticker: str | None = None,
) -> LivePerformanceKpis:
    """Live KPIs from holdings, marks, NAV history and an optional benchmark."""
    sorted_nav = sorted(nav_history, key=lambda r: r.date)
    latest_row = sorted_nav[-1] if sorted_nav else None
    latest_nav = latest_row.nav if latest_row is not None else None
    live_move = live_vs_mark_pct(positions)
    live_nav = None if latest_nav is None else latest_nav * (1 + live_move / 100)
    as_of = price_as_of_date(positions)
    book_nav_date = latest_row.date if latest_row is not None else None

    anchor = day_return_anchor_nav(sorted_nav, as_of)
    day_return = (
        (live_nav / anchor - 1) * 100
        if live_nav is not None and anchor is not None and anchor > 0
        else None
    )

    first_row = sorted_nav[0] if sorted_nav else None
    continuity = continuity_index_series(sorted_nav)
    index_tip = continuity[-1].nav if continuity else None
    live_index = None if index_tip is None else index_tip * (1 + live_move / 100)
    since_inception = (
        since_inception_pct_from_nav(continuity[0].nav, live_index)
        if live_index is not None and len(continuity) >= 2
        else None
    )

    portfolio_return: float | None = since_inception
    benchmark_return: float | None = None
    excess: float | None = None
    alpha: float | None = None
    info_ratio: float | None = None
    ticker_out = benchmark_ticker if benchmark_ticker is not None else None

    if (
        live_nav is not None
        and since_inception is not None
        and first_row is not None
        and len(benchmark_history) > 0
        and ticker_out
    ):
        if as_of and book_nav_date and as_of > book_nav_date:
            end_date: str | None = as_of
        else:
            end_date = book_nav_date or as_of or (latest_row.date if latest_row else None)
        if end_date:
            aligned = pick_benchmark_points(benchmark_history, first_row.date, end_date)
            if aligned is not None:
                start_pt, end_pt = aligned
                portfolio_return = since_inception
                benchmark_return = (end_pt.price / start_pt.price - 1) * 100
                excess = portfolio_return - benchmark_return
                port, bench = overlapping_daily_returns(
                    nav_history_for_live_overlap(sorted_nav, end_date, live_nav),
                    benchmark_history,
                )
                beta = ols_beta(port, bench)
                if beta is not None:
                    alpha = portfolio_return - beta * benchmark_return
                info_ratio = information_ratio_from_daily(port, bench)

    return LivePerformanceKpis(
        live_nav=live_nav,
        live_vs_mark_pct=live_move,
        price_as_of_date=as_of,
        day_return_pct=day_return,
        since_inception_pct=since_inception,
        since_inception_start_date=first_row.date if first_row is not None else None,
        portfolio_return_pct=portfolio_return,
        benchmark_return_pct=benchmark_return,
        excess_return_pct=excess,
        relative_gain_pct=excess,
        alpha_pct=alpha,
        information_ratio=info_ratio,
        benchmark_ticker=ticker_out,
        book_nav_date=book_nav_date,
    )


def _finite_nav(nav: float) -> bool:
    return math.isfinite(nav) and nav > 0


def persisted_performance_kpis(
    *,
    nav_history: Sequence[NavPoint],
    benchmark_history: Sequence[BenchmarkPoint] = (),
    benchmark_ticker: str = "SPY",
) -> PersistedPerformanceKpis:
    """Persisted headlines (chained full series) plus insight metrics (current run only)."""
    sorted_rows = sorted((r for r in nav_history if _finite_nav(r.nav)), key=lambda r: r.date)
    chained = continuity_index_series(sorted_rows)
    first = chained[0] if chained else None
    chain_tip = chained[-1] if chained else None
    tip = sorted_rows[-1] if sorted_rows else None
    prior = sorted_rows[-2] if len(sorted_rows) >= 2 else None
    since_inception = (
        since_inception_pct_from_nav(first.nav, chain_tip.nav)
        if len(chained) >= 2 and first is not None and chain_tip is not None
        else None
    )

    run = [
        NavPoint(date=r.date, nav=r.nav) for r in current_nav_run(nav_history) if _finite_nav(r.nav)
    ]
    excess: float | None = None
    alpha: float | None = None
    info_ratio: float | None = None
    if len(run) >= 2 and len(benchmark_history) > 0:
        kpis = live_performance_kpis(
            positions=[],
            nav_history=run,
            benchmark_history=benchmark_history,
            benchmark_ticker=benchmark_ticker,
        )
        excess = kpis.excess_return_pct
        alpha = kpis.alpha_pct
        info_ratio = kpis.information_ratio

    return PersistedPerformanceKpis(
        since_inception_pct=since_inception,
        since_inception_start_date=first.date if first is not None else None,
        day_return_pct=derived_day_return_pct(tip, prior) if tip is not None else None,
        nav_as_of=tip.date if tip is not None else None,
        excess_return_pct=excess,
        alpha_pct=alpha,
        information_ratio=info_ratio,
    )
