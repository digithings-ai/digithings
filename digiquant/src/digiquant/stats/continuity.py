"""House-book NAV continuity chain (owner of the base-100 index).

This module owns the continuity chain previously split between perf-math
``continuityIndexSeries`` and contract ``chainNavContinuity``, plus the seam
helpers from contract ``accounting-views`` / ``performance-ssot``.

Float parity rule: results must match the TypeScript kernel float for float, so
every accumulation is an explicit left-to-right loop (``index *= ...``) and
results are never rounded. Stdlib ``math`` and Pydantic v2 only.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, StringConstraints

#: A daily step beyond this is a basis/funding artifact, not a return.
CONTINUITY_MAX_STEP_PCT: Final[float] = 25.0
#: Widest calendar gap over which a level ratio still counts as a day return.
MAX_DAY_RETURN_GAP_DAYS: Final[int] = 4
#: Tolerance for "the book is seeded at base 100".
BASE100_EPS: Final[float] = 0.01

IsoDate = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


class NavPoint(BaseModel):
    """One NAV row of the stitched accounting series."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)

    date: IsoDate
    nav: float
    day_return_pct: float | None = None
    source: str | None = None
    series_seam: bool | None = None


def is_nav_series_seam(row: NavPoint, prev_source: str | None) -> bool:
    """True when ``row`` starts a new source run (explicit flag or source flip)."""
    if row.series_seam is True:
        return True
    if prev_source is None:
        return False
    return row.source is not None and row.source != prev_source


def find_nav_series_seams(rows: Sequence[NavPoint]) -> list[str]:
    """Dates (ascending) where the stitched series flips source."""
    seams: list[str] = []
    started = False
    prev_source: str | None = None
    for row in sorted(rows, key=lambda r: r.date):
        if started and is_nav_series_seam(row, prev_source):
            seams.append(row.date)
        started = True
        prev_source = row.source
    return seams


def current_nav_run(rows: Sequence[NavPoint]) -> list[NavPoint]:
    """Rows of the most recent source run; the full sorted series if no seam."""
    if not rows:
        return []
    ordered = sorted(rows, key=lambda r: r.date)
    seams = find_nav_series_seams(ordered)
    if not seams:
        return ordered
    last = seams[-1]
    current = [r for r in ordered if r.date >= last]
    return current or ordered


def continuity_step_pct(row: NavPoint, previous: NavPoint | None) -> float:
    """One chain step in percentage points; 0.0 across a seam or an implausible move."""
    daily = row.day_return_pct
    if daily is not None and math.isfinite(daily):
        return daily if abs(daily) <= CONTINUITY_MAX_STEP_PCT else 0.0
    prev_source = previous.source if previous is not None else None
    if previous is not None and not is_nav_series_seam(row, prev_source) and previous.nav > 0:
        level = (row.nav / previous.nav - 1) * 100
        if math.isfinite(level) and abs(level) <= CONTINUITY_MAX_STEP_PCT:
            return level
    return 0.0


def continuity_index_series(rows: Sequence[NavPoint]) -> list[NavPoint]:
    """Base-100 continuity index; output points carry only ``date`` and ``nav``."""
    ordered = sorted(
        (r for r in rows if math.isfinite(r.nav) and r.nav > 0),
        key=lambda r: r.date,
    )
    if not ordered:
        return []
    out = [NavPoint(date=ordered[0].date, nav=100.0)]
    index = 100.0
    for i in range(1, len(ordered)):
        index *= 1 + continuity_step_pct(ordered[i], ordered[i - 1]) / 100
        out.append(NavPoint(date=ordered[i].date, nav=index))
    return out


def since_inception_pct_from_nav(first_nav: float, last_nav: float) -> float | None:
    """Since-inception percent from NAV levels; ``None`` on a bad base or tip."""
    if not first_nav > 0 or not math.isfinite(last_nav):
        return None
    return (last_nav / first_nav - 1) * 100


def inception_sign_agrees_with_base100(first_nav: float, last_nav: float, since_pct: float) -> bool:
    """When seeded at base 100, since-inception sign must match the index side of 100."""
    if abs(first_nav - 100) >= BASE100_EPS:
        return True
    if abs(last_nav - 100) < BASE100_EPS:
        return abs(since_pct) < BASE100_EPS
    if last_nav > 100:
        return since_pct > 0
    if last_nav < 100:
        return since_pct < 0
    return True


def _calendar_days_between(earlier: str, later: str) -> int | None:
    try:
        return (date.fromisoformat(later) - date.fromisoformat(earlier)).days
    except ValueError:
        return None


def _crosses_nav_seam(tip: NavPoint, prior: NavPoint | None) -> bool:
    if prior is None:
        return False
    if tip.series_seam is True:
        return True
    return tip.source is not None and prior.source is not None and tip.source != prior.source


def derived_day_return_pct(tip: NavPoint, prior: NavPoint | None) -> float | None:
    """Session return for the tip row; ``None`` across a seam or a gap over 4 days."""
    if _crosses_nav_seam(tip, prior):
        return None
    if tip.day_return_pct is not None and math.isfinite(tip.day_return_pct):
        return tip.day_return_pct
    if prior is None or not prior.nav > 0:
        return None
    gap = _calendar_days_between(prior.date, tip.date)
    if gap is None or gap < 1 or gap > MAX_DAY_RETURN_GAP_DAYS:
        return None
    return (tip.nav / prior.nav - 1) * 100
