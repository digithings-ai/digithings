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

_YF_MANAGERS = (
    ("_TzCacheManager", "_tz_cache"),
    ("_CookieCacheManager", "_Cookie_cache"),
    ("_ISINCacheManager", "_isin_cache"),
)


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
    # Every tool call installs the yfinance cache router on the process-wide
    # managers; snapshot them so no test sees another test's router.
    try:
        import yfinance.cache as yf_cache
    except ImportError:
        yf_cache = None
    if yf_cache is not None:
        for mgr_name, attr in _YF_MANAGERS:
            mgr = getattr(yf_cache, mgr_name)
            monkeypatch.setattr(mgr, attr, getattr(mgr, attr))
            monkeypatch.setattr(mgr, "_initialise", mgr.__dict__["_initialise"])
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
    # Column shape only: this fixture ignores the requested dates, so warmup
    # is asserted by the date-aware max-lookback test below.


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


def test_cap_counts_the_supplied_list_before_dedup(monkeypatch):
    """Review fix: 26 repeats of one symbol is still a 26-entry list."""
    spy = _patch_fetch(monkeypatch, _FetchSpy())
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"] * 26))
    assert "too many tickers: 26 > 25" in out["error"]
    assert spy.calls == []
    ok = json.loads(mcp.digiquant_get_live_daily_bars(["SPY", "spy", " SPY "], lookback_days=1))
    assert list(ok["tickers"]) == ["SPY"]


def _dated_fetch(closures_per_month: int = 1):
    """Fake vendor honouring the requested range: weekdays in ``[start, end)``
    minus the first *closures_per_month* weekdays of every month."""
    calls: list[dict] = []

    def _fetch(tickers, *, period="3mo", start=None, end=None, dry_run=False):
        calls.append({"start": start, "end": end})
        lo, hi = dt.date.fromisoformat(start), dt.date.fromisoformat(end)
        days: list[dt.date] = []
        seen: dict[tuple[int, int], int] = {}
        d = lo
        while d < hi:
            if d.weekday() < 5:
                key = (d.year, d.month)
                seen[key] = seen.get(key, 0) + 1
                if seen[key] > closures_per_month:
                    days.append(d)
            d += dt.timedelta(days=1)
        closes = [100.0 + i * 0.1 for i in range(len(days))]
        frame = pl.DataFrame(
            {
                "timestamp": days,
                "open": closes,
                "high": [c + 1 for c in closes],
                "low": [c - 1 for c in closes],
                "close": closes,
                "volume": [1.0] * len(days),
                "symbol": [tickers[0]] * len(days),
            }
        )
        return FetchResult(frames={t: frame for t in tickers}, errors={})

    return _fetch, calls


def test_max_lookback_first_row_is_warm_with_monthly_closures(monkeypatch):
    """Review fix: 500 rows with ~12 closures a year beyond weekends keeps the
    first ``sma_200`` / ``zscore_200`` populated (date-aware fixture)."""
    import digiquant.data.prices.fetchers as fetchers

    fetch, calls = _dated_fetch(closures_per_month=1)
    monkeypatch.setattr(fetchers, "fetch_batch", fetch)
    out = json.loads(
        mcp.digiquant_get_live_daily_bars(["SPY"], lookback_days=500, indicators=["all"])
    )
    rows = out["tickers"]["SPY"]["rows"]
    assert len(rows) == 500
    assert rows[0]["sma_200"] is not None
    assert rows[0]["zscore_200"] is not None
    assert rows[0]["rsi_14"] is not None
    assert len(calls) == 1
    # The fixture really has gaps beyond weekends in the requested range.
    lo = dt.date.fromisoformat(calls[0]["start"])
    hi = dt.date.fromisoformat(calls[0]["end"])
    weekdays = sum(1 for i in range((hi - lo).days) if (lo + dt.timedelta(days=i)).weekday() < 5)
    served = fetch(["SPY"], start=calls[0]["start"], end=calls[0]["end"]).frames["SPY"].height
    assert weekdays - served >= 30


