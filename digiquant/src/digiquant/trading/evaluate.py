"""Evaluate a candidate: split, run the engine, apply the honesty floors.

Every reported figure is copied from a ``BacktestResult`` — nothing is derived,
estimated or filled in. The floors are fixed: refuse below ten closed
round trips, warn below thirty, and never present an empty sample as a zero.
"""

from __future__ import annotations

import warnings
from typing import Any, Callable, Sequence

from pydantic import BaseModel, Field

from .contracts import SetupCandidate

FLOOR_REFUSE = 10
FLOOR_WARN = 30

Runner = Callable[[Sequence[Any], dict[str, float], str], Any]


class EngineUnavailable(RuntimeError):
    """No backtest engine ran, so there is no result to report."""


class SideSummary(BaseModel):
    num_trades: int
    total_return_pct: float
    sharpe_ratio: float | None
    max_drawdown_pct: float | None


class Evaluation(BaseModel):
    candidate_id: str
    in_sample: SideSummary
    held_out: SideSummary
    refused: bool = False
    refused_reason: str | None = None
    warn: bool = False
    missing: list[str] = Field(default_factory=list)


def _chronological(bars: Sequence[Any]) -> list[Any]:
    """Order bars by their date when they carry one.

    Splitting by position is only an in-sample/held-out split if the input is in
    time order. Fully dated bars are sorted. A series with no dates at all keeps
    its order (opaque fixtures), and a partly dated one keeps its order with a
    warning: guessing an order there would invent the split it claims to prove.
    """
    keys = [
        getattr(bar, "date", None) if not isinstance(bar, dict) else bar.get("date") for bar in bars
    ]
    if not bars:
        return list(bars)
    dated = [key for key in keys if key is not None]
    if not dated:
        return list(bars)
    if len(dated) != len(keys):
        warnings.warn(
            "bars are only partly dated, so they keep the caller's order; the split "
            "assumes that order is chronological",
            UserWarning,
            stacklevel=2,
        )
        return list(bars)
    return sorted(bars, key=lambda bar: str(bar.get("date") if isinstance(bar, dict) else bar.date))


def _summary(result: Any) -> SideSummary:
    """Copy the figures. A result missing one is an error, never a zero."""
    return SideSummary(
        num_trades=int(result.num_trades),
        total_return_pct=float(result.total_return_pct),
        sharpe_ratio=result.sharpe_ratio,
        max_drawdown_pct=result.max_drawdown_pct,
    )


def evaluate(
    candidate: SetupCandidate,
    bars: Sequence[Any],
    *,
    runner: Runner | None = None,
    split: float = 0.7,
    min_trades: int = FLOOR_REFUSE,
    warn_trades: int = FLOOR_WARN,
) -> Evaluation:
    if not 0.0 < split < 1.0:
        raise ValueError("split must be strictly between 0 and 1")
    if len(bars) < 2:
        raise ValueError("evaluate needs at least two bars to split")

    if runner is None:
        # `run_backtest` takes a data path and a strategy, not a bars slice: calling it
        # here would run the whole file twice, hide the holdout and ignore direction.
        # Wiring the real engine to a split data path is slice 1b, so this refuses
        # rather than report two identical halves as in-sample and held-out.
        raise EngineUnavailable(
            "evaluate() needs a runner: the engine path takes a data path, not a bars "
            "slice, so the split and the direction cannot be honoured here yet"
        )

    bars = _chronological(bars)
    cut = max(1, int(len(bars) * split))
    in_sample_bars = bars[:cut]
    held_out_bars = bars[cut:]

    in_sample = _summary(runner(in_sample_bars, candidate.params, candidate.direction))
    held_out = _summary(runner(held_out_bars, candidate.params, candidate.direction))

    refused = min(in_sample.num_trades, held_out.num_trades) < min_trades
    reason = None
    if refused:
        reason = (
            f"below the floor of {min_trades} closed trades: "
            f"in-sample {in_sample.num_trades}, held-out {held_out.num_trades}"
        )

    return Evaluation(
        candidate_id=candidate.candidate_id,
        in_sample=in_sample,
        held_out=held_out,
        refused=refused,
        refused_reason=reason,
        warn=(not refused) and min(in_sample.num_trades, held_out.num_trades) < warn_trades,
    )
