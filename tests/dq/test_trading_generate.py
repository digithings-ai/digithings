"""Generate: candidates from registered families x bounded grids, capped per instrument."""

import json

import pytest
from digiquant.trading.generate import generate_candidates, load_grids

pytestmark = pytest.mark.unit


def test_every_family_and_grid_point_becomes_one_candidate() -> None:
    report = generate_candidates(
        ["BTC-USD", "AAPL"],
        grids={"a": [{"x": 1}, {"x": 2}], "b": [{"y": 3}]},
        cap_per_instrument=50,
    )
    assert len(report.candidates) == 2 * (2 + 1)
    assert {c.family for c in report.candidates} == {"a", "b"}
    assert report.capped == {}
    assert report.total_before_cap == 6


def test_the_cap_is_per_instrument_and_recorded() -> None:
    report = generate_candidates(
        ["BTC-USD", "AAPL"],
        grids={"a": [{"x": i} for i in range(10)]},
        cap_per_instrument=4,
    )
    assert len(report.candidates) == 8
    assert report.capped == {"BTC-USD": 6, "AAPL": 6}
    assert report.total_before_cap == 20


def test_candidate_ids_are_unique_and_stable() -> None:
    first = generate_candidates(
        ["BTC-USD"], grids={"a": [{"x": 1}, {"x": 2}]}, cap_per_instrument=10
    )
    second = generate_candidates(
        ["BTC-USD"], grids={"a": [{"x": 1}, {"x": 2}]}, cap_per_instrument=10
    )
    ids = [c.candidate_id for c in first.candidates]
    assert len(ids) == len(set(ids))
    assert ids == [c.candidate_id for c in second.candidates]


def test_the_grids_come_from_the_calibration_file_by_default(tmp_path) -> None:
    path = tmp_path / "calibrations.json"
    path.write_text(json.dumps({"fam": {"rsi_length": 14}, "other": {"ma": 50}}), encoding="utf-8")
    grids = load_grids(path)
    assert grids == {"fam": [{"rsi_length": 14}], "other": [{"ma": 50}]}


def test_generation_is_offline_only() -> None:
    """No network client, no supabase, no broker import in the module."""
    from digiquant.trading import generate

    source = open(generate.__file__, encoding="utf-8").read()
    for forbidden in ("requests", "httpx", "supabase", "digiquant.brokers", "digiquant.execution"):
        assert forbidden not in source
