"""Resolve a suggestion against later bars.

Rules, in order:
  * bars on or before ``run_date`` are the run's own and never fill it
    (same-run exclusion);
  * no eligible bar -> ``pending``;
  * the first eligible bar fills at its close, and a stop on the wrong side of
    that fill is a malformed suggestion, refused rather than resolved;
  * that bar and each later one is checked against stop and target;
  * an open position that touches neither is ``unresolved``, not a guess;
  * a bar with no close is skipped and does not advance ``as_of``.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .contracts import SuggestionOutcome, TradeSuggestion


def _field(bar: Any, name: str) -> Any:
    if isinstance(bar, Mapping):
        return bar.get(name)
    return getattr(bar, name, None)


def _pending(suggestion: TradeSuggestion, as_of: str | None) -> SuggestionOutcome:
    return SuggestionOutcome(suggestion_id=suggestion.suggestion_id, status="pending", as_of=as_of)


def resolve(
    suggestion: TradeSuggestion,
    bars: Sequence[Any],
    *,
    run_date: str,
) -> SuggestionOutcome:
    dated = [(_field(bar, "date"), bar) for bar in bars if _field(bar, "date") is not None]
    dated.sort(key=lambda row: str(row[0]))

    eligible = [(str(date), bar) for date, bar in dated if str(date) > run_date]
    if not eligible:
        return _pending(suggestion, str(dated[-1][0]) if dated else None)

    entry_date, entry_bar = eligible[0]
    entry_fix = _field(entry_bar, "close")
    if entry_fix is None:
        return _pending(suggestion, entry_date)

    long_side = suggestion.direction == "long"
    stop = suggestion.stop
    if stop is not None and (
        (long_side and stop >= entry_fix) or (not long_side and stop <= entry_fix)
    ):
        raise ValueError(
            f"stop {stop} is on the wrong side of the fill {entry_fix} for a "
            f"{suggestion.direction} suggestion"
        )

    targets = suggestion.targets
    last_examined = entry_date

    for date, bar in [(entry_date, entry_bar), *eligible[1:]]:
        close = _field(bar, "close")
        if close is None:
            continue
        last_examined = date

        if stop is not None and (
            (long_side and close <= stop) or (not long_side and close >= stop)
        ):
            move = (close - entry_fix) / entry_fix
            return SuggestionOutcome(
                suggestion_id=suggestion.suggestion_id,
                status="resolved",
                entry_fix=entry_fix,
                exit_fix=close,
                ret=(move if long_side else -move),
                hit=False,
                as_of=date,
            )

        if targets:
            target = max(targets) if long_side else min(targets)
            if (long_side and close >= target) or (not long_side and close <= target):
                move = (close - entry_fix) / entry_fix
                return SuggestionOutcome(
                    suggestion_id=suggestion.suggestion_id,
                    status="resolved",
                    entry_fix=entry_fix,
                    exit_fix=close,
                    ret=(move if long_side else -move),
                    hit=True,
                    as_of=date,
                )

    return SuggestionOutcome(
        suggestion_id=suggestion.suggestion_id,
        status="unresolved",
        entry_fix=entry_fix,
        as_of=last_examined,
    )
