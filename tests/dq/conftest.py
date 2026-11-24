"""digiquant test fixtures.

Isolates the dq test suite from uvloop so NautilusTrader's Rust event loop
cannot conflict with libuv signal handlers. Without this, pytest+uvloop on
Linux triggers SIGABRT (exit 134) inside the Nautilus BacktestEngine — see #42.

Root cause: uvicorn[standard] installs uvloop and sets it as the asyncio
event loop policy at import time on Linux. NautilusTrader's BacktestEngine
registers its own signal handlers (SIGTERM/SIGINT) in C++. When uvloop has
already claimed those handlers, the libuv and Rust runtimes race, producing
an assertion failure → SIGABRT. Forcing the standard asyncio policy for the
dq suite prevents the conflict.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import sys
import tempfile

import pytest

# Shared guard for tests that instantiate a REAL Nautilus engine. NautilusTrader
# initializes its Rust logging once per interpreter (see #1389), so a second real
# engine in the same process aborts (exit 134) regardless of OS. The nautilus lane
# (test-nautilus.yml) runs every dq file in one pytest process, so real-engine
# tests must be skipped there; mocked/non-engine tests still run. See #42.
SKIP_NATIVE_CRASH = pytest.mark.skipif(
    os.environ.get("CI") == "true",
    reason="Real Nautilus engine aborts as a second in-process engine (exit 134) — see #42",
)


@pytest.fixture(autouse=True)
def _in_process_backtests(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep engine mocking possible: run backtests in this process.

    Production isolates every Nautilus engine in a spawned child (#297), so a
    second backtest no longer aborts the process. These unit tests patch engine
    internals (``_build_engine``, ``_extract_perf_stats``), which only exist
    in-process, so the suite opts back into the in-process path. The isolation
    itself is covered by ``tests/dq/test_nautilus_repeat_engine.py``, which
    removes this variable.
    """
    monkeypatch.setenv("DIGIQUANT_BACKTEST_CHILD", "1")


# Skip collection of modules that transitively import nautilus_trader when the
# extra isn't installed (CI excludes [nautilus] due to SIGABRT — see #42).
# Runtime-level `SKIP_NATIVE_CRASH` fires too late; collection must short-circuit.
# Files listed here never run in the plain digiquant lane — any new entry MUST
# also be added to the pytest invocation in .github/workflows/test-nautilus.yml
# and the nautilus_smoke filter in scripts/ci_paths.yaml, or it runs in no CI
# lane at all (#1501).
if importlib.util.find_spec("nautilus_trader") is None:
    collect_ignore = [
        "test_api.py",
        "test_audit.py",
        "test_balance_path_metrics.py",
        "test_backtest.py",
        "test_calibrations_loader.py",
        "test_nautilus_runner.py",
        "test_pipeline_graph.py",
        "test_strategies.py",
        # Spawned tearsheet workers import digiquant.strategies (→ nautilus).
        "test_tearsheet_isolation.py",
        "test_v1_jobs.py",
        # Levels engine Nautilus harness (Track E, #137).
        "data/test_levels_nautilus.py",
    ]


def pytest_configure(config: object) -> None:
    if sys.platform != "win32":
        asyncio.set_event_loop_policy(asyncio.DefaultEventLoopPolicy())


@pytest.fixture(autouse=True)
def _dq_data_root(monkeypatch: pytest.MonkeyPatch) -> None:
    """DIGIQUANT_DATA_ROOT defaults to the shared temp base (REF-4057 batch B).

    Path sinks refuse anything outside DIGIQUANT_DATA_ROOT (REM-055 / REF-4057).
    Defaulting to the temp base keeps every test's sink inside the temp tree
    whether the test uses pytest's ``tmp_path`` (a subdirectory of TMPDIR) or
    stdlib ``tempfile``. A test that needs another root (e.g. packaged fixture
    data) sets the variable later via pytest, so the explicit value wins.
    """
    monkeypatch.setenv("DIGIQUANT_DATA_ROOT", tempfile.gettempdir())
