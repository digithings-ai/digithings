"""digiquant.stats.continuity: base-100 chain, seams, since-inception helpers."""

from __future__ import annotations

import pytest
from digiquant.stats.continuity import (
    NavPoint,
    continuity_index_series,
    continuity_step_pct,
    current_nav_run,
    derived_day_return_pct,
    find_nav_series_seams,
    inception_sign_agrees_with_base100,
    since_inception_pct_from_nav,
)
from pydantic import ValidationError

from tests.dq.kpi_fixtures import SEAM_NAV, persisted_seam_navs

pytestmark = pytest.mark.unit


def test_continuity_index_seeds_100_and_chains_day_returns():
    rows = [
        NavPoint(date="2026-10-01", nav=100),
        NavPoint(date="2026-10-02", nav=101, day_return_pct=1),
        NavPoint(date="2026-10-03", nav=102.01, day_return_pct=1),
    ]
    assert [p.nav for p in continuity_index_series(rows)] == pytest.approx(
        [100.0, 101.0, 102.01], abs=1e-12
    )


def test_continuity_ignores_level_jumps_dig_2801():
    tip = continuity_index_series(SEAM_NAV)[-1].nav
    assert tip == pytest.approx(100.007000140008, abs=1e-9)  # 100*1.00004*1.00001*1.00002


def test_step_clamps_implausible_moves():
    prev = NavPoint(date="2026-01-01", nav=100)
    assert continuity_step_pct(NavPoint(date="2026-01-02", nav=100, day_return_pct=30), prev) == 0.0
    assert continuity_step_pct(NavPoint(date="2026-01-02", nav=130), prev) == 0.0


def test_seam_row_without_day_return_carries_flat():
    prev = NavPoint(date="2026-01-01", nav=100, source="legacy_nav_history")
    row = NavPoint(date="2026-01-02", nav=110, source="finalized_accounting")
    assert continuity_step_pct(row, prev) == 0.0


def test_current_nav_run_starts_at_last_seam():
    run = current_nav_run(persisted_seam_navs())
    assert run[0].date == "2026-06-11" and len(run) == 36


def test_since_inception_and_sign_invariant():
    assert since_inception_pct_from_nav(100, 104.236) == pytest.approx(4.236, abs=1e-9)
    assert since_inception_pct_from_nav(0, 104) is None
    assert inception_sign_agrees_with_base100(100, 98.5, -1.5) is True
    assert inception_sign_agrees_with_base100(100, 98.5, 1.2) is False


def test_derived_day_return_rules():
    a = NavPoint(date="2026-01-02", nav=100)
    b = NavPoint(date="2026-01-05", nav=101)
    assert derived_day_return_pct(b, a) == pytest.approx(1.0, abs=1e-12)  # 3-day gap ok
    assert derived_day_return_pct(NavPoint(date="2026-01-09", nav=101), a) is None  # 7-day gap
    assert (
        derived_day_return_pct(NavPoint(date="2026-01-05", nav=101, day_return_pct=0.5), a) == 0.5
    )
    seam = NavPoint(date="2026-01-05", nav=101, day_return_pct=0.5, series_seam=True)
    assert derived_day_return_pct(seam, a) is None


def test_nav_point_rejects_bad_date_and_nan():
    with pytest.raises(ValidationError):
        NavPoint(date="2026-1-5", nav=1)
    with pytest.raises(ValidationError):
        NavPoint(date="2026-01-05", nav=float("nan"))


def test_iso_date_rejects_unicode_digits():
    with pytest.raises(ValidationError):
        NavPoint(date="２０２６-０６-０１", nav=100)


def test_find_nav_series_seams_on_persisted_seam_fixture():
    assert find_nav_series_seams(persisted_seam_navs()) == ["2026-06-11"]


def test_derived_day_return_none_on_source_flip():
    prior = NavPoint(date="2026-06-01", nav=100, source="legacy_nav_history")
    tip = NavPoint(date="2026-06-02", nav=101, source="finalized_accounting", day_return_pct=1.0)
    assert derived_day_return_pct(tip, prior) is None
