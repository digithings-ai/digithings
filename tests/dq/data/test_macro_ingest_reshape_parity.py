"""Parity tests for the vectorized macro_ingest yfinance reshape (perf leaf R1).

Runs the CURRENT module implementation
(``digiquant.data.prices.macro_ingest._yahoo_fx_*_pandas_to_long``) and the
RECORDED pre-refactor loop implementation
(``tests/dq/data/_macro_ingest_reshape_reference.py``) on fixed, locally built
yfinance-shaped pandas fixtures — no network — and asserts byte-identical
output: values, dtypes, row order (the long frame's implicit index) and column
order.

Fixtures cover the shapes the live ``prices-fx-candles`` / ``fetch-macro`` jobs
actually receive from yfinance:

* multi-ticker column-MultiIndex frame, tz-aware DatetimeIndex, NaN cells,
  a requested-but-missing ticker, and an ``inf`` close (the daily path keeps
  inf; the candles path drops it — both pinned),
* a partially-present ticker (OHLC columns minus ``Close`` → every row of
  that symbol is dropped by the candles path),
* the flat single-ticker layout yfinance returns for one symbol,
* a seed-fixed randomized frame, and the empty frame.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import polars as pl
import pytest
from digiquant.data.prices import macro_ingest as mi

from tests.dq.data._macro_ingest_reshape_reference import (
    _ref_yahoo_fx_candles_pandas_to_long,
    _ref_yahoo_fx_pandas_to_long,
)

ALL_SYMBOLS = ["EURUSD=X", "GBPUSD=X", "JPY=X", "CAD=X", "AUDUSD=X", "USDCHF=X", "NZDUSD=X"]
# Deliberately NOT in frame order: row order inside a timestamp is the
# yahoo_symbols list order, and that must survive the reshape.
REQUESTED = ["JPY=X", "EURUSD=X", "CAD=X", "GBPUSD=X"]  # CAD=X is the missing ticker


def _set(df: pd.DataFrame, field: str, ticker: str, row: int, value) -> None:
    df.iloc[row, df.columns.get_loc((field, ticker))] = value


def _multi_daily_frame() -> pd.DataFrame:
    """yfinance daily multi-ticker shape: tz-aware index, (field, ticker) columns."""
    idx = pd.date_range("2026-10-01", periods=6, freq="D", tz="America/New_York", name="Date")
    fields = ["Open", "High", "Low", "Close", "Volume"]
    tickers = ["EURUSD=X", "GBPUSD=X", "JPY=X"]
    cols = pd.MultiIndex.from_product([fields, tickers], names=["Price", "Ticker"])
    rng = np.random.default_rng(20261201)
    data = 100.0 + rng.random((len(idx), len(cols)))
    df = pd.DataFrame(data, index=idx, columns=cols)
    _set(df, "Close", "EURUSD=X", 1, np.nan)  # NaN close → row dropped
    _set(df, "Close", "JPY=X", 3, np.nan)  # NaN close → row dropped
    _set(df, "Close", "GBPUSD=X", 4, np.inf)  # inf close → KEPT by the daily path
    _set(df, "Open", "EURUSD=X", 2, np.nan)  # non-Close NaN → must not matter
    return df


def _multi_candles_frame() -> pd.DataFrame:
    """yfinance intraday multi-ticker shape (the 5m/60d payload's small sibling)."""
    idx = pd.date_range(
        "2026-10-01 13:00", periods=8, freq="5min", tz="America/New_York", name="Datetime"
    )
    fields = ["Open", "High", "Low", "Close"]
    tickers = ["EURUSD=X", "GBPUSD=X", "JPY=X"]
    cols = pd.MultiIndex.from_product([fields, tickers], names=["Price", "Ticker"])
    rng = np.random.default_rng(20261202)
    base = 1.0 + rng.random((len(idx), len(cols)))
    df = pd.DataFrame(base, index=idx, columns=cols)
    # partial ticker: AUDUSD=X has Open/High/Low but NO Close column
    partial = pd.DataFrame(
        rng.random((len(idx), 3)) + 0.5,
        index=idx,
        columns=pd.MultiIndex.from_tuples(
            [("Open", "AUDUSD=X"), ("High", "AUDUSD=X"), ("Low", "AUDUSD=X")],
            names=["Price", "Ticker"],
        ),
    )
    df = pd.concat([df, partial], axis=1)
    # scatter non-finite OHLC cells — any one of them drops that (row, symbol)
    _set(df, "High", "EURUSD=X", 1, np.nan)
    _set(df, "Low", "GBPUSD=X", 2, np.inf)
    _set(df, "Close", "JPY=X", 5, np.nan)
    _set(df, "Open", "EURUSD=X", 6, np.inf)
    return df


def _flat_daily_frame() -> pd.DataFrame:
    """Single-ticker flat layout (naive Date index), with a NaN close."""
    idx = pd.DatetimeIndex(["2026-10-01", "2026-10-02", "2026-10-03"], name="Date")
    return pd.DataFrame(
        {
            "Open": [1.10, 1.11, 1.12],
            "High": [1.13, 1.14, 1.15],
            "Low": [1.09, 1.10, 1.11],
            "Close": [1.12, np.nan, 1.14],
            "Volume": [1000, 1100, 1200],
        },
        index=idx,
    )


def _flat_candles_frame() -> pd.DataFrame:
    """Single-ticker flat intraday layout (tz-aware UTC index), one inf low."""
    idx = pd.date_range("2026-10-01 13:00", periods=3, freq="5min", tz="UTC", name="Datetime")
    return pd.DataFrame(
        {
            "Open": [1.10, 1.11, 1.12],
            "High": [1.13, 1.14, 1.15],
            "Low": [1.09, np.inf, 1.11],
            "Close": [1.12, 1.13, 1.14],
            "Volume": [10, 11, 12],
        },
        index=idx,
    )


def _random_multi_frame(rows: int = 300, seed: int = 42) -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=rows, freq="5min", tz="UTC", name="Datetime")
    fields = ["Open", "High", "Low", "Close", "Volume"]
    tickers = ["EURUSD=X", "GBPUSD=X", "JPY=X", "CAD=X"]
    cols = pd.MultiIndex.from_product([fields, tickers], names=["Price", "Ticker"])
    rng = np.random.default_rng(seed)
    df = pd.DataFrame(rng.random((rows, len(cols))) * 100, index=idx, columns=cols)
    mask = rng.random((rows, len(cols))) < 0.05
    return df.mask(mask)


