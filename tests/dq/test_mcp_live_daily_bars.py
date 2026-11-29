"""``digiquant_get_live_daily_bars``: live batch bars + indicators, no R2 (MD-0 gap 1).

The fetch helper is mocked throughout: no network, no secrets. The R2,
Supabase and on-disk write paths are patched to raise, so any accidental
dependency on the seal or a store fails the test.
"""

from __future__ import annotations

import builtins
import datetime as dt
import json

import digiquant.mcp_server as mcp
import polars as pl
import pytest
from digiquant.data.prices import TECHNICAL_COLUMNS
from digiquant.data.prices.fetchers import FetchResult

pytestmark = pytest.mark.unit


def _frame(symbol: str, rows: int = 320) -> pl.DataFrame:
    start = dt.date(2025, 1, 1)
    days = [start + dt.timedelta(days=i) for i in range(rows)]
    base = 100.0 + len(symbol)
    closes = [base + (i % 17) * 0.5 + i * 0.05 for i in range(rows)]
    return pl.DataFrame(
        {
            "timestamp": days,
            "open": [c - 0.2 for c in closes],
            "high": [c + 1.0 for c in closes],
            "low": [c - 1.0 for c in closes],
            "close": closes,
            "volume": [1_000_000.0 + i for i in range(rows)],
            "symbol": [symbol] * rows,
        }
    )


class _FetchSpy:
    def __init__(self, fail: frozenset[str] = frozenset(), missing: frozenset[str] = frozenset()):
        self.calls: list[dict] = []
        self.fail = fail
        self.missing = missing

    def __call__(self, tickers, *, period="3mo", start=None, end=None, dry_run=False):
        self.calls.append({"tickers": list(tickers), "start": start, "end": end})
        frames = {t: _frame(t) for t in tickers if t not in self.fail and t not in self.missing}
        errors = {t: "no_data" for t in tickers if t in self.fail}
        return FetchResult(frames=frames, errors=errors)


def _boom(*_a, **_k):
    raise AssertionError("live daily bars must not touch R2 / Supabase / disk writes")


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    mcp._ttl.clear()
    # Seal / R2 / Supabase paths all raise: a stale or missing seal must not matter.
    monkeypatch.setattr(mcp, "_read_manifest", _boom)
    monkeypatch.setattr(mcp, "_get_r2_store", _boom)
    monkeypatch.setattr(mcp, "_read_r2_window", _boom)
    monkeypatch.setattr(mcp, "_read_r2_macro_window", _boom)
    import digiquant.data.prices.history_cache as history_cache
    import digiquant.research.supabase_io as supabase_io

    monkeypatch.setattr(supabase_io, "build_client", _boom)
    monkeypatch.setattr(history_cache, "save_cached", _boom)
    monkeypatch.setattr(pl.DataFrame, "write_parquet", _boom)
    monkeypatch.setattr(pl.DataFrame, "write_csv", _boom)

    real_open = builtins.open

    def _guarded_open(file, mode="r", *args, **kwargs):
        if any(flag in mode for flag in ("w", "a", "x", "+")):
            raise AssertionError(f"unexpected disk write: {file!r} mode={mode!r}")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _guarded_open)
    yield
    mcp._ttl.clear()


def _patch_fetch(monkeypatch, spy: _FetchSpy) -> _FetchSpy:
    import digiquant.data.prices.fetchers as fetchers

    monkeypatch.setattr(fetchers, "fetch_batch", spy)
    return spy


def test_batch_with_one_failing_ticker_reports_per_ticker(monkeypatch):
    spy = _patch_fetch(monkeypatch, _FetchSpy(fail=frozenset({"BAD"}), missing=frozenset({"GONE"})))
    out = json.loads(
        mcp.digiquant_get_live_daily_bars(["spy", "QQQ", "BAD", "GONE", "IWM"], lookback_days=20)
    )
    assert out["source"] == "live"
    assert list(out["tickers"]) == ["SPY", "QQQ", "BAD", "GONE", "IWM"]
    assert out["tickers"]["BAD"] == {"error": "no_data"}
    assert out["tickers"]["GONE"] == {"error": "no_data"}
    for sym in ("SPY", "QQQ", "IWM"):
        entry = out["tickers"][sym]
        assert "error" not in entry
        assert len(entry["rows"]) == 20
        assert entry["as_of"] == entry["rows"][-1]["date"]
        assert entry["rows"][-1]["date"] > entry["rows"][0]["date"]
    # One vendor call for the whole batch.
    assert len(spy.calls) == 1
    assert spy.calls[0]["tickers"] == ["SPY", "QQQ", "BAD", "GONE", "IWM"]


