"""digiquant stats package — honesty envelope (#4828) and NAV risk metrics."""

from __future__ import annotations

from .honesty import (
    DISCLAIMER,
    REFUSE_FLOOR,
    WARN_FLOOR,
    Z_95,
    GuardResult,
    HalfStats,
    HonestRate,
    HonestRateBlock,
    StabilitySplit,
    Wilson,
    apply_guards,
    format_honest_rate,
    honest_rate,
    stability_split,
    wilson,
)
from .nav_risk import (
    MIN_NAV_HISTORY_ROWS,
    TRADING_DAYS_PER_YEAR,
    NavRiskMetrics,
    annualized_sharpe,
    annualized_volatility_pct,
    daily_simple_returns,
    max_drawdown_pct,
    nav_risk_metrics,
)
from .series import normalize_series

__all__ = [
    "DISCLAIMER",
    "MIN_NAV_HISTORY_ROWS",
    "REFUSE_FLOOR",
    "TRADING_DAYS_PER_YEAR",
    "WARN_FLOOR",
    "Z_95",
    "GuardResult",
    "HalfStats",
    "HonestRate",
    "HonestRateBlock",
    "NavRiskMetrics",
    "StabilitySplit",
    "Wilson",
    "annualized_sharpe",
    "annualized_volatility_pct",
    "apply_guards",
    "daily_simple_returns",
    "format_honest_rate",
    "honest_rate",
    "max_drawdown_pct",
    "nav_risk_metrics",
    "normalize_series",
    "stability_split",
    "wilson",
]
