"""NAV-series risk kernel: Sharpe, volatility and max drawdown on daily accounting NAV.

Ownership and boundaries:

1. This module is the single owner of ``portfolio_metrics`` Sharpe, volatility and
   max drawdown computed on a daily accounting NAV series.
2. Strategy and tearsheet KPIs belong to ``nautilus_runner._balance_path_metrics``.
   That path uses ddof=1 and an irregular-time scaler over a per-fill balance path,
   so its conventions differ from this module on purpose. Here the std is the
   population std (ddof=0) and a flat series gives a Sharpe of ``0.0``, which is the
   stored ``portfolio_metrics`` contract. The Decimal
   ``dashboard.replay.models.max_drawdown_from_nav_path`` is hashed replay evidence
   and is a separate boundary too.
3. Live and persisted house-book KPIs (continuity, since-inception, β/α/IR) live in
   ``digiquant.stats.continuity`` / ``relative`` / ``book_kpis``; they never call
   this module and this module never calls them.

Units: Sharpe is dimensionless and annualized (sqrt(252)); volatility is in percent,
annualized; max drawdown is a negative percent (<= 0, so ``-15.0`` means -15%), the
same sign convention as ``BacktestResult.max_drawdown_pct``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel, ConfigDict

TRADING_DAYS_PER_YEAR: Final[int] = 252
MIN_NAV_HISTORY_ROWS: Final[int] = 20

_STORAGE_DP: Final[int] = 6


class NavRiskMetrics(BaseModel):
    """Risk metrics for a NAV series, rounded to the storage precision (6 dp)."""

    model_config = ConfigDict(frozen=True)

    sharpe: float
    volatility_pct: float
    max_drawdown_pct: float


def daily_simple_returns(navs: Sequence[float]) -> list[float]:
    """Return ``(n[i] - n[i-1]) / n[i-1]`` for each i >= 1 where ``n[i-1] > 0``.

    Pairs with a non-positive prior NAV are skipped rather than raising.
    """
    returns: list[float] = []
    for prev, cur in zip(navs, navs[1:], strict=False):
        if prev > 0:
            returns.append((cur - prev) / prev)
    return returns


def _pop_std(returns: Sequence[float]) -> float:
    mean = sum(returns) / len(returns)
    return math.sqrt(sum((r - mean) ** 2 for r in returns) / len(returns))


def annualized_sharpe(returns: Sequence[float]) -> float | None:
    """Annualized Sharpe: ``mean / pop_std * sqrt(252)``, unrounded.

    ``None`` below 2 returns; ``0.0`` when the dispersion is zero (legacy storage contract).
    """
    if len(returns) < 2:
        return None
    std = _pop_std(returns)
    if std == 0:
        return 0.0
    return sum(returns) / len(returns) / std * math.sqrt(TRADING_DAYS_PER_YEAR)


def annualized_volatility_pct(returns: Sequence[float]) -> float | None:
    """Annualized volatility in percent: ``pop_std * sqrt(252) * 100``, unrounded."""
    if len(returns) < 2:
        return None
    return _pop_std(returns) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100.0


def max_drawdown_pct(values: Sequence[float]) -> float | None:
    """Worst running-peak drawdown as a negative percent (<= 0), unrounded.

    Only points with a positive running peak count. ``None`` for an empty sequence,
    ``0.0`` for a single point.
    """
    if not values:
        return None
    peak = values[0]
    worst = 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, (v - peak) / peak * 100.0)
    return worst


def nav_risk_metrics(
    navs: Sequence[float], *, min_rows: int = MIN_NAV_HISTORY_ROWS
) -> NavRiskMetrics | None:
    """Gated aggregate over a NAV series, rounded to 6 dp.

    ``None`` when there are fewer than ``min_rows`` points, when any NAV is non-finite,
    or when fewer than 2 usable returns remain. Drawdown is taken over ``navs``.
    """
    if len(navs) < min_rows or not all(math.isfinite(n) for n in navs):
        return None
    returns = daily_simple_returns(navs)
    sharpe = annualized_sharpe(returns)
    vol = annualized_volatility_pct(returns)
    dd = max_drawdown_pct(navs)
    if sharpe is None or vol is None or dd is None:
        return None
    return NavRiskMetrics(
        sharpe=round(sharpe, _STORAGE_DP),
        volatility_pct=round(vol, _STORAGE_DP),
        max_drawdown_pct=round(dd, _STORAGE_DP),
    )