def test_fetch_exception_is_per_ticker_not_batch_failure(monkeypatch):
    def _raise(*_a, **_k):
        raise RuntimeError("vendor down")

    import digiquant.data.prices.fetchers as fetchers

    monkeypatch.setattr(fetchers, "fetch_batch", _raise)
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY", "QQQ"]))
    assert out["source"] == "live"
    assert set(out["tickers"]) == {"SPY", "QQQ"}
    assert all("vendor down" in e["error"] for e in out["tickers"].values())


def test_stale_or_missing_seal_does_not_matter(monkeypatch):
    """The R2 manifest/store/window paths raise (fixture); the tool still serves."""
    _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"]))
    assert "error" not in out
    assert out["tickers"]["SPY"]["rows"]
    assert "stale" not in out


def test_default_indicator_columns_present(monkeypatch):
    _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], lookback_days=5))
    expected = [c for c in TECHNICAL_COLUMNS if c.startswith(("sma_", "rsi_", "macd"))]
    assert out["indicators"] == expected
    assert {"sma_20", "sma_50", "sma_200", "rsi_14", "macd", "macd_signal", "macd_hist"} <= set(
        expected
    )
    row = out["tickers"]["SPY"]["rows"][-1]
    assert set(row) == {"date", "open", "high", "low", "close", "volume", *expected}
    # Warm: enough history was requested for sma_200 to be populated.
    assert row["sma_200"] is not None
    assert row["rsi_14"] is not None


def test_indicator_selection_patterns_and_bars_only(monkeypatch):
    _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(
        mcp.digiquant_get_live_daily_bars(["SPY"], lookback_days=3, indicators=["atr_14", "bb_*"])
    )
    assert out["indicators"] == ["atr_14", "bb_upper", "bb_lower", "bb_pct_b", "bb_bandwidth"]
    bars_only = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], indicators=[]))
    assert set(bars_only["tickers"]["SPY"]["rows"][0]) == {
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    }
    every = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], indicators=["all"]))
    assert every["indicators"] == list(TECHNICAL_COLUMNS)


def test_unknown_indicator_is_an_error(monkeypatch):
    spy = _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], indicators=["smaa_*"]))
    assert "unknown indicator" in out["error"]
    assert spy.calls == []


def test_ticker_cap_is_25(monkeypatch):
    spy = _patch_fetch(monkeypatch, _FetchSpy())
    ok = json.loads(
        mcp.digiquant_get_live_daily_bars([f"T{i}" for i in range(25)], lookback_days=1)
    )
    assert len(ok["tickers"]) == 25
    over = json.loads(mcp.digiquant_get_live_daily_bars([f"T{i}" for i in range(26)]))
    assert "too many tickers" in over["error"]
    assert "25" in over["error"]
    assert len(spy.calls) == 1  # the rejected batch never reached the vendor


@pytest.mark.parametrize("bad", [0, -1, 501, True, "10"])
def test_lookback_bounds(monkeypatch, bad):
    spy = _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], lookback_days=bad))
    assert "lookback_days" in out["error"]
    assert spy.calls == []


def test_empty_batch_is_an_error(monkeypatch):
    _patch_fetch(monkeypatch, _FetchSpy())
    assert "at least one" in json.loads(mcp.digiquant_get_live_daily_bars([]))["error"]


def test_ttl_caches_successes_and_retries_errors(monkeypatch):
    spy = _patch_fetch(monkeypatch, _FetchSpy(fail=frozenset({"BAD"})))
    first = json.loads(mcp.digiquant_get_live_daily_bars(["SPY", "BAD"], lookback_days=10))
    second = json.loads(mcp.digiquant_get_live_daily_bars(["SPY", "BAD"], lookback_days=10))
    assert first == second
    assert [c["tickers"] for c in spy.calls] == [["SPY", "BAD"], ["BAD"]]


def test_registered_on_read_scope():
    pytest.importorskip("mcp.server.fastmcp")
    server = mcp.create_mcp_server(scope="read")
    tools = (
        server.list_tools_sync()
        if hasattr(server, "list_tools_sync")
        else server._tool_manager.list_tools()
    )
    tool = next(t for t in tools if t.name == "digiquant_get_live_daily_bars")
    desc = tool.description.lower()
    assert "15 minutes" in desc
    assert "revisions" in desc
    assert "never reads r2" in desc
