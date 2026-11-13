"""Shared KPI-kernel fixtures (digiquant.stats), mirroring the Vitest builders."""

from __future__ import annotations

from datetime import date, timedelta

from digiquant.stats.continuity import NavPoint
from digiquant.stats.relative import BenchmarkPoint

_SEAM_SOURCE = "legacy_nav_history"

#: DIG-2801 fixture: level jumps between rows that day returns do not carry.
SEAM_NAV: list[NavPoint] = [
    NavPoint(date="2026-09-01", nav=100, day_return_pct=None, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-02", nav=104.93, day_return_pct=0.004, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-08", nav=108.55, day_return_pct=0.001, source=_SEAM_SOURCE),
    NavPoint(date="2026-09-30", nav=121.85, day_return_pct=0.002, source=_SEAM_SOURCE),
    NavPoint(date="2026-10-01", nav=121.85, day_return_pct=None, source=_SEAM_SOURCE),
]


def aligned_series(days: int) -> tuple[list[NavPoint], list[BenchmarkPoint]]:
    """Weekday NAV and benchmark series; same operations as the Vitest ``buildAlignedSeries``."""
    nav = 100.0
    price = 500.0
    navs: list[NavPoint] = []
    bench: list[BenchmarkPoint] = []
    for i in range(days):
        d = date(2026, 6, 1) + timedelta(days=i)
        if d.weekday() >= 5:
            continue
        nav *= 1 + 0.001 + (i % 5) * 0.0002
        price *= 1 + 0.0005 + (i % 7) * 0.0001
        navs.append(NavPoint(date=d.isoformat(), nav=nav))
        bench.append(BenchmarkPoint(date=d.isoformat(), price=price))
    return navs, bench


def aligned_navs(days: int) -> list[NavPoint]:
    """NAV half of :func:`aligned_series`."""
    return aligned_series(days)[0]


def _persisted_seam_nav_rows() -> list[NavPoint]:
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


def persisted_seam_navs() -> list[NavPoint]:
    """``aligned_navs(60)``: rows 0..7 legacy, rows 8.. finalized at 1.1x with a seam on row 8."""
    return persisted_seam_series()[0]


def persisted_seam_series() -> tuple[list[NavPoint], list[BenchmarkPoint]]:
    """Persisted-seam NAV rows paired with the ``aligned_series(60)`` benchmark."""
    return _persisted_seam_nav_rows(), aligned_series(60)[1]
