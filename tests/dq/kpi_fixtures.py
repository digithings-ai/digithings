"""Shared KPI-kernel fixtures (digiquant.stats), mirroring the Vitest builders."""

from __future__ import annotations

from datetime import date, timedelta

from digiquant.stats.continuity import NavPoint

_SEAM_SOURCE = "legacy_nav_history"

#: DIG-2801 fixture: level jumps between rows that day returns do not carry.
SEAM_NAV: list[NavPoint] = [
    NavPoint(date="2026-09-01", nav=100, day_return_pct=None, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-02", nav=104.93, day_return_pct=0.004, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-08", nav=108.55, day_return_pct=0.001, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-30", nav=121.85, day_return_pct=0.002, source=_SEAM_SOURCE),
    NavPoint(date="2026-10-01", nav=121.85, day_return_pct=None, source=_SEAM_SOURCE),
]


def aligned_navs(days: int) -> list[NavPoint]:
    """Weekday NAV series; same operations as the Vitest ``buildAlignedSeries`` NAV half."""
    nav = 100.0
    navs: list[NavPoint] = []
    for i in range(days):
        d = date(2026, 6, 1) + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        nav *= 1 + 0.001 + (i % 5) * 0.0002
        navs.append(NavPoint(date=d.isoformat(), nav=nav))
    return navs


def persisted_seam_navs() -> list[NavPoint]:
    """``aligned_navs(60)``: rows 0..7 legacy, rows 8.. finalized at 1.1x with a seam on row 8."""
    out: list[NavPoint] = []
    for i, row in enumerate(aligned_navs(60)):
        if i < 8:
            out.append(row.model_copy(update={"source": "legacy_nav_history"}))
        else:
            out.append(
                row.model_copy(
                    update={
                        "nav": row.nav * 1.1,
                        "source": "finalized_accounting",
                        "series_seam": True if i == 8 else None,
                    }
                )
            )
    return out
