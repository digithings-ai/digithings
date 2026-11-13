"""Benchmark-relative KPIs: overlap alignment, OLS beta, information ratio.

Ported from perf-math ``live-performance-kpis``. Float parity rule: results must
match the TypeScript kernel float for float, so every mean and variance is an
explicit left-to-right ``acc += x`` loop (never ``sum``, ``fsum`` or
``statistics``) and nothing is rounded. Stdlib ``math`` and Pydantic v2 only.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict

from digiquant.stats.continuity import IsoDate, NavPoint
from digiquant.stats.nav_risk import TRADING_DAYS_PER_YEAR

#: Minimum overlapping daily pairs for beta / IR (honest sample, not endpoints).
MIN_OVERLAP_DAYS: Final[int] = 20
TRADING_DAYS: Final[int] = TRADING_DAYS_PER_YEAR


class BenchmarkPoint(BaseModel):
    """One benchmark price row."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    date: IsoDate
    price: float


class RelativeMetrics(BaseModel):
    """Relative metrics over one aligned window (percentage points; IR dimensionless)."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    excess_return_pct: float | None
    relative_gain_pct: float | None
    alpha_pct: float | None
    information_ratio: float | None


def pick_benchmark_points(
    history: Sequence[BenchmarkPoint], start_date: str, end_date: str
) -> tuple[BenchmarkPoint, BenchmarkPoint] | None:
    """First point on/after ``start_date`` and last on/before ``end_date``; ``None`` if unusable."""
    ordered = sorted(history, key=lambda p: p.date)
    start = next((p for p in ordered if p.date >= start_date), None)
    end = next((p for p in reversed(ordered) if p.date <= end_date), None)
    if start is None or end is None or start.date > end.date:
        return None
    if start.price <= 0 or end.price <= 0:
        return None
    return start, end


def _mean(xs: Sequence[float]) -> float:
    if not xs:
        return 0.0
    acc = 0.0
    for x in xs:
        acc += x
    return acc / len(xs)


def _sample_std(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    m = _mean(xs)
    acc = 0.0
    for x in xs:
        acc += (x - m) ** 2
    return math.sqrt(acc / (len(xs) - 1))


def overlapping_daily_returns(
    nav_history: Sequence[NavPoint], benchmark_history: Sequence[BenchmarkPoint]
) -> tuple[list[float], list[float]]:
    """Daily simple returns on NAV dates, benchmark as-of forward filled."""
    nav = sorted(nav_history, key=lambda p: p.date)
    bench = sorted(benchmark_history, key=lambda p: p.date)
    if len(nav) < 2 or len(bench) < 2:
        return [], []

    port: list[float] = []
    bench_rets: list[float] = []
    bi = -1
    prior_nav: float | None = None
    prior_bench: float | None = None

    for row in nav:
        while bi + 1 < len(bench) and bench[bi + 1].date <= row.date:
            bi += 1
        b_price = bench[bi].price if bi >= 0 else None
        if (
            prior_nav is not None
            and prior_nav > 0
            and prior_bench is not None
            and prior_bench > 0
            and b_price is not None
            and b_price > 0
        ):
            port.append(row.nav / prior_nav - 1)
            bench_rets.append(b_price / prior_bench - 1)
        prior_nav = row.nav
        if b_price is not None and b_price > 0:
            prior_bench = b_price
    return port, bench_rets


def ols_beta(port_daily: Sequence[float], bench_daily: Sequence[float]) -> float | None:
    """OLS beta of portfolio on benchmark daily returns; ``None`` below the min sample."""
    n = min(len(port_daily), len(bench_daily))
    if n < MIN_OVERLAP_DAYS:
        return None
    p = port_daily[:n]
    b = bench_daily[:n]
    mp = _mean(p)
    mb = _mean(b)
    cov = 0.0
    var_b = 0.0
    for i in range(n):
        dp = p[i] - mp
        db = b[i] - mb
        cov += dp * db
        var_b += db * db
    if var_b < 1e-18:
        return None
    return cov / var_b


def information_ratio_from_daily(
    port_daily: Sequence[float], bench_daily: Sequence[float]
) -> float | None:
    """Annualized IR: mean(Rp-Rb) / sample std(Rp-Rb) * sqrt(252)."""
    n = min(len(port_daily), len(bench_daily))
    if n < MIN_OVERLAP_DAYS:
        return None
    active = [port_daily[i] - bench_daily[i] for i in range(n)]
    te = _sample_std(active)
    if te < 1e-12:
        return None
    return (_mean(active) / te) * math.sqrt(TRADING_DAYS)


def _cumulative_to_daily(cum: Sequence[float]) -> list[float]:
    out: list[float] = []
    for i in range(1, len(cum)):
        prev = 1 + cum[i - 1] / 100
        cur = 1 + cum[i] / 100
        if prev > 0:
            out.append(cur / prev - 1)
    return out


def relative_metrics_from_return_series(
    portfolio_return_pct: float | None,
    benchmark_return_pct: float | None,
    portfolio_cumulative_pct: Sequence[float],
    benchmark_cumulative_pct: Sequence[float],
) -> RelativeMetrics:
    """Relative metrics from aligned cumulative-return series rebased to 0%."""
    excess = (
        portfolio_return_pct - benchmark_return_pct
        if portfolio_return_pct is not None and benchmark_return_pct is not None
        else None
    )
    port_daily = _cumulative_to_daily(portfolio_cumulative_pct)
    bench_daily = _cumulative_to_daily(benchmark_cumulative_pct)
    beta = ols_beta(port_daily, bench_daily)
    alpha = (
        portfolio_return_pct - beta * benchmark_return_pct
        if beta is not None
        and portfolio_return_pct is not None
        and benchmark_return_pct is not None
        else None
    )
    return RelativeMetrics(
        excess_return_pct=excess,
        relative_gain_pct=excess,
        alpha_pct=alpha,
        information_ratio=information_ratio_from_daily(port_daily, bench_daily),
    )
