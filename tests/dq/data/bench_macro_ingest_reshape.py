"""Benchmark for the macro_ingest yfinance reshape (perf leaf R1).

pytest-benchmark is not in the digiquant dev deps, so this is a plain
``timeit`` script. It times the RECORDED pre-refactor loop
(``tests/dq/data/_macro_ingest_reshape_reference.py``) against the CURRENT
module implementation on the live payload shapes:

* candles 5m/60d  x 7 FX symbols  — the ``prices-fx-candles`` job that runs
  every 2 h on weekdays (~17,280 rows x 7 symbols x 4 OHLC fields
  ≈ 490k chained-``.iloc`` cell reads per run in the old code),
* daily   730d    x 7 FX symbols  — the ``fetch-macro`` / ``fetch_fx_yahoo``
  payload.

Run from the repo root:

    uv run --frozen --package digiquant python tests/dq/data/bench_macro_ingest_reshape.py
    uv run --frozen --package digiquant python tests/dq/data/bench_macro_ingest_reshape.py --quick

No network: fixtures are built locally. Prints before/after timings and the
speedup; it asserts nothing (it is a measurement, not a gate — the parity
gate lives in test_macro_ingest_reshape_parity.py).
"""

from __future__ import annotations

import argparse
import sys
import timeit
from pathlib import Path

import numpy as np
import pandas as pd

# allow running as a plain script (pytest gets this from pytest.ini's pythonpath)
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from digiquant.data.prices import macro_ingest as mi

from tests.dq.data._macro_ingest_reshape_reference import (
    _ref_yahoo_fx_candles_pandas_to_long,
    _ref_yahoo_fx_pandas_to_long,
)

SYMBOLS = list(mi.YAHOO_FX_DEFAULT)  # the 7 default Yahoo FX pairs
OHLC = ["Open", "High", "Low", "Close"]


def _candles_frame(rows: int, symbols: list[str], seed: int = 20261201) -> pd.DataFrame:
    """yfinance 5m/60d-shaped frame: tz-aware index, (field, ticker) columns."""
    idx = pd.date_range("2026-10-01 00:00", periods=rows, freq="5min", tz="UTC", name="Datetime")
    cols = pd.MultiIndex.from_product([OHLC + ["Volume"], symbols], names=["Price", "Ticker"])
    rng = np.random.default_rng(seed)
    data = 1.0 + rng.random((rows, len(cols)))
    df = pd.DataFrame(data, index=idx, columns=cols)
    # ~1% missing cells, like holidays/halts/trailing partial candle
    mask = rng.random((rows, len(cols))) < 0.01
    return df.mask(mask)


def _daily_frame(rows: int, symbols: list[str], seed: int = 20261202) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=rows, freq="B", tz="UTC", name="Date")
    cols = pd.MultiIndex.from_product([OHLC + ["Volume"], symbols], names=["Price", "Ticker"])
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(100.0 + rng.random((rows, len(cols))), index=idx, columns=cols)
    mask = rng.random((rows, len(cols))) < 0.02
    return df.mask(mask)


def _bench(fn, frame, symbols, *, number: int, repeat: int) -> tuple[float, float]:
    timings = timeit.repeat(lambda: fn(frame.copy(), list(symbols)), number=number, repeat=repeat)
    return min(timings) / number, sorted(timings)[len(timings) // 2] / number


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--quick", action="store_true", help="small shapes (smoke, not the real payload)"
    )
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--number", type=int, default=1)
    args = ap.parse_args()

    candle_rows = 480 if args.quick else 60 * 24 * 12  # 5m bars over 60d = 17,280
    daily_rows = 60 if args.quick else 730

    cases = [
        (
            "candles 5m/60d x7",
            _candles_frame(candle_rows, SYMBOLS),
            SYMBOLS,
            _ref_yahoo_fx_candles_pandas_to_long,
            mi._yahoo_fx_candles_pandas_to_long,
        ),
        (
            "daily   730d  x7",
            _daily_frame(daily_rows, SYMBOLS),
            SYMBOLS,
            _ref_yahoo_fx_pandas_to_long,
            mi._yahoo_fx_pandas_to_long,
        ),
    ]

    print(
        f"{'shape':<18} {'rows':>7} {'cells':>9} | {'before(s)':>10} {'after(s)':>9} {'speedup':>8}"
    )
    for name, frame, symbols, ref_fn, new_fn in cases:
        n_rows = len(frame)
        n_cells = n_rows * len(symbols) * (4 if "candles" in name else 1)
        b_min, b_med = _bench(ref_fn, frame, symbols, number=args.number, repeat=args.repeat)
        a_min, a_med = _bench(new_fn, frame, symbols, number=args.number, repeat=args.repeat)
        print(
            f"{name:<18} {n_rows:>7} {n_cells:>9} | {b_min:>10.4f} {a_min:>9.4f} "
            f"{b_min / a_min:>7.1f}x   (median {b_med:.4f}s -> {a_med:.4f}s)"
        )
    print("before = recorded chained-.iloc loop, after = current module implementation")


if __name__ == "__main__":
    main()
