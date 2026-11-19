"""Resolve a suggestion against later bars.

Rules, in order:
  * bar dates are normalised to ``date`` before any comparison, so a ``datetime``
    (or a pandas Timestamp) on the run date can never read as "after" it;
  * bars on or before ``run_date`` never fill a suggestion (same-run exclusion);
  * no eligible bar -> ``pending``;
  * the first eligible bar fills at its close; a stop or a target on the wrong
    side of that fill is a malformed suggestion and is refused, not resolved;
  * that bar and each later one is checked against the stop and then the target;
  * a bar with no close is skipped and does not advance ``as_of``; a close that
    is not finite is an error, never a stored NaN;
  * an open position that touches neither is ``unresolved``, not a guess.

Close-only: stop and target are tested against the bar close, not the intrabar
high or low. A suggestion that would have been stopped intraday shows as open
until the close crosses, which is the conservative reading of the data we have.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Mapping, Sequence

from .contracts import SuggestionOutcome, TradeSuggestion


def _field(bar: Any, name: str) -> Any:
    if isinstance(bar, Mapping):
        return bar.get(name)
    return getattr(bar, name, None)


def as_date(value: Any) -> date:
    """A ``date`` from a date, a datetime/Timestamp, or an ISO date string."""
    if value is None:
        raise ValueError("bar has no date")
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    # pandas.Timestamp and other datetime-likes expose .date()
    to_date = getattr(value, "date", None)
    if callable(to_date):
        result = to_date()
        if isinstance(result, date):
            return result
    text = str(value).strip()
    try:
        return date.fromisoformat(text[:10])
    except ValueError as exc:
        raise ValueError(f"unparseable bar date {text!r}; expected an ISO date") from exc


def _close(bar: Any) -> float | None:
    value = _field(bar, "close")
    if value is None:
        return None
    close = float(value)
    if not math.isfinite(close):
        raise ValueError(f"non-finite close {value!r}; a price that is not a number is not a price")
    return close


def _pending(suggestion: TradeSuggestion, as_of: str | None) -> SuggestionOutcome:
    return SuggestionOutcome(suggestion_id=suggestion.suggestion_id, status="pending", as_of=as_of)


def _check_levels(suggestion: TradeSuggestion, entry_fix: float) -> None:
    long_side = suggestion.direction == "long"
    stop = suggestion.stop
    if stop is not None:
        wrong = stop >= entry_fix if long_side else stop <= entry_fix
        if wrong:
            raise ValueError(
                f"stop {stop} is on the wrong side of the fill {entry_fix} for a "
                f"{suggestion.direction} suggestion"
            )
    for target in suggestion.targets:
        wrong = target <= entry_fix if long_side else target >= entry_fix
        if wrong:
            raise ValueError(
                f"target {target} is on the wrong side of the fill {entry_fix} for a "
                f"{suggestion.direction} suggestion"
            )


def resolve(
    suggestion: TradeSuggestion,
    bars: Sequence[Any],
    *,
    run_date: str,
) -> SuggestionOutcome:
    run_day = as_date(run_date)
    dated = [(as_date(_field(bar, "date")), bar) for bar in bars]
    dated.sort(key=lambda row: row[0])

    eligible = [(day, bar) for day, bar in dated if day > run_day]
    if not eligible:
        return _pending(suggestion, dated[-1][0].isoformat() if dated else None)

    entry_day, entry_bar = eligible[0]
    entry_fix = _close(entry_bar)
    if entry_fix is None:
        return _pending(suggestion, entry_day.isoformat())

    _check_levels(suggestion, entry_fix)

    long_side = suggestion.direction == "long"
    stop = suggestion.stop
    targets = suggestion.targets
    last_examined = entry_day.isoformat()

    for day, bar in eligible:
        close = _close(bar)
        if close is None:
            continue
        last_examined = day.isoformat()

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
                as_of=last_examined,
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
                    as_of=last_examined,
                )

    return SuggestionOutcome(
        suggestion_id=suggestion.suggestion_id,
        status="unresolved",
        entry_fix=entry_fix,
        as_of=last_examined,
    )
