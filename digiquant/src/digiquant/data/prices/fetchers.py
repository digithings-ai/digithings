"""yfinance adapter — Polars-only, no pandas on the public surface.

Ported from ``digiquant/scripts/research/fetch-quotes.py``.

yfinance itself returns a ``pandas.DataFrame``. We treat that as a private
implementation detail and immediately convert to Polars via the canonical
``OHLCV_COLUMNS`` contract. ``fetch_batch`` and ``fetch_quotes`` never leak a
pandas object to callers.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import polars as pl

from digiquant.data.prices import OHLCV_COLUMNS

_WATCHLIST_RE = re.compile(r"^\|\s*([A-Z][A-Z0-9]{1,9}(?:-[A-Z]{2,4})?)\s*\|", re.MULTILINE)
_EXCLUDE_TICKERS = frozenset({"ETF", "DXY", "VIX"})

# Single source of truth for the ETF rotation baseline universe, used when
# ``watchlist.md`` is missing. Kept in sync with research's
# ``config/watchlist.md`` snapshot at the time of the Wave-1-E migration.
_FALLBACK_UNIVERSE: tuple[str, ...] = (
    "SPY",
    "QQQ",
    "IWM",
    "XLK",
    "XLF",
    "XLE",
    "XLV",
    "XLI",
    "XLRE",
    "XLU",
    "XLY",
    "XLP",
    "XLB",
    "XLC",
    "TLT",
    "GLD",
    "IAU",
    "SLV",
    "USO",
    "DBO",
    "IBIT",
    "FBTC",
    "BIL",
    "SHY",
    "EFA",
    "EEM",
    "FXI",
    "EWJ",
    "EWZ",
)


@dataclass(frozen=True)
class FetchResult:
    """Result of a yfinance fetch: ticker → Polars OHLCV DataFrame."""

    frames: dict[str, pl.DataFrame]
    errors: dict[str, str]


def parse_watchlist(path: str | Path) -> list[str]:
    """Extract unique tickers from a watchlist markdown table.

    Falls back to a baked-in ETF universe if the file is missing. Tickers in
    ``{"ETF", "DXY", "VIX"}`` are excluded (header rows / macro-only entries).
    """
    p = Path(path)
    if not p.exists():
        return list(_FALLBACK_UNIVERSE)
    text = p.read_text(encoding="utf-8")
    seen: set[str] = set()
    out: list[str] = []
    for ticker in _WATCHLIST_RE.findall(text):
        if ticker in _EXCLUDE_TICKERS or ticker in seen:
            continue
        seen.add(ticker)
        out.append(ticker)
    return out


def _pandas_to_polars(pdf, ticker: str) -> pl.DataFrame:
    """Convert a yfinance pandas frame (Date-indexed) into the canonical Polars
    OHLCV layout. Keeps a ``timestamp`` column instead of an index."""
    # Defer pandas import — fetchers is the only module that touches pandas,
    # and only at the conversion boundary.
    import pandas as pd  # type: ignore[import-not-found]

    if pdf is None or getattr(pdf, "empty", True):
        return pl.DataFrame({c: pl.Series(c, [], dtype=pl.Float64) for c in OHLCV_COLUMNS})

    pdf = pdf.copy()
    pdf.columns = [str(c).lower() for c in pdf.columns]
    pdf = pdf.reset_index().rename(columns={"date": "timestamp", "Date": "timestamp"})
    # Strip timezone to a naive daily date column (yfinance returns tz-aware).
    # Parse with utc=True to coerce all inputs (tz-aware, tz-naive, string)
    # to a UTC-aware DatetimeIndex, then drop the tz in a single call.
    ts = pd.to_datetime(pdf["timestamp"], utc=True).dt.tz_convert(None)
    pdf["timestamp"] = ts

    # Ensure all 5 OHLCV cols present
    for col in ("open", "high", "low", "close", "volume"):
        if col not in pdf.columns:
            pdf[col] = float("nan")

    pdf["symbol"] = ticker
    pdf = pdf[[*OHLCV_COLUMNS]]
    return pl.from_pandas(pdf)


def _to_yahoo_symbol(ticker: str) -> str:
    """Map a canonical ticker to the symbol Yahoo Finance expects.

    Yahoo encodes share classes with a hyphen where the canonical/exchange form
    uses a dot: ``BRK.B`` -> ``BRK-B``. Passing the dotted form returns no data
    at all, so BRK.B never landed a single price row (#1754). Identity for every
    ticker without a dot.
    """
    return ticker.replace(".", "-")


def fetch_batch(
    tickers: list[str],
    *,
    period: str = "3mo",
    start: str | None = None,
    end: str | None = None,
    dry_run: bool = False,
) -> FetchResult:
    """Download OHLCV for a batch of tickers via yfinance.

    Parameters
    ----------
    tickers : list[str]
    period : str
        yfinance period (e.g. ``"3mo"``, ``"2y"``). Ignored if ``start`` given.
    start, end : str | None
        ISO date range (``end`` exclusive, yfinance convention).
    dry_run : bool
        If True, synthesize a deterministic 5-row fixture per ticker and skip
        the network call entirely. Used by CLI ``--dry-run`` and tests.
    """
    if not tickers:
        return FetchResult(frames={}, errors={})

    if dry_run:
        return FetchResult(frames={t: _synthetic_ohlcv(t, rows=5) for t in tickers}, errors={})

    # Canonical symbols use '.' for share classes (BRK.B); Yahoo uses '-'
    # (BRK-B). Without this, the download silently returns no_data forever
    # (#1754). Frames stay keyed by the CANONICAL ticker so DB rows and the
    # research config agree.
    yahoo_by_canon = {t: _to_yahoo_symbol(t) for t in tickers}

    # Lazy import — yfinance is an optional dep.
    try:
        import yfinance as yf  # type: ignore[import-not-found]
    except ImportError as e:
        return FetchResult(frames={}, errors={t: f"yfinance_unavailable: {e}" for t in tickers})

    import pandas as pd  # type: ignore[import-not-found]

    # Under yfinance_memory_cache the cache guard is per thread, so the vendor
    # call must not fan out to worker threads. Ordinary callers are unchanged.
    kwargs: dict = {"progress": False, "threads": not memory_cache_active()}
    if start:
        kwargs["start"] = start
        if end:
            kwargs["end"] = end
    else:
        kwargs["period"] = period

    try:
        raw = yf.download([yahoo_by_canon[t] for t in tickers], **kwargs)
    except Exception as e:  # yfinance is brittle; treat transport errors as per-ticker
        return FetchResult(frames={}, errors={t: f"batch_download_failed: {e}" for t in tickers})

    frames: dict[str, pl.DataFrame] = {}
    errors: dict[str, str] = {}
    if isinstance(raw.columns, pd.MultiIndex):
        for ticker in tickers:
            try:
                pdf = raw.xs(yahoo_by_canon[ticker], level=1, axis=1).dropna(how="all")
                frames[ticker] = _pandas_to_polars(pdf, ticker)
            except KeyError:
                errors[ticker] = "no_data"
    else:
        ticker = tickers[0]
        pdf = raw.dropna(how="all")
        frames[ticker] = _pandas_to_polars(pdf, ticker)

    return FetchResult(frames=frames, errors=errors)


class _MemoryKV:
    """In-process stand-in for a yfinance SQLite key/value cache (tz, ISIN)."""

    def __init__(self) -> None:
        self._data: dict = {}

    def lookup(self, key):
        return self._data.get(key)

    def store(self, key, value) -> None:
        if value is None:
            self._data.pop(key, None)
        else:
            self._data[key] = value


class _MemoryCookieCache:
    """In-process stand-in for yfinance's cookie cache (same lookup shape)."""

    def __init__(self) -> None:
        self._data: dict = {}

    def lookup(self, strategy):
        import datetime as _dt

        hit = self._data.get(strategy)
        if hit is None:
            return None
        cookie, fetched = hit
        return {"cookie": cookie, "age": _dt.timedelta(seconds=time.monotonic() - fetched)}

    def store(self, strategy, cookie) -> None:
        if cookie is None:
            self._data.pop(strategy, None)
        else:
            self._data[strategy] = (cookie, time.monotonic())


# Per-thread routing of yfinance's tz / cookie / ISIN caches (#504 review).
#
# yfinance keeps each cache as a process-wide manager attribute, created
# lazily (the ``None`` check runs outside its init lock). Swapping that
# attribute per call races ordinary callers' lazy init. Instead a router is
# installed once, under yfinance's own init lock, and each manager's
# ``_initialise`` is patched to keep it, so a late lazy init cannot replace
# it. The router sends a thread inside :func:`yfinance_memory_cache` to an
# in-memory cache and every other thread to the normal SQLite cache
# (created lazily, exactly as yfinance would), so ordinary callers keep
# their persistence and never see the memory entries.

_memory_guard = threading.local()
_router_install_lock = threading.Lock()
# (manager class, attribute, yfinance disk-cache class, memory factory)
_ROUTED_CACHES: tuple[tuple[str, str, str, Callable[[], object]], ...] = (
    ("_TzCacheManager", "_tz_cache", "_TzCache", _MemoryKV),
    ("_CookieCacheManager", "_Cookie_cache", "_CookieCache", _MemoryCookieCache),
    ("_ISINCacheManager", "_isin_cache", "_ISINCache", _MemoryKV),
)


def memory_cache_active() -> bool:
    """True when the current thread is inside :func:`yfinance_memory_cache`."""
    return getattr(_memory_guard, "depth", 0) > 0


class _RoutedCache:
    """yfinance cache stand-in: memory for guarded threads, SQLite otherwise."""

    def __init__(self, disk: object | None, disk_factory: Callable[[], object], memory: object):
        self._disk = disk
        self._disk_factory = disk_factory
        self._memory = memory
        self._lock = threading.Lock()

    def _target(self) -> object:
        if memory_cache_active():
            return self._memory
        if self._disk is None:
            with self._lock:
                if self._disk is None:
                    self._disk = self._disk_factory()
        return self._disk

    def lookup(self, key):
        return self._target().lookup(key)  # type: ignore[attr-defined]

    def store(self, key, value):
        return self._target().store(key, value)  # type: ignore[attr-defined]

    def __getattr__(self, name: str):
        return getattr(self._target(), name)


def _install_cache_router(yf_cache) -> None:
    """Install the routers once; fail closed if yfinance's layout differs."""
    with _router_install_lock, yf_cache._cache_init_lock:
        for mgr_name, attr, disk_cls_name, memory_factory in _ROUTED_CACHES:
            manager = getattr(yf_cache, mgr_name, None)
            disk_cls = getattr(yf_cache, disk_cls_name, None)
            if manager is None or disk_cls is None or not hasattr(manager, attr):
                raise RuntimeError(
                    f"yfinance cache layout changed ({mgr_name}.{attr} / {disk_cls_name}); "
                    "refusing an unguarded fetch that could write its SQLite cache"
                )
            current = getattr(manager, attr)
            if isinstance(current, _RoutedCache):
                continue
            router = _RoutedCache(current, disk_cls, memory_factory())
            setattr(manager, attr, router)

            def _initialise(cls, cache_dir=None, _attr=attr, _router=router):
                # A lazy init that passed the ``is None`` check before the
                # router was installed lands here; keep the router.
                if not isinstance(getattr(cls, _attr), _RoutedCache):
                    setattr(cls, _attr, _router)

            manager._initialise = classmethod(_initialise)


@contextmanager
def yfinance_memory_cache() -> Iterator[None]:
    """Keep yfinance's tz / cookie / ISIN caches in memory for this thread.

    yfinance persists those lookups to SQLite under the user cache dir. A
    caller that must not write to disk (the live MCP bars tool) wraps
    :func:`fetch_batch` in this. Only the current thread is guarded;
    :func:`fetch_batch` therefore runs yfinance single-threaded while the
    guard is active, so no vendor worker thread escapes it. Other threads in
    the process keep the normal SQLite caches. Memory entries live for the
    process only. Raises ``RuntimeError`` (fail closed) when yfinance's
    cache module cannot be imported or its layout is not the one this was
    written against. Only a missing yfinance skips the guard.
    """
    try:
        import yfinance  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        yfinance_missing = True
    else:
        yfinance_missing = False
    if yfinance_missing:
        # fetch_batch reports yfinance_unavailable; nothing can write.
        yield
        return
    try:
        from yfinance import cache as yf_cache  # type: ignore[import-not-found]
    except ImportError as exc:
        # yfinance itself imports, so fetch_batch would reach a working
        # download through the SQLite cache: refuse instead of going unguarded.
        raise RuntimeError(
            f"yfinance cache module unavailable ({exc}); "
            "refusing an unguarded fetch that could write its SQLite cache"
        ) from exc
    _install_cache_router(yf_cache)
    _memory_guard.depth = getattr(_memory_guard, "depth", 0) + 1
    try:
        yield
    finally:
        _memory_guard.depth -= 1


def fetch_quotes(
    tickers: list[str],
    *,
    period: str = "3mo",
    dry_run: bool = False,
    batch_size: int = 25,
    throttle_s: float = 0.5,
) -> FetchResult:
    """Chunk ``tickers`` into batches of ``batch_size`` and call :func:`fetch_batch`.

    Returns a merged :class:`FetchResult`.
    """
    if not tickers:
        return FetchResult(frames={}, errors={})
    merged_frames: dict[str, pl.DataFrame] = {}
    merged_errors: dict[str, str] = {}
    for i in range(0, len(tickers), batch_size):
        batch = tickers[i : i + batch_size]
        result = fetch_batch(batch, period=period, dry_run=dry_run)
        merged_frames.update(result.frames)
        merged_errors.update(result.errors)
        if i + batch_size < len(tickers) and not dry_run:
            time.sleep(throttle_s)
    return FetchResult(frames=merged_frames, errors=merged_errors)


def _synthetic_ohlcv(symbol: str, *, rows: int = 5, start: str = "2026-01-02") -> pl.DataFrame:
    """Deterministic OHLCV fixture for ``--dry-run`` / tests. No network."""
    base = 100.0 + (sum(ord(c) for c in symbol) % 50)
    import datetime as _dt

    start_d = _dt.date.fromisoformat(start)
    timestamps = [start_d + _dt.timedelta(days=i) for i in range(rows)]
    opens = [base + (i % 10) - 5.0 for i in range(rows)]
    highs = [opens[i] + 1.0 for i in range(rows)]
    lows = [opens[i] - 1.0 for i in range(rows)]
    closes = [(highs[i] + lows[i]) / 2 for i in range(rows)]
    vols = [1000.0 + i * 10 for i in range(rows)]
    return pl.DataFrame(
        {
            "timestamp": timestamps,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": vols,
            "symbol": [symbol] * rows,
        }
    )


__all__ = [
    "FetchResult",
    "OHLCV_COLUMNS",
    "fetch_batch",
    "fetch_quotes",
    "parse_watchlist",
]
