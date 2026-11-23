"""Regression: a second real Nautilus backtest must not kill the process (#297).

NautilusTrader initialises its Rust logging once per interpreter (#1389): a
second ``BacktestEngine`` used to abort the process with

    panicked at crates/common/src/ffi/logging.rs:198:14:
    Failed to initialize logging: attempted to set a logger after the logging
    system was already initialized

These tests intentionally run more than one engine in ONE pytest process and
assert the process survives with a real result each time. They are the guard
for the spawned-child isolation in ``nautilus_runner._run_backtest_ohlcv``; a
regression here does not fail an assertion, it takes the interpreter down, so
the second test simply never reports.

Deliberately NOT marked ``SKIP_NATIVE_CRASH``: that marker exists because of
this exact defect, and this file is the evidence it is fixed.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

pytest.importorskip("nautilus_trader")

from digiquant.backtest import clear_backtest_cache, run_backtest
from digiquant.data.loader import generate_synthetic_ohlcv


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch: pytest.MonkeyPatch):
    """Each call must build a real engine; a cache hit would hide the defect.

    The dq conftest opts the suite into the in-process path so engine mocks
    work; this file is the guard for the production path, so it removes that
    opt-out and lets the runner spawn a child per engine, as it does in the
    server.
    """
    monkeypatch.delenv("DIGIQUANT_BACKTEST_CHILD", raising=False)
    clear_backtest_cache()
    yield
    clear_backtest_cache()


@pytest.mark.unit
class TestTwoBacktestsInOneProcess:
    def test_two_different_strategies_run_back_to_back(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            generate_synthetic_ohlcv(["AAPL"], freq="1d").write_csv(Path(tmp) / "AAPL.csv")

            first = run_backtest(strategy_name="ema_cross", symbols=["AAPL"], data_dir=tmp)
            second = run_backtest(strategy_name="macd_trend", symbols=["AAPL"], data_dir=tmp)

        assert first.success, f"first backtest failed: status={first.status}"
        assert first.run_id.startswith("nautilus-")
        assert second.success, f"second backtest failed: status={second.status}"
        assert second.run_id.startswith("nautilus-")
        assert second.run_id != first.run_id

    def test_multi_symbol_run_builds_several_engines_in_one_process(self) -> None:
        """The multi-symbol path loops one engine per symbol; both must survive."""
        with tempfile.TemporaryDirectory() as tmp:
            for symbol in ("AAPL", "MSFT"):
                generate_synthetic_ohlcv([symbol], freq="1d").write_csv(Path(tmp) / f"{symbol}.csv")

            result = run_backtest(
                strategy_name="ema_cross",
                symbols=["AAPL", "MSFT"],
                data_dir=tmp,
            )

        assert result.success, f"multi-symbol backtest failed: status={result.status}"
        assert result.run_id.startswith("multi-")
        assert set(result.per_symbol_pnl) == {"AAPL", "MSFT"}
