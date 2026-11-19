"""Candidates from registered families x bounded grids, capped per instrument.

Offline by construction: the only inputs are the instrument list and a grid map
(the calibrated parameters by default, read from ``strategies/calibrations.json``).
Nothing here reads bars, the network or a broker.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping

from pydantic import BaseModel, Field

from .contracts import SetupCandidate

DEFAULT_CALIBRATIONS = Path(__file__).resolve().parent.parent / "strategies" / "calibrations.json"


class GenerationReport(BaseModel):
    candidates: list[SetupCandidate] = Field(default_factory=list)
    capped: dict[str, int] = Field(default_factory=dict)
    total_before_cap: int = 0
    calibration_window: str | None = None
    """The span the calibrated parameters were fit on, when the source records it.

    `None` means unrecorded, which is the honest answer for a grid handed in as a
    plain mapping: a candidate whose parameters were fit over a window that
    includes the held-out half has a holdout in name only, and that cannot be
    detected after the fact.
    """


def load_grids(path: str | Path | None = None) -> dict[str, list[dict[str, float]]]:
    """One grid point per calibrated family: the calibrated parameters themselves.

    A calibration file is a mapping of family -> flat parameter dict. The first
    slice uses the calibrated point; a caller may pass an explicit, larger grid.
    """
    source = Path(path) if path is not None else DEFAULT_CALIBRATIONS
    if not source.exists():
        raise FileNotFoundError(
            f"no calibration file at {source}; pass grids= explicitly rather than "
            "generating zero candidates"
        )
    raw = json.loads(source.read_text(encoding="utf-8"))
    grids: dict[str, list[dict[str, float]]] = {}
    for family, params in raw.items():
        if isinstance(params, dict):
            point = {k: v for k, v in params.items() if isinstance(v, (int, float))}
            if params.get("direction") in ("long", "short"):
                point["direction"] = params["direction"]
            grids[family] = [point]
    return grids


def _direction_for(family: str, raw: Mapping[str, object]) -> str:
    # Read the side from the raw point, before numeric coercion: `direction` is a
    # string and `float()` would either crash or be dropped. A family that states
    # its side keeps it; otherwise the name decides (`*short*`), else long.
    stated = raw.get("direction")
    if stated in ("long", "short"):
        return str(stated)
    if "short" in family:
        return "short"
    return "long"


def generate_candidates(
    instruments: Iterable[str],
    *,
    grids: Mapping[str, list[dict[str, float]]] | None = None,
    cap_per_instrument: int = 8,
) -> GenerationReport:
    grid_map = dict(grids) if grids is not None else load_grids()
    if not grid_map:
        raise ValueError("no strategies to generate from: the grid map is empty")
    report = GenerationReport()

    for instrument in instruments:
        produced: list[SetupCandidate] = []
        for family in sorted(grid_map):
            for index, params in enumerate(grid_map[family]):
                direction = _direction_for(family, params)
                cleaned = {
                    k: float(v)
                    for k, v in sorted(params.items())
                    if isinstance(v, (int, float)) and k != "direction"
                }
                produced.append(
                    SetupCandidate(
                        candidate_id=f"{instrument}:{family}:{index}",
                        instrument=instrument,
                        family=family,
                        direction=direction,  # type: ignore[arg-type]
                        params=cleaned,
                    )
                )
        report.total_before_cap += len(produced)
        kept = produced[:cap_per_instrument]
        dropped = len(produced) - len(kept)
        if dropped:
            report.capped[instrument] = dropped
        report.candidates.extend(kept)

    return report