def _empty_multi_frame() -> pd.DataFrame:
    cols = pd.MultiIndex.from_product(
        [["Open", "High", "Low", "Close"], ["EURUSD=X"]], names=["Price", "Ticker"]
    )
    idx = pd.DatetimeIndex([], name="Datetime", tz="UTC")
    return pd.DataFrame(columns=cols, index=idx, dtype="float64")


def _string_index_daily_frame() -> pd.DataFrame:
    """Non-datetime index pins the ``str(ts)[:10]`` obs_date fallback."""
    return pd.DataFrame(
        {"Close": [1.5, 1.6], "Open": [1.4, 1.5]},
        index=pd.Index(["2026-10-01 00:00:00", "2026-10-02 00:00:00"], name="Date"),
    )


def assert_identical_long_frame(new, ref) -> None:
    """Values, dtypes, row order and column order must all match exactly."""
    assert list(new.columns) == list(ref.columns), "column order changed"
    assert new.schema == ref.schema, f"dtypes changed: {new.schema} != {ref.schema}"
    assert new.height == ref.height, f"row count changed: {new.height} != {ref.height}"
    # row order is part of the contract (payload iteration / upsert order)
    assert new.equals(ref), "frame values differ (row-order-sensitive)"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("frame", "symbols"),
    [
        (_multi_daily_frame(), REQUESTED),
        (_multi_daily_frame(), ALL_SYMBOLS),
        (_flat_daily_frame(), ["EURUSD=X"]),
        (_flat_daily_frame(), ["EURUSD=X", "GBPUSD=X"]),  # flat frame + multi request
        (_random_multi_frame(), ["EURUSD=X", "JPY=X", "CAD=X", "GBPUSD=X", "MISSING=X"]),
        (_string_index_daily_frame(), ["EURUSD=X"]),
        (_empty_multi_frame(), ["EURUSD=X"]),
    ],
)
def test_daily_reshape_parity(frame, symbols) -> None:
    ref = _ref_yahoo_fx_pandas_to_long(frame.copy(), symbols)
    new = mi._yahoo_fx_pandas_to_long(frame.copy(), symbols)
    assert_identical_long_frame(new, ref)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("frame", "symbols"),
    [
        (_multi_candles_frame(), REQUESTED + ["AUDUSD=X", "NZDUSD=X"]),
        (_multi_candles_frame(), ALL_SYMBOLS),
        (_flat_candles_frame(), ["EURUSD=X"]),
        (_random_multi_frame(rows=300, seed=7), ALL_SYMBOLS),
        (_empty_multi_frame(), ALL_SYMBOLS),
    ],
)
def test_candles_reshape_parity(frame, symbols) -> None:
    ref = _ref_yahoo_fx_candles_pandas_to_long(frame.copy(), symbols)
    new = mi._yahoo_fx_candles_pandas_to_long(frame.copy(), symbols)
    assert_identical_long_frame(new, ref)


@pytest.mark.unit
def test_daily_parity_pins_inf_kept_and_nan_dropped() -> None:
    """The loop kept +inf closes (only NaN is dropped) — the reshape must too."""
    frame = _multi_daily_frame()
    out = mi._yahoo_fx_pandas_to_long(frame.copy(), REQUESTED)
    gbp_inf = out.filter((out["yahoo_symbol"] == "GBPUSD=X") & (out["obs_date"] == "2026-10-05"))
    assert gbp_inf.height == 1
    assert np.isinf(gbp_inf["close"][0])
    # NaN closes are gone entirely
    assert not out["close"].is_nan().any()


@pytest.mark.unit
def test_candles_parity_pins_partial_ticker_fully_dropped() -> None:
    frame = _multi_candles_frame()
    out = mi._yahoo_fx_candles_pandas_to_long(frame.copy(), REQUESTED + ["AUDUSD=X"])
    assert "AUDUSD=X" not in out["yahoo_symbol"].unique().to_list()
    # every surviving candle is fully finite
    for f in ("open", "high", "low", "close"):
        assert out[f].is_finite().all()
    # ts dtype is exactly the documented contract
    assert out.schema["ts"] == pl.Datetime("us", "UTC")
