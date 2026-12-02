"""Adapt a strategy-runner paper book (sqlite) into ``TearsheetData``.

The strategy runner keeps its paper books in the store it already writes for the
channel: ``paper_account`` (cash / positions / ``equity_start``), ``paper_equity``
(daily mark), ``paper_trades`` (fills) and ``kv`` (JSON key/value). Nothing else
in the repo reads that shape, so this module is the one seam between the paper
store and the tearsheet contract (``tearsheet_data.TearsheetData``, schema 1.4).

Read-only, always. The store is opened ``mode=ro&immutable=1`` with ``PRAGMA
query_only``, so reading it cannot write to it, create a ``-wal``/``-shm``
sibling, or take a lock on the runner's writer. ``immutable=1`` is only sound for
a snapshot copy that no writer holds open — which is the lane's discipline — so a
copy that still carries uncheckpointed WAL frames is refused rather than read
stale (see :func:`_readonly_connect`).

Honesty rules carried from ``tearsheet_stats`` / mirror-bot's tear sheet:

* return and drawdown need :data:`MIN_RETURN_ROWS` (2) equity rows;
* volatility / Sharpe / Sortino / Calmar need :data:`MIN_RATIO_ROWS` (30) rows,
  otherwise the value is ``None`` and the payload says why — never an estimate;
* win rate, profit factor and average trade are ``None`` for paper fills that
  carry no closed-trade pnl. A fill has no pnl, so it cannot be a win or a loss;
* when the store does carry closed-trade pnl, the rate is ``k/n`` with a Wilson
  95% interval, and it is REFUSED below :data:`REFUSE_FLOOR` (10).

The store cannot express every rule the schema does: ``TearsheetData.net_profit_pct``
and ``max_drawdown_pct`` are plain floats, not ``float | None``. Where a value is
unavailable, the book file carries ``0.0`` and the machine-readable reason lives in
the per-metric envelope emitted into ``portfolio.json`` (and in ``notes``). A
renderer must read the envelope, not the bare number.

Allocation copy is read from the store or omitted. The store records no sizing
policy today (the running image and ``develop`` disagree about it), so we neither
invent one nor print the other branch's prose: ``portfolio.json`` only has an
``allocation`` block when ``kv`` actually holds a policy record.

Determinism: output is written with sorted keys, floats rounded to 6 decimal
places and ``generated_at`` defaulting to the store's newest data timestamp, so
the same store always hashes the same. No wall clock is read.

CLI::

    python -m digiquant.tearsheet_paper --db <store.sqlite> --out <dir>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import quote

from digiquant.stats.honesty import REFUSE_FLOOR, WARN_FLOOR, wilson
from digiquant.tearsheet_data import (
    CurrentSignal,
    SeriesPoint,
    StatBlock,
    TearsheetData,
    TradeRecord,
)

__all__ = [
    "ALLOCATION_POLICY_KEYS",
    "MIN_RATIO_ROWS",
    "MIN_RETURN_ROWS",
    "PAPER_BOOKS",
    "PaperBook",
    "UncheckpointedWalError",
    "build_paper_portfolio",
    "emit_paper_tearsheets",
    "from_paper_book",
    "read_paper_book",
]

#: The four books the runner keeps. Not a whitelist for reading — the adapter
#: reports whatever books the store holds — only the default reporting order.
PAPER_BOOKS = ("prof-adams-rsps", "btc-long-short", "eth-long-short", "sol-long-short")

#: Equity rows needed before a return or a drawdown means anything.
MIN_RETURN_ROWS = 2
#: Equity rows needed before volatility / Sharpe / Sortino / Calmar are shown.
MIN_RATIO_ROWS = 30
#: Days per year for annualisation, identical to the daily tear sheet (ANN = 365).
ANN = 365
#: ``kv`` keys that would carry a runtime sizing policy. The store writes none of
#: them today; the adapter reads the first that exists and omits the block when
#: none does. Never substitute a constant here.
ALLOCATION_POLICY_KEYS = ("allocation_policy", "allocator_policy", "sizing_policy")
#: Decimals kept on every emitted float (hash stability, not display).
DECIMALS = 6


class UncheckpointedWalError(RuntimeError):
    """The snapshot still holds WAL frames that an immutable read would skip."""


# ── store reading ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PaperFill:
    """One row of ``paper_trades`` — a fill, not a closed round trip."""

    ts_ms: int | None
    symbol: str
    side: str
    size: float
    px: float
    fee: float


@dataclass(frozen=True)
class PaperBook:
    """Everything the store knows about one paper book, already read-only."""

    strategy_id: str
    mode: str
    equity: tuple[tuple[str, int | None, float], ...] = ()
    equity_start: float | None = None
    cash: float | None = None
    positions: dict[str, float] = field(default_factory=dict)
    fills: tuple[PaperFill, ...] = ()
    #: ``None`` = the store has no closed-trade pnl source at all (a paper fill
    #: carries no pnl). ``()`` = a source exists and is empty.
    closed_pnls: tuple[float, ...] | None = None
    modes_present: tuple[str, ...] = ()


def _readonly_connect(db_path: str | Path) -> sqlite3.Connection:
    """Open a snapshot store for reading without touching it.

    ``mode=ro&immutable=1`` is the only URI form that provably creates no
    ``-wal``/``-shm`` sidecar: SQLite skips locking and the WAL index entirely,
    so a WAL-mode snapshot (which is what the runner's export leaves behind) reads
    cleanly with the directory byte-identical afterwards.

    ``immutable=1`` also means SQLite will NOT replay a ``-wal`` sibling. Reading
    such a copy would silently report the pre-WAL figures, so a copy that still
    carries uncheckpointed frames is refused: it has to be re-exported through
    the writer (``sqlite3 .backup`` / ``VACUUM INTO``), which checkpoints first.
    """
    path = Path(db_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"paper store not found: {path}")
    wal = path.with_name(path.name + "-wal")
    if wal.is_file() and wal.stat().st_size > 0:
        raise UncheckpointedWalError(
            f"paper store {path.name} carries {wal.stat().st_size} bytes of uncheckpointed "
            "WAL; immutable read would miss them — re-export the snapshot "
            "(sqlite3 .backup / VACUUM INTO), do not read the live -wal"
        )
    conn = sqlite3.connect(f"file:{quote(path.as_posix())}?mode=ro&immutable=1", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    if not _table_exists(conn, table):
        return ()
    return tuple(str(r["name"]) for r in conn.execute(f"PRAGMA table_info({table})"))


def _order_clause(conn: sqlite3.Connection, table: str, *preferred: str) -> str:
    """``ORDER BY`` over the tie-break columns ``table`` actually has.

    The runner's tables carry ``id``; a store that predates it, or a hand-built
    fixture, may not — ordering by a column that is absent is an
    ``OperationalError``, not a fallback, so the clause is built from the schema.
    Returns ``""`` when the table has none of the preferred keys (callers still
    order deterministically from the Python side).
    """
    columns = _columns(conn, table)
    keys = [name for name in preferred if name in columns]
    return f" ORDER BY {', '.join(keys)}" if keys else ""


def _kv_get(conn: sqlite3.Connection, key: str) -> Any:
    if not _table_exists(conn, "kv"):
        return None
    row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    if row is None or row["value"] is None:
        return None
    try:
        return json.loads(row["value"])
    except (TypeError, ValueError):
        return row["value"]


def read_paper_book(
    db_path: str | Path,
    strategy_id: str,
    *,
    mode: str = "paper",
    conn: sqlite3.Connection | None = None,
) -> PaperBook:
    """Read one book out of the paper store. Never writes, never marks prices."""
    own = conn is None
    if conn is None:
        conn = _readonly_connect(db_path)
    try:
        equity: list[tuple[str, int | None, float]] = []
        if _table_exists(conn, "paper_equity"):
            for r in conn.execute(
                "SELECT day, at_ms, equity_usd FROM paper_equity "
                "WHERE strategy_id = ? AND mode = ? ORDER BY day",
                (strategy_id, mode),
            ):
                if r["equity_usd"] is None:
                    continue
                equity.append((str(r["day"]), r["at_ms"], float(r["equity_usd"])))

        equity_start: float | None = None
        cash: float | None = None
        positions: dict[str, float] = {}
        if _table_exists(conn, "paper_account"):
            row = conn.execute(
                "SELECT cash, positions, equity_start FROM paper_account "
                "WHERE strategy_id = ? AND mode = ?",
                (strategy_id, mode),
            ).fetchone()
            if row is not None:
                cash = None if row["cash"] is None else float(row["cash"])
                equity_start = None if row["equity_start"] is None else float(row["equity_start"])
                positions = _parse_positions(row["positions"])

        fills: list[PaperFill] = []
        if _table_exists(conn, "paper_trades"):
            # ``id`` is the runner's rowid alias; a store that predates it (or a
            # hand-built fixture) still reads, ordered by timestamp alone.
            for r in conn.execute(
                "SELECT ts_ms, symbol, side, size, px, fee FROM paper_trades "
                "WHERE strategy_id = ? AND mode = ?"
                f"{_order_clause(conn, 'paper_trades', 'ts_ms', 'id')}",
                (strategy_id, mode),
            ):
                fills.append(
                    PaperFill(
                        ts_ms=None if r["ts_ms"] is None else int(r["ts_ms"]),
                        symbol=str(r["symbol"] or ""),
                        side=str(r["side"] or "").lower(),
                        size=0.0 if r["size"] is None else float(r["size"]),
                        px=0.0 if r["px"] is None else float(r["px"]),
                        fee=0.0 if r["fee"] is None else float(r["fee"]),
                    )
                )

        closed_pnls = _read_closed_pnls(conn, strategy_id, mode)

        modes_present: list[str] = []
        if _table_exists(conn, "paper_equity"):
            modes_present = sorted(
                str(r["mode"])
                for r in conn.execute(
                    "SELECT DISTINCT mode FROM paper_equity WHERE strategy_id = ?",
                    (strategy_id,),
                )
            )

        return PaperBook(
            strategy_id=strategy_id,
            mode=mode,
            equity=tuple(equity),
            equity_start=equity_start,
            cash=cash,
            positions=positions,
            fills=tuple(fills),
            closed_pnls=closed_pnls,
            modes_present=tuple(modes_present),
        )
    finally:
        if own:
            conn.close()


def _parse_positions(raw: Any) -> dict[str, float]:
    if raw is None:
        return {}
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return {}
    if not isinstance(parsed, dict):
        return {}
    out: dict[str, float] = {}
    for symbol, size in parsed.items():
        try:
            out[str(symbol)] = float(size)
        except (TypeError, ValueError):
            continue
    return out


def _read_closed_pnls(
    conn: sqlite3.Connection, strategy_id: str, mode: str
) -> tuple[float, ...] | None:
    """Closed-trade pnl, when the store carries it.

    Two shapes are accepted, newest first: a nullable ``pnl`` column on
    ``paper_trades`` (the runner's own trade model already has one), then a
    ``paper_closed_trades(strategy_id, mode, pnl)`` table. ``None`` means no
    source exists — the current runner schema, where a paper fill has no pnl.
    """
    if "pnl" in _columns(conn, "paper_trades"):
        rows = conn.execute(
            "SELECT pnl FROM paper_trades "
            "WHERE strategy_id = ? AND mode = ? AND pnl IS NOT NULL"
            f"{_order_clause(conn, 'paper_trades', 'ts_ms', 'id')}",
            (strategy_id, mode),
        ).fetchall()
        return tuple(float(r["pnl"]) for r in rows)
    if _table_exists(conn, "paper_closed_trades"):
        rows = conn.execute(
            "SELECT pnl FROM paper_closed_trades "
            "WHERE strategy_id = ? AND mode = ? AND pnl IS NOT NULL"
            f"{_order_clause(conn, 'paper_closed_trades', 'ts_ms', 'id')}",
            (strategy_id, mode),
        ).fetchall()
        return tuple(float(r["pnl"]) for r in rows)
    return None


# ── small stats helpers (stdlib only) ────────────────────────────────────────


def _round(value: float | None) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(value, DECIMALS)


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _stdev(xs: Sequence[float]) -> float | None:
    """Sample standard deviation (n-1); ``None`` below two observations."""
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    var = sum((x - m) ** 2 for x in xs) / (len(xs) - 1)
    return math.sqrt(var)


def _downside_dev(xs: Sequence[float]) -> float | None:
    """Downside deviation on ``min(r, 0)`` (population form, as the tear sheet)."""
    if not xs:
        return None
    return math.sqrt(sum(min(x, 0.0) ** 2 for x in xs) / len(xs))


def _returns(book: PaperBook) -> list[float]:
    """Daily simple returns, seeded with ``equity_start`` when it is usable."""
    values = [v for _, _, v in book.equity]
    if book.equity_start is not None and book.equity_start > 0:
        values = [book.equity_start, *values]
    out: list[float] = []
    for prev, cur in zip(values, values[1:]):
        if prev > 0:
            out.append(cur / prev - 1.0)
    return out


def _iso_from_ms(ms: int | None) -> str:
    if ms is None:
        return ""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _coverage(book: PaperBook) -> dict[str, Any]:
    if not book.equity:
        return {"start": "", "end": "", "rows": 0}
    return {"start": book.equity[0][0], "end": book.equity[-1][0], "rows": len(book.equity)}


def _envelope(
    value: float | None,
    *,
    reason: str | None = None,
    detail: str = "",
    n: int | None = None,
    need: int | None = None,
    coverage: dict[str, Any] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One metric with its value, why it may be missing, and what it rests on."""
    out: dict[str, Any] = {
        "value": _round(value),
        "available": value is not None,
        "reason": None if value is not None else reason,
        "detail": "" if value is not None else detail,
        "n": n,
        "need": need,
        "coverage": coverage,
    }
    if extra:
        out.update({k: _round(v) if isinstance(v, float) else v for k, v in extra.items()})
    return out


# ── per-book metrics ─────────────────────────────────────────────────────────


def book_metrics(book: PaperBook) -> dict[str, dict[str, Any]]:
    """Every headline metric for one book, as an honesty envelope.

    The envelope is the only place a missing value has a reason; the
    ``TearsheetData`` file repeats the available values and says ``—`` (``None``)
    where the schema allows it.
    """
    cov = _coverage(book)
    rows = len(book.equity)
    rets = _returns(book)
    metrics: dict[str, dict[str, Any]] = {}

    if rows >= MIN_RETURN_ROWS and book.equity:
        start = book.equity_start if (book.equity_start or 0) > 0 else book.equity[0][2]
        last = book.equity[-1][2]
        net = last - float(start or 0.0)
        metrics["total_return"] = _envelope(
            (last / start - 1.0) * 100.0 if start else None,
            reason="no_start_equity",
            detail="no positive equity_start or first row to measure from",
            n=rows,
            need=MIN_RETURN_ROWS,
            coverage=cov,
            extra={"net_profit": net, "initial_capital": float(start or 0.0), "final_equity": last},
        )
        peak = float(start or last)
        worst = 0.0
        for _, _, v in book.equity:
            peak = max(peak, v)
            if peak > 0:
                worst = min(worst, v / peak - 1.0)
        metrics["max_drawdown"] = _envelope(
            worst * 100.0, n=rows, need=MIN_RETURN_ROWS, coverage=cov
        )
    else:
        detail = f"{rows} of {MIN_RETURN_ROWS} equity rows"
        metrics["total_return"] = _envelope(
            None,
            reason="insufficient_equity_rows",
            detail=detail,
            n=rows,
            need=MIN_RETURN_ROWS,
            coverage=cov,
        )
        metrics["max_drawdown"] = _envelope(
            None,
            reason="insufficient_equity_rows",
            detail=detail,
            n=rows,
            need=MIN_RETURN_ROWS,
            coverage=cov,
        )

    ratio_ok = rows >= MIN_RATIO_ROWS and len(rets) >= 2
    ratio_detail = f"{rows} of {MIN_RATIO_ROWS} equity rows"
    if not ratio_ok:
        for name in ("volatility", "sharpe", "sortino", "calmar"):
            metrics[name] = _envelope(
                None,
                reason="insufficient_equity_rows",
                detail=ratio_detail,
                n=rows,
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )
    else:
        sd = _stdev(rets)
        mean = _mean(rets)
        n_rets = len(rets)
        metrics["volatility"] = (
            _envelope(sd * math.sqrt(ANN) * 100.0, n=n_rets, need=MIN_RATIO_ROWS, coverage=cov)
            if sd is not None
            else _envelope(
                None,
                reason="insufficient_returns",
                detail=f"{n_rets} of 2 returns",
                n=n_rets,
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )
        )
        if sd and mean is not None:
            metrics["sharpe"] = _envelope(
                mean / sd * math.sqrt(ANN), n=n_rets, need=MIN_RATIO_ROWS, coverage=cov
            )
        else:
            metrics["sharpe"] = _envelope(
                None,
                reason="zero_variance",
                detail="no dispersion in the equity path to divide by",
                n=n_rets,
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )
        dd = _downside_dev(rets)
        if dd and mean is not None:
            metrics["sortino"] = _envelope(
                mean / dd * math.sqrt(ANN), n=n_rets, need=MIN_RATIO_ROWS, coverage=cov
            )
        else:
            metrics["sortino"] = _envelope(
                None,
                reason="no_downside_returns",
                detail="no negative daily return in the window",
                n=n_rets,
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )
        dd_pct = metrics["max_drawdown"]["value"]
        ann_ret = None
        days = _day_span(book)
        if rows >= MIN_RETURN_ROWS:
            first = book.equity_start if (book.equity_start or 0) > 0 else book.equity[0][2]
            last = book.equity[-1][2]
            if first and last is not None and days:
                ann_ret = ((last / first) ** (ANN / days) - 1.0) * 100.0
        if ann_ret is not None and dd_pct:
            metrics["calmar"] = _envelope(
                ann_ret / abs(dd_pct), n=rows, need=MIN_RATIO_ROWS, coverage=cov
            )
        else:
            metrics["calmar"] = _envelope(
                None,
                reason="no_drawdown" if not dd_pct else "insufficient_equity_rows",
                detail="calmar needs a non-zero drawdown and a dated window",
                n=rows,
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )

    metrics.update(_trade_metrics(book, cov))
    return metrics


def _day_span(book: PaperBook) -> int | None:
    if len(book.equity) < 2:
        return None
    try:
        first = datetime.fromisoformat(book.equity[0][0]).date()
        last = datetime.fromisoformat(book.equity[-1][0]).date()
    except ValueError:
        return None
    days = (last - first).days
    return days if days > 0 else None


def _trade_metrics(book: PaperBook, cov: dict[str, Any]) -> dict[str, dict[str, Any]]:
    n_fills = len(book.fills)
    out: dict[str, dict[str, Any]] = {
        "trades": _envelope(
            float(n_fills),
            n=n_fills,
            need=None,
            coverage=cov,
            extra={"population": "paper_fills"},
        )
    }
    pnls = book.closed_pnls
    if pnls is None:
        detail = f"{n_fills} paper fills carry no closed-trade pnl"
        for name in ("win_rate", "profit_factor", "avg_trade"):
            out[name] = _envelope(
                None,
                reason="no_closed_trade_pnl_source",
                detail=detail,
                n=0,
                need=None,
                coverage=cov,
            )
        return out

    n = len(pnls)
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    k = len(wins)
    if n == 0:
        for name in ("win_rate", "profit_factor", "avg_trade"):
            out[name] = _envelope(
                None, reason="no_closed_trades", detail="0 closed trades", n=0, coverage=cov
            )
        return out

    ci = wilson(k, n)
    extra = {
        "k": k,
        "refused": n < REFUSE_FLOOR,
        "low_sample": n < WARN_FLOOR,
        "ci95": None if ci is None else [round(ci.lo, DECIMALS), round(ci.hi, DECIMALS)],
    }
    if n < REFUSE_FLOOR:
        out["win_rate"] = _envelope(
            None,
            reason="refused_below_floor",
            detail=f"REFUSED — n < {REFUSE_FLOOR} (n={n})",
            n=n,
            need=REFUSE_FLOOR,
            coverage=cov,
            extra=extra,
        )
    else:
        out["win_rate"] = _envelope(
            k / n * 100.0, n=n, need=REFUSE_FLOOR, coverage=cov, extra=extra
        )

    gross_profit = sum(wins)
    gross_loss = -sum(losses)
    if gross_loss > 0:
        out["profit_factor"] = _envelope(
            gross_profit / gross_loss, n=n, need=REFUSE_FLOOR, coverage=cov
        )
    else:
        out["profit_factor"] = _envelope(
            None,
            reason="no_losses",
            detail="no losing closed trade in the sample",
            n=n,
            need=REFUSE_FLOOR,
            coverage=cov,
        )
    out["avg_trade"] = _envelope(
        sum(pnls) / n,
        n=n,
        need=REFUSE_FLOOR,
        coverage=cov,
        extra={"net_closed_pnl": sum(pnls)},
    )
    return out


# ── TearsheetData assembly ───────────────────────────────────────────────────


def _stat_block(book: PaperBook, metrics: dict[str, dict[str, Any]]) -> StatBlock:
    pnls = book.closed_pnls or ()
    wins = sum(1 for p in pnls if p > 0)
    losses = sum(1 for p in pnls if p < 0)
    wr = metrics["win_rate"]
    ci = wr.get("ci95")
    return StatBlock(
        trades=len(pnls) if book.closed_pnls is not None else len(book.fills),
        net_profit=_round(metrics["total_return"].get("net_profit")) or 0.0,
        net_profit_pct=_round(metrics["total_return"].get("value")) or 0.0,
        gross_profit=_round(sum(p for p in pnls if p > 0)) if pnls else None,
        gross_loss=_round(-sum(p for p in pnls if p < 0)) if pnls else None,
        percent_profitable=_round(wr["value"]) or 0.0,
        profit_factor=metrics["profit_factor"]["value"],
        avg_trade=metrics["avg_trade"]["value"] or 0.0,
        wins=wins,
        losses=losses,
        win_rate_n=wr.get("n") if book.closed_pnls is not None else None,
        win_rate_ci95=None if ci is None else (float(ci[0]), float(ci[1])),
    )


def _symbols(book: PaperBook) -> str:
    seen = {f.symbol for f in book.fills if f.symbol}
    if not seen:
        return ""
    if len(seen) == 1:
        return next(iter(seen))
    return "MULTI"


def _notes(book: PaperBook, metrics: dict[str, dict[str, Any]]) -> list[str]:
    cov = _coverage(book)
    out: list[str] = []
    if book.modes_present and book.mode not in book.modes_present:
        out.append(
            f"no '{book.mode}' rows for this book; the store holds {', '.join(book.modes_present)}"
        )
    out.append(f"coverage {cov['start'] or '—'}..{cov['end'] or '—'} ({cov['rows']} equity rows)")
    unavailable = [
        f"{name}: {m['detail'] or m['reason']}"
        for name, m in sorted(metrics.items())
        if not m["available"] and name != "trades"
    ]
    out.extend(unavailable)
    if metrics["trades"]["available"]:
        out.append(
            f"{int(metrics['trades']['value'] or 0)} paper fills in the trade log — "
            "fills, not closed round trips"
        )
    if book.positions:
        out.append(
            "gross exposure unavailable: the store holds position sizes without marks, "
            "so no USD exposure is asserted"
        )
    return out


def _current_signal(book: PaperBook) -> CurrentSignal:
    gross = sum(book.positions.values())
    if not book.positions or abs(gross) < 1e-12:
        position = "flat"
    else:
        position = "long" if gross > 0 else "short"
    return CurrentSignal(
        position=position,
        entry_label="paper",
        last_signal_date=book.equity[-1][0] if book.equity else "",
    )


def _trade_records(book: PaperBook) -> list[TradeRecord]:
    """Paper fills, mapped 1:1. A fill has no pnl, so ``pnl`` stays 0.0."""
    out: list[TradeRecord] = []
    for i, f in enumerate(book.fills, 1):
        out.append(
            TradeRecord(
                n=i,
                direction="short" if f.side == "sell" else "long",
                entry_label=f.symbol,
                entry_date=_iso_from_ms(f.ts_ms),
                entry_price=_round(f.px) or 0.0,
                qty=_round(f.size) or 0.0,
                exit_reason="paper_fill",
            )
        )
    return out


def _book_to_tearsheet(
    book: PaperBook,
    metrics: dict[str, dict[str, Any]],
    *,
    generated_at: str,
    data_source: str,
) -> TearsheetData:
    cov = _coverage(book)
    ret = metrics["total_return"]
    dd = metrics["max_drawdown"]
    initial = (
        book.equity_start
        if (book.equity_start or 0) > 0
        else (book.equity[0][2] if book.equity else 0.0)
    )
    final = book.equity[-1][2] if book.equity else 0.0
    equity_points = [SeriesPoint(t=day, v=_round(v) or 0.0) for day, _, v in book.equity]
    dd_points: list[SeriesPoint] = []
    if len(book.equity) >= MIN_RETURN_ROWS:
        peak = initial if initial > 0 else book.equity[0][2]
        for day, _, v in book.equity:
            peak = max(peak, v)
            dd_points.append(
                SeriesPoint(t=day, v=_round((v / peak - 1.0) * 100.0) if peak > 0 else 0.0)
            )
    return TearsheetData(
        strategy=book.strategy_id,
        symbol=_symbols(book),
        engine="paper",
        generated_at=generated_at,
        data_source=data_source,
        period_start=cov["start"],
        period_end=cov["end"],
        bars=0,
        initial_capital=_round(initial) or 0.0,
        final_equity=_round(final) or 0.0,
        net_profit=_round(ret.get("net_profit")) or 0.0,
        net_profit_pct=ret["value"] or 0.0,
        max_drawdown_pct=dd["value"] or 0.0,
        sharpe_ratio=metrics["sharpe"]["value"],
        sortino_ratio=metrics["sortino"]["value"],
        calmar_ratio=metrics["calmar"]["value"],
        profit_factor=metrics["profit_factor"]["value"],
        win_rate_pct=metrics["win_rate"]["value"],
        total_trades=int(metrics["trades"]["value"] or 0),
        avg_trade=metrics["avg_trade"]["value"] or 0.0,
        overall=_stat_block(book, metrics),
        equity_curve=equity_points,
        drawdown_curve=dd_points,
        trades=_trade_records(book),
        notes=_notes(book, metrics),
        current_signal=_current_signal(book),
    )


def _store_asof(conn: sqlite3.Connection) -> str:
    stamps: list[int] = []
    if _table_exists(conn, "paper_equity"):
        row = conn.execute("SELECT MAX(at_ms) AS m FROM paper_equity").fetchone()
        if row is not None and row["m"] is not None:
            stamps.append(int(row["m"]))
    if _table_exists(conn, "paper_trades"):
        row = conn.execute("SELECT MAX(ts_ms) AS m FROM paper_trades").fetchone()
        if row is not None and row["m"] is not None:
            stamps.append(int(row["m"]))
    return _iso_from_ms(max(stamps)) if stamps else ""


def from_paper_book(
    db_path: str | Path,
    strategy_id: str,
    *,
    mode: str = "paper",
    generated_at: str | None = None,
    data_source: str | None = None,
) -> TearsheetData:
    """One paper book as ``TearsheetData`` (engine=``paper``, schema 1.4).

    ``generated_at`` defaults to the store's newest data timestamp, not the wall
    clock, so repeated runs over one store produce identical bytes.
    """
    conn = _readonly_connect(db_path)
    try:
        book = read_paper_book(db_path, strategy_id, mode=mode, conn=conn)
        return _book_to_tearsheet(
            book,
            book_metrics(book),
            generated_at=generated_at or _store_asof(conn),
            data_source=data_source if data_source is not None else _data_source(db_path),
        )
    finally:
        conn.close()


# ── portfolio aggregate ──────────────────────────────────────────────────────


def _data_source(db_path: str | Path) -> str:
    return f"paper sqlite {Path(db_path).name} · read-only"


def _aggregate_series(books: Sequence[PaperBook]) -> list[tuple[str, float]]:
    """Sum the books on days every book reports; no forward fill, no mixing."""
    if not books or any(not b.equity for b in books):
        return []
    maps = [{day: v for day, _, v in b.equity} for b in books]
    common = set(maps[0]).intersection(*[set(m) for m in maps[1:]])
    return [(day, sum(m[day] for m in maps)) for day in sorted(common)]


def _portfolio_metrics(series: Sequence[tuple[str, float]], books: Sequence[PaperBook]) -> dict:
    """Portfolio metrics; the same floors, computed on the summed book path."""
    if not series:
        empty = {"start": "", "end": "", "rows": 0}
        why = "no_common_equity_days" if books else "no_books"
        detail = (
            "no day on which every book reports an equity row"
            if books
            else "the store holds no books for the requested mode"
        )
        return {
            "total_return": _envelope(
                None, reason=why, detail=detail, n=0, need=MIN_RETURN_ROWS, coverage=empty
            ),
            "max_drawdown": _envelope(
                None, reason=why, detail=detail, n=0, need=MIN_RETURN_ROWS, coverage=empty
            ),
            "volatility": _envelope(
                None, reason=why, detail=detail, n=0, need=MIN_RATIO_ROWS, coverage=empty
            ),
            "sharpe": _envelope(
                None, reason=why, detail=detail, n=0, need=MIN_RATIO_ROWS, coverage=empty
            ),
        }
    initial = sum(
        (b.equity_start if (b.equity_start or 0) > 0 else (b.equity[0][2] if b.equity else 0.0))
        or 0.0
        for b in books
    )
    cov = {"start": series[0][0], "end": series[-1][0], "rows": len(series)}
    last = series[-1][1]
    ret = (last / initial - 1.0) * 100.0 if initial else None
    peak = initial if initial > 0 else last
    worst = 0.0
    for _, v in series:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1.0)
    values = [initial, *[v for _, v in series]] if initial > 0 else [v for _, v in series]
    rets = [b / a - 1.0 for a, b in zip(values, values[1:]) if a > 0]
    sd = _stdev(rets)
    mean = _mean(rets)
    # The 2-row floor applies to the aggregate exactly as it does to a book: one
    # marked day is a point, not a return.
    if len(series) >= MIN_RETURN_ROWS and ret is not None:
        out = {
            "total_return": _envelope(
                ret,
                n=len(series),
                need=MIN_RETURN_ROWS,
                coverage=cov,
                extra={
                    "net_profit": last - initial,
                    "initial_capital": initial,
                    "final_equity": last,
                },
            ),
            "max_drawdown": _envelope(
                worst * 100.0, n=len(series), need=MIN_RETURN_ROWS, coverage=cov
            ),
        }
    else:
        why = "no_start_equity" if ret is None else "insufficient_equity_rows"
        detail = (
            "no positive opening equity across the books"
            if ret is None
            else f"{len(series)} of {MIN_RETURN_ROWS} common equity rows"
        )
        out = {
            "total_return": _envelope(
                None, reason=why, detail=detail, n=len(series), need=MIN_RETURN_ROWS, coverage=cov
            ),
            "max_drawdown": _envelope(
                None, reason=why, detail=detail, n=len(series), need=MIN_RETURN_ROWS, coverage=cov
            ),
        }
    ratio_ok = len(series) >= MIN_RATIO_ROWS and len(rets) >= 2
    if ratio_ok and sd and mean is not None:
        out["volatility"] = _envelope(
            sd * math.sqrt(ANN) * 100.0, n=len(rets), need=MIN_RATIO_ROWS, coverage=cov
        )
        out["sharpe"] = _envelope(
            mean / sd * math.sqrt(ANN), n=len(rets), need=MIN_RATIO_ROWS, coverage=cov
        )
    else:
        for name in ("volatility", "sharpe"):
            out[name] = _envelope(
                None,
                reason="insufficient_equity_rows",
                detail=f"{len(series)} of {MIN_RATIO_ROWS} equity rows",
                n=len(series),
                need=MIN_RATIO_ROWS,
                coverage=cov,
            )
    return out


def _allocation(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The store's own sizing policy, or ``None``. Never a constant, never prose."""
    for key in ALLOCATION_POLICY_KEYS:
        raw = _kv_get(conn, key)
        if raw is None:
            continue
        if isinstance(raw, dict):
            policy = raw.get("policy") or raw.get("id") or raw.get("name")
        else:
            policy = raw
        if not isinstance(policy, str) or not policy.strip():
            continue
        block: dict[str, Any] = {"source_key": key, "policy": policy.strip()}
        if isinstance(raw, dict):
            block["record"] = raw
        return block
    return None


def build_paper_portfolio(
    db_path: str | Path,
    *,
    books: Iterable[str] | None = None,
    mode: str = "paper",
    generated_at: str | None = None,
    include_empty_books: bool = True,
) -> dict[str, Any]:
    """The portfolio-level aggregate for the paper books in one store."""
    conn = _readonly_connect(db_path)
    try:
        resolved = list(PAPER_BOOKS if books is None else books)
        read = [read_paper_book(db_path, b, mode=mode, conn=conn) for b in resolved]
        if not include_empty_books:
            read = [b for b in read if b.equity]
        generated = generated_at or _store_asof(conn)
        source = _data_source(db_path)
        series = _aggregate_series(read)

        warnings: list[str] = []
        allocations = _allocation(conn)
        if allocations is None:
            warnings.append("allocation copy omitted: the store records no runtime sizing policy")
        for b in read:
            if b.modes_present and mode not in b.modes_present:
                warnings.append(
                    f"{b.strategy_id}: no '{mode}' rows (store holds {', '.join(b.modes_present)})"
                )
        if read and not series:
            warnings.append("portfolio aggregate unavailable: no day on which every book reports")

        book_entries = []
        for b in read:
            metrics = book_metrics(b)
            sheet = _book_to_tearsheet(b, metrics, generated_at=generated, data_source=source)
            book_entries.append(
                {
                    "strategy": b.strategy_id,
                    "symbol": sheet.symbol,
                    "final_equity": sheet.final_equity,
                    "initial_capital": sheet.initial_capital,
                    "net_profit": sheet.net_profit,
                    "net_profit_pct": sheet.net_profit_pct,
                    "max_drawdown_pct": sheet.max_drawdown_pct,
                    "total_trades": sheet.total_trades,
                    "fills": len(b.fills),
                    "equity_rows": len(b.equity),
                    "coverage": _coverage(b),
                    "metrics": metrics,
                }
            )

        payload: dict[str, Any] = {
            "schema_version": "1.4",
            "artifact": "paper_portfolio",
            "mode": mode,
            "generated_at": generated,
            "data_source": source,
            "books": book_entries,
            "portfolio": {
                "book_count": len(read),
                "initial_capital": _round(sum(e["initial_capital"] for e in book_entries)),
                "final_equity": _round(sum(e["final_equity"] for e in book_entries)),
                "aggregate_basis": "common_days_all_books",
                "coverage": {
                    "start": series[0][0] if series else "",
                    "end": series[-1][0] if series else "",
                    "rows": len(series),
                },
                "equity_curve": [{"t": d, "v": _round(v)} for d, v in series],
                "metrics": _portfolio_metrics(series, read),
            },
            "warnings": warnings,
        }
        if allocations is not None:
            payload["allocation"] = allocations
        return payload
    finally:
        conn.close()


# ── writing ──────────────────────────────────────────────────────────────────


def _write_json(path: Path, payload: Any) -> str:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def emit_paper_tearsheets(
    db_path: str | Path,
    out_dir: str | Path,
    *,
    books: Iterable[str] | None = None,
    mode: str = "paper",
    generated_at: str | None = None,
) -> dict[str, str]:
    """Write ``books/<id>.json`` (TearsheetData) + ``portfolio.json``; return sha256s."""
    out = Path(out_dir)
    resolved = list(PAPER_BOOKS if books is None else books)
    conn = _readonly_connect(db_path)
    try:
        generated = generated_at or _store_asof(conn)
        source = _data_source(db_path)
        digests: dict[str, str] = {}
        for strategy_id in resolved:
            book = read_paper_book(db_path, strategy_id, mode=mode, conn=conn)
            sheet = _book_to_tearsheet(
                book, book_metrics(book), generated_at=generated, data_source=source
            )
            payload = json.loads(sheet.to_json())  # the contract's own pruning
            digests[f"books/{strategy_id}.json"] = _write_json(
                out / "books" / f"{strategy_id}.json", payload
            )
    finally:
        conn.close()
    portfolio = build_paper_portfolio(db_path, books=resolved, mode=mode, generated_at=generated)
    digests["portfolio.json"] = _write_json(out / "portfolio.json", portfolio)
    return digests


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m digiquant.tearsheet_paper",
        description=(
            "Adapt a strategy-runner paper book sqlite store into TearsheetData JSON "
            "(read-only) plus a portfolio aggregate."
        ),
    )
    parser.add_argument("--db", required=True, help="path to the paper sqlite store")
    parser.add_argument("--out", required=True, help="output directory for the JSON files")
    parser.add_argument("--mode", default="paper", help="store mode to read (default: paper)")
    parser.add_argument(
        "--book",
        dest="books",
        action="append",
        help="book id to emit (repeatable; default: the four paper books)",
    )
    parser.add_argument(
        "--generated-at",
        default=None,
        help="ISO timestamp to stamp (default: the store's newest data timestamp)",
    )
    args = parser.parse_args(argv)
    try:
        digests = emit_paper_tearsheets(
            args.db,
            args.out,
            books=args.books,
            mode=args.mode,
            generated_at=args.generated_at,
        )
    except (FileNotFoundError, UncheckpointedWalError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for name in sorted(digests):
        print(f"{digests[name]}  {name}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