def test_short_vendor_history_returns_fewer_rows_with_cold_lead(monkeypatch):
    """A recent listing: fewer rows than asked and null leading sma_200 (documented)."""
    import digiquant.data.prices.fetchers as fetchers

    short = _frame("NEW", rows=120)
    monkeypatch.setattr(
        fetchers,
        "fetch_batch",
        lambda tickers, **_k: FetchResult(frames={"NEW": short}, errors={}),
    )
    rows = json.loads(mcp.digiquant_get_live_daily_bars(["NEW"], lookback_days=250))["tickers"][
        "NEW"
    ]["rows"]
    assert len(rows) == 120
    assert rows[0]["sma_200"] is None


@pytest.fixture
def _yf_cache_in_tmp(monkeypatch, tmp_path):
    """Point yfinance's SQLite caches at *tmp_path* with fresh (cold) managers.

    The router install replaces each manager's cache attribute and
    ``_initialise``; monkeypatch restores both after the test.
    """
    yf_cache = pytest.importorskip("yfinance.cache")
    for db_mgr in ("_TzDBManager", "_CookieDBManager", "_ISINDBManager"):
        mgr = getattr(yf_cache, db_mgr)
        monkeypatch.setattr(mgr, "_db", None)
        monkeypatch.setattr(mgr, "_cache_dir", str(tmp_path / "py-yfinance"))
    for mgr_name, attr in _YF_MANAGERS:
        mgr = getattr(yf_cache, mgr_name)
        monkeypatch.setattr(mgr, attr, None)
        monkeypatch.setattr(mgr, "_initialise", mgr.__dict__["_initialise"])
    yield yf_cache, tmp_path / "py-yfinance"
    for db_mgr in ("_TzDBManager", "_CookieDBManager", "_ISINDBManager"):
        getattr(yf_cache, db_mgr).close_db()


def _files(cache_dir) -> set[str]:
    return {p.name for p in cache_dir.iterdir()} if cache_dir.exists() else set()


def _download_touching_caches(yf_cache, rows: int = 320):
    """A ``yf.download`` stand-in that uses the caches the way yfinance does
    (tz lookup/store in ``base.py``, cookie store/lookup in ``data.py``)."""
    import pandas as pd

    def _download(symbols, **_kwargs):
        tz = yf_cache.get_tz_cache()
        if tz.lookup(symbols[0]) is None:
            tz.store(symbols[0], "America/New_York")
        cookies = yf_cache.get_cookie_cache()
        cookies.store("curlCffi", {".yahoo.com": {"/": {"A3": "synthetic"}}})
        assert cookies.lookup("curlCffi")["cookie"]
        idx = pd.date_range("2025-01-01", periods=rows, freq="B", name="Date")
        closes = [100.0 + i * 0.1 for i in range(rows)]
        return pd.DataFrame(
            {
                "Open": closes,
                "High": [c + 1 for c in closes],
                "Low": [c - 1 for c in closes],
                "Close": closes,
                "Volume": [1.0] * rows,
            },
            index=idx,
        )

    return _download


def test_real_fetch_batch_keeps_yfinance_caches_in_memory(monkeypatch, _yf_cache_in_tmp):
    """The real ``fetch_batch`` boundary (only ``yf.download`` is stubbed)
    creates no yfinance SQLite file, and runs the vendor single-threaded."""
    yf = pytest.importorskip("yfinance")
    yf_cache, cache_dir = _yf_cache_in_tmp
    stub = _download_touching_caches(yf_cache)
    seen: list[dict] = []

    def _download(symbols, **kwargs):
        seen.append(kwargs)
        return stub(symbols, **kwargs)

    monkeypatch.setattr(yf, "download", _download)
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"], lookback_days=10))
    assert out["tickers"]["SPY"]["rows"], out
    assert _files(cache_dir) == set()
    assert seen and seen[0]["threads"] is False
    # Ordinary callers still see the normal (empty) SQLite-backed caches.
    assert yf_cache.get_tz_cache().lookup("SPY") is None


