"""The slice end to end, offline: generate -> evaluate -> select -> ledger -> resolve.

This is the acceptance run from plan §15.3: three instruments x every registered
family gives N candidates and exactly one suggestion or 'no setup' per
instrument; a rerun writes nothing; a changed payload under the same id is
refused; every candidate resolves on later bars.
"""

import pytest
from digiquant.models import BacktestResult
from digiquant.trading.contracts import ScoreTerms
from digiquant.trading.evaluate import evaluate
from digiquant.trading.generate import generate_candidates
from digiquant.trading.ledger import Ledger, LedgerConflict
from digiquant.trading.resolve import resolve
from digiquant.trading.select import select

pytestmark = pytest.mark.unit

INSTRUMENTS = ["BTC-USD", "AAPL", "NVDA"]
GRIDS = {
    "rsi_meanrev": [
        {"rsi_length": 14, "entry": 100.0, "stop": 95.0, "target": 110.0},
        {"rsi_length": 21, "entry": 100.0, "stop": 95.0, "target": 110.0},
    ],
    "trend_follow": [{"ma_length": 50, "entry": 100.0, "stop": 95.0, "target": 110.0}],
}


def _runner(trades: int):
    def run(bars, params, direction):
        return BacktestResult(
            run_id="r1",
            strategy_name="slice",
            symbols=list(INSTRUMENTS),
            start_time="2026-01-01",
            end_time="2026-06-01",
            total_pnl=1.0,
            total_return_pct=0.5,
            sharpe_ratio=0.9,
            max_drawdown_pct=-2.0,
            num_trades=trades,
        )

    return run


def test_the_whole_slice_runs_offline_and_is_idempotent() -> None:
    report = generate_candidates(INSTRUMENTS, grids=GRIDS, cap_per_instrument=10)
    assert len(report.candidates) == len(INSTRUMENTS) * 3

    evals = {
        c.candidate_id: evaluate(c, bars=list(range(40)), runner=_runner(40))
        for c in report.candidates
    }
    selections = select(report.candidates, evals, run_date="2026-11-19")

    assert len(selections) == len(INSTRUMENTS)
    for s in selections:
        assert s.suggestion is not None  # every instrument has a passing candidate here
        assert s.suggestion.disclaimer.startswith("Research and paper only")

    ledger = Ledger()
    for c in report.candidates:
        ledger.record(c)
    for s in selections:
        ledger.record(s.suggestion)

    before = len(ledger.entries("candidate")) + len(ledger.entries("suggestion"))
    for c in report.candidates:
        assert ledger.record(c) == "noop"
    assert len(ledger.entries("candidate")) + len(ledger.entries("suggestion")) == before

    changed = report.candidates[0].model_copy(update={"params": {"rsi_length": 99}})
    with pytest.raises(LedgerConflict):
        ledger.record(changed)

    bars = {
        c.instrument: [
            {"date": "2026-11-19", "close": 100.0},
            {"date": "2026-11-20", "close": 101.0},
            {"date": "2026-11-21", "close": 120.0},
        ]
        for c in report.candidates
    }
    for s in selections:
        out = resolve(s.suggestion, bars[s.instrument], run_date="2026-11-19")
        assert out.status == "resolved"
        assert out.hit is True


def test_a_refusing_runner_produces_no_setup_not_a_suggestion() -> None:
    report = generate_candidates(["BTC-USD"], grids=GRIDS, cap_per_instrument=10)
    evals = {
        c.candidate_id: evaluate(c, bars=list(range(6)), runner=_runner(6))
        for c in report.candidates
    }
    picked = select(report.candidates, evals, run_date="2026-11-19")[0]
    assert picked.suggestion is None
    assert picked.reason.startswith("no setup")


def test_the_reason_line_reads_from_the_terms() -> None:
    report = generate_candidates(["BTC-USD"], grids=GRIDS, cap_per_instrument=10)
    evals = {
        c.candidate_id: evaluate(c, bars=list(range(40)), runner=_runner(40))
        for c in report.candidates
    }
    terms = {c.candidate_id: ScoreTerms.of(0.5, 0.2, 0.3) for c in report.candidates}
    picked = select(report.candidates, evals, run_date="2026-11-19", terms=terms)[0]
    assert picked.reason.startswith("chosen on")
    assert "trend 0.50" in picked.reason