def test_ordinary_fetch_batch_keeps_threads_and_disk_cache(monkeypatch, _yf_cache_in_tmp):
    """Unguarded callers are unchanged: threaded download, SQLite caches."""
    yf = pytest.importorskip("yfinance")
    from digiquant.data.prices.fetchers import fetch_batch, yfinance_memory_cache

    yf_cache, cache_dir = _yf_cache_in_tmp
    monkeypatch.setattr(builtins, "open", open)  # undo the autouse guard: disk writes expected
    with yfinance_memory_cache():
        pass  # router installed and guard released
    stub = _download_touching_caches(yf_cache, rows=5)
    seen: list[dict] = []

    def _download(symbols, **kwargs):
        seen.append(kwargs)
        return stub(symbols, **kwargs)

    monkeypatch.setattr(yf, "download", _download)
    fetch_batch(["SPY"], start="2025-01-01", end="2025-01-10")
    assert seen[0]["threads"] is True
    assert {"tkr-tz.db", "cookies.db"} <= _files(cache_dir)


def test_probe_detects_yfinance_cache_writes_without_the_guard(monkeypatch, _yf_cache_in_tmp):
    """Control: the same stand-in outside ``yfinance_memory_cache`` does write
    SQLite, so the boundary tests would catch a regression."""
    yf_cache, cache_dir = _yf_cache_in_tmp
    monkeypatch.setattr(builtins, "open", open)  # undo the autouse guard for this control
    _download_touching_caches(yf_cache, rows=5)(["SPY"])
    assert {"tkr-tz.db", "cookies.db"} <= _files(cache_dir)


def test_cold_start_race_with_ordinary_lazy_init(monkeypatch, _yf_cache_in_tmp):
    """Review round 2: an ordinary caller already inside yfinance's lazy init
    (holding its init lock) when a guarded fetch starts must not make the
    guarded store hit SQLite, and keeps its own disk cache."""
    import threading

    from digiquant.data.prices.fetchers import yfinance_memory_cache

    yf_cache, cache_dir = _yf_cache_in_tmp
    monkeypatch.setattr(builtins, "open", open)  # ordinary path writes on purpose below
    mgr = yf_cache._TzCacheManager
    real_init = mgr.__dict__["_initialise"].__func__
    entered, release = threading.Event(), threading.Event()

    def _slow_init(cls, cache_dir=None):
        entered.set()
        assert release.wait(5)
        real_init(cls, cache_dir)

    monkeypatch.setattr(mgr, "_initialise", classmethod(_slow_init))
    ordinary: dict = {}
    guarded: dict = {}

    def _ordinary():
        ordinary["cache"] = yf_cache.get_tz_cache()

    def _guarded():
        try:
            with yfinance_memory_cache():
                yf_cache.get_tz_cache().store("RACE", "UTC")
                guarded["lookup"] = yf_cache.get_tz_cache().lookup("RACE")
        except BaseException as exc:  # surfaced below
            guarded["exc"] = exc

    t1 = threading.Thread(target=_ordinary)
    t1.start()
    assert entered.wait(5)
    t2 = threading.Thread(target=_guarded)
    t2.start()
    t2.join(0.2)  # t2 is blocked on yfinance's init lock behind t1
    release.set()
    t1.join(5)
    t2.join(5)
    assert "exc" not in guarded, guarded.get("exc")
    assert guarded["lookup"] == "UTC"
    assert _files(cache_dir) == set()
    # The ordinary caller's cache is still the SQLite one, isolated from the
    # guarded entry, and it persists.
    assert yf_cache.get_tz_cache().lookup("RACE") is None
    ordinary["cache"].store("ORD", "UTC")
    yf_cache.get_tz_cache().store("ORD2", "UTC")
    assert "tkr-tz.db" in _files(cache_dir)


def test_late_lazy_init_cannot_replace_the_router(_yf_cache_in_tmp):
    """The other interleaving: an ordinary caller passed the ``is None`` check
    before install and runs ``_initialise`` after it."""
    from digiquant.data.prices.fetchers import _RoutedCache, yfinance_memory_cache

    yf_cache, cache_dir = _yf_cache_in_tmp
    with yfinance_memory_cache():
        for mgr_name, attr in _YF_MANAGERS:
            mgr = getattr(yf_cache, mgr_name)
            mgr._initialise()
            assert isinstance(getattr(mgr, attr), _RoutedCache)
        yf_cache.get_tz_cache().store("LATE", "UTC")
        yf_cache.get_cookie_cache().store("curlCffi", {".yahoo.com": {"/": {}}})
    assert _files(cache_dir) == set()


def test_guard_is_per_thread(monkeypatch, _yf_cache_in_tmp):
    """While one thread is guarded, another thread keeps the SQLite cache."""
    import threading

    from digiquant.data.prices.fetchers import memory_cache_active, yfinance_memory_cache

    yf_cache, cache_dir = _yf_cache_in_tmp
    monkeypatch.setattr(builtins, "open", open)  # the unguarded thread writes on purpose
    inside, done = threading.Event(), threading.Event()
    seen: dict = {}

    def _guarded():
        with yfinance_memory_cache(), yfinance_memory_cache():
            seen["active"] = memory_cache_active()
            yf_cache.get_tz_cache().store("G", "UTC")
            inside.set()
            assert done.wait(5)
            seen["own"] = yf_cache.get_tz_cache().lookup("G")
            seen["other"] = yf_cache.get_tz_cache().lookup("O")
        seen["after"] = memory_cache_active()

    t = threading.Thread(target=_guarded)
    t.start()
    assert inside.wait(5)
    assert memory_cache_active() is False
    yf_cache.get_tz_cache().store("O", "UTC")
    assert yf_cache.get_tz_cache().lookup("G") is None
    done.set()
    t.join(5)
    assert seen == {"active": True, "own": "UTC", "other": None, "after": False}
    assert "tkr-tz.db" in _files(cache_dir)


def test_unexpected_yfinance_layout_fails_closed(monkeypatch, _yf_cache_in_tmp):
    """If the cache classes move, the live tool refuses rather than writing."""
    yf = pytest.importorskip("yfinance")
    yf_cache, cache_dir = _yf_cache_in_tmp
    monkeypatch.delattr(yf_cache, "_CookieCache")
    monkeypatch.setattr(yf, "download", _download_touching_caches(yf_cache))
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"]))
    assert "cache layout changed" in out["tickers"]["SPY"]["error"]
    assert _files(cache_dir) == set()


def test_cache_import_failure_fails_closed(monkeypatch, _yf_cache_in_tmp):
    """Review round 3: yfinance imports but ``yfinance.cache`` does not. The
    guard must refuse, so no vendor call happens and no SQLite file appears."""
    yf = pytest.importorskip("yfinance")
    yf_cache, cache_dir = _yf_cache_in_tmp
    calls: list[dict] = []
    stub = _download_touching_caches(yf_cache)

    def _download(symbols, **kwargs):
        calls.append(kwargs)
        return stub(symbols, **kwargs)

    monkeypatch.setattr(yf, "download", _download)
    real_import = builtins.__import__

    def _import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "yfinance.cache" or (name == "yfinance" and fromlist and "cache" in fromlist):
            raise ImportError("simulated: yfinance.cache unavailable")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", _import)
    out = json.loads(mcp.digiquant_get_live_daily_bars(["SPY"]))
    assert "cache module unavailable" in out["tickers"]["SPY"]["error"]
    assert calls == []
    assert _files(cache_dir) == set()
