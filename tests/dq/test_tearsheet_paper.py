"""Tests for the paper-book -> TearsheetData adapter (``tearsheet_paper``).

Fixtures synthesize the strategy runner's own store shape (``worker/src/store.ts``:
``paper_account`` / ``paper_equity`` / ``paper_trades`` / ``kv``) so the adapter is
exercised against the schema it will meet in production, not a convenient one.
Every honesty rule is pinned: the 30-row ratio floor, the 2-row return floor, the
dash for paper fills without closed-trade pnl, the Wilson interval, REFUSED below
n=10, and allocation copy that is read from the store or omitted.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from digiquant.stats.honesty import REFUSE_FLOOR, WARN_FLOOR, wilson
from digiquant.tearsheet_data import SCHEMA_VERSION, TearsheetData
from digiquant.tearsheet_paper import (
    MIN_RATIO_ROWS,
    MIN_RETURN_ROWS,
    PAPER_BOOKS,
    UncheckpointedWalError,
    build_paper_portfolio,
    emit_paper_tearsheets,
    from_paper_book,
    read_paper_book,
)

REPO = Path(__file__).resolve().parents[2]

# The runner's DDL, verbatim from worker/src/store.ts.
RUNNER_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS events (id TEXT, hash TEXT, ts_ms INTEGER, "
    "seen_at INTEGER, mode TEXT, status TEXT, detail TEXT, PRIMARY KEY(id, hash, mode))",
    "CREATE TABLE IF NOT EXISTS paper_trades (id INTEGER PRIMARY KEY AUTOINCREMENT, "
    "ts_ms INTEGER, mode TEXT, symbol TEXT, side TEXT, size REAL, px REAL, fee REAL, "
    "strategy_id TEXT)",
    "CREATE TABLE IF NOT EXISTS paper_account (strategy_id TEXT, mode TEXT, cash REAL, "
    "positions TEXT, equity_start REAL, created_at INTEGER, updated_at INTEGER, "
    "PRIMARY KEY(strategy_id, mode))",
    "CREATE TABLE IF NOT EXISTS paper_equity (strategy_id TEXT, day TEXT, mode TEXT, "
    "at_ms INTEGER, equity_usd REAL, net_flow_usd REAL, PRIMARY KEY(strategy_id, day, mode))",
    "CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT)",
)

DAYS = ("2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22")
START = 26250.37
_BASE_DAY = datetime(2026, 11, 18, tzinfo=timezone.utc).date()


def _days(n: int) -> list[str]:
    return [(_BASE_DAY + timedelta(days=i)).isoformat() for i in range(n)]


def _at_ms(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp() * 1000)


class Store:
    """A synthesized runner store. Writes only what a test asks for."""

    def __init__(self, path: Path, *, pnl_column: bool = False, kv: dict | None = None):
        self.path = path
        self.pnl_column = pnl_column
        self.conn = sqlite3.connect(path)
        for ddl in RUNNER_SCHEMA:
            self.conn.execute(ddl)
        if pnl_column:
            self.conn.execute("ALTER TABLE paper_trades ADD COLUMN pnl REAL")
        for key, value in (kv or {}).items():
            self.conn.execute("INSERT INTO kv (key, value) VALUES (?, ?)", (key, json.dumps(value)))
        self.conn.commit()

    def account(
        self,
        strategy_id: str,
        *,
        equity_start: float = START,
        cash: float | None = None,
        positions: dict | None = None,
        mode: str = "paper",
    ) -> "Store":
        self.conn.execute(
            "INSERT INTO paper_account (strategy_id, mode, cash, positions, equity_start, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                strategy_id,
                mode,
                equity_start if cash is None else cash,
                json.dumps(positions or {}),
                equity_start,
                _at_ms(DAYS[0]),
                _at_ms(DAYS[-1]),
            ),
        )
        self.conn.commit()
        return self

    def equity(self, strategy_id: str, values, *, days=None, mode: str = "paper") -> "Store":
        days = list(days or _days(len(values)))
        assert len(days) == len(values)
        for day, value in zip(days, values):
            self.conn.execute(
                "INSERT INTO paper_equity (strategy_id, day, mode, at_ms, equity_usd, "
                "net_flow_usd) VALUES (?, ?, ?, ?, ?, 0.0)",
                (strategy_id, day, mode, _at_ms(day), float(value)),
            )
        self.conn.commit()
        return self

    def fills(self, strategy_id: str, rows, *, pnls=None, mode: str = "paper") -> "Store":
        columns = "ts_ms, mode, symbol, side, size, px, fee, strategy_id"
        if self.pnl_column:
            columns += ", pnl"
        placeholders = ", ".join("?" * len(columns.split(", ")))
        for i, (ts_ms, symbol, side, size, px, fee) in enumerate(rows):
            values = [ts_ms, mode, symbol, side, size, px, fee, strategy_id]
            if self.pnl_column:
                values.append(None if pnls is None else float(pnls[i]))
            self.conn.execute(
                f"INSERT INTO paper_trades ({columns}) VALUES ({placeholders})", tuple(values)
            )
        self.conn.commit()
        return self

    def close(self) -> None:
        self.conn.close()


RSPS_FILLS = [
    (1794967200425, "BTC", "buy", 0.01, 91000.0, 0.455),
    (1794970800425, "ETH", "sell", 0.5, 3000.0, 0.75),
    (1794974400425, "SOL", "buy", 2.0, 140.0, 0.14),
    (1794978000425, "BTC", "sell", 0.01, 91500.0, 0.4575),
    (1794981600425, "ETH", "buy", 0.5, 2980.0, 0.745),
    (1794985200425, "SOL", "sell", 2.0, 142.0, 0.142),
    (1794988800425, "BTC", "buy", 0.012, 91200.0, 0.5472),
    (1794992400425, "ETH", "sell", 0.4, 3010.0, 0.602),
    (1794996000425, "SOL", "buy", 1.5, 141.0, 0.10575),
    (1794999600425, "BTC", "sell", 0.012, 90800.0, 0.5448),
    (1795003200425, "ETH", "buy", 0.4, 2995.0, 0.599),
    (1795006800425, "SOL", "sell", 1.5, 139.5, 0.104625),
    (1795010400425, "BTC", "buy", 0.005, 90600.0, 0.2265),
]


def _flat_books(store: Store) -> Store:
    for book in PAPER_BOOKS:
        store.account(book).equity(book, [START] * len(DAYS))
    return store


@pytest.fixture()
def store(tmp_path):
    s = Store(tmp_path / "main.sqlite")
    yield s
    s.close()


@pytest.fixture()
def live_like(tmp_path):
    """The four paper books as they are today: flat, 5 rows, RSPS with 13 fills."""
    s = Store(tmp_path / "main.sqlite")
    for book in ("btc-long-short", "eth-long-short", "sol-long-short"):
        s.account(book).equity(book, [START] * len(DAYS))
    s.account("prof-adams-rsps", cash=26182.7313638987, equity_start=START).equity(
        "prof-adams-rsps",
        [26179.5586768875, 26179.5586768875, 26182.7313638987, 26182.7313638987, 26182.7313638987],
    )
    s.fills("prof-adams-rsps", RSPS_FILLS)
    yield s
    s.close()


# ── 1. contract shape ────────────────────────────────────────────────────────


def test_book_payload_validates_against_tearsheet_data(live_like):
    sheet = from_paper_book(live_like.path, "prof-adams-rsps")
    payload = json.loads(sheet.to_json())
    again = TearsheetData.model_validate(payload)
    assert again.schema_version == SCHEMA_VERSION == "1.4"
    assert again.strategy == "prof-adams-rsps"
    assert again.engine == "paper"
    assert again.total_trades == len(RSPS_FILLS)
    assert again.symbol == "MULTI"
    assert len(again.equity_curve) == len(DAYS)
    assert again.current_signal is not None and again.current_signal.position == "flat"


def test_generated_at_is_the_store_asof_not_the_wall_clock(live_like):
    sheet = from_paper_book(live_like.path, "prof-adams-rsps")
    assert sheet.generated_at == "2026-11-22T00:00:00Z"
    explicit = from_paper_book(
        live_like.path, "prof-adams-rsps", generated_at="2026-11-23T01:45:00Z"
    )
    assert explicit.generated_at == "2026-11-23T01:45:00Z"


# ── 2. the 30-row ratio floor ────────────────────────────────────────────────


def test_ratios_are_dash_under_the_30_row_floor(store):
    _flat_books(store)
    metrics = build_paper_portfolio(store.path, books=[PAPER_BOOKS[0]])["books"][0]["metrics"]
    for name in ("volatility", "sharpe", "sortino", "calmar"):
        m = metrics[name]
        assert m["value"] is None and m["available"] is False
        assert m["reason"] == "insufficient_equity_rows"
        assert m["n"] == len(DAYS) and m["need"] == MIN_RATIO_ROWS
        assert m["coverage"] == {"start": DAYS[0], "end": DAYS[-1], "rows": len(DAYS)}
        assert f"{len(DAYS)} of {MIN_RATIO_ROWS}" in m["detail"]
    sheet = from_paper_book(store.path, PAPER_BOOKS[0])
    assert sheet.sharpe_ratio is None and sheet.sortino_ratio is None
    assert sheet.calmar_ratio is None
    assert any("of 30" in note for note in sheet.notes)


def test_ratios_available_at_the_30_row_floor(store):
    values = [START * (1.0 + 0.001 * ((i % 5) - 2)) for i in range(MIN_RATIO_ROWS)]
    store.account("btc-long-short").equity("btc-long-short", values)
    metrics = build_paper_portfolio(store.path, books=["btc-long-short"])["books"][0]["metrics"]
    assert metrics["sharpe"]["available"] is True
    assert metrics["volatility"]["available"] is True
    assert metrics["sharpe"]["n"] == MIN_RATIO_ROWS
    assert metrics["sharpe"]["need"] == MIN_RATIO_ROWS


def test_short_curve_book_stays_under_the_floor(store):
    store.account("eth-long-short").equity("eth-long-short", [START] * 29)
    sheet = from_paper_book(store.path, "eth-long-short")
    assert sheet.sharpe_ratio is None
    metrics = build_paper_portfolio(store.path, books=["eth-long-short"])["books"][0]["metrics"]
    assert metrics["sharpe"]["n"] == 29 and metrics["sharpe"]["need"] == 30


# ── 3. the 2-row floor for return and drawdown ───────────────────────────────


def test_return_and_drawdown_need_two_rows(store):
    store.account("sol-long-short").equity("sol-long-short", [START])
    metrics = build_paper_portfolio(store.path, books=["sol-long-short"])["books"][0]["metrics"]
    for name in ("total_return", "max_drawdown"):
        assert metrics[name]["available"] is False
        assert metrics[name]["reason"] == "insufficient_equity_rows"
        assert metrics[name]["need"] == MIN_RETURN_ROWS
        assert metrics[name]["n"] == 1
    sheet = from_paper_book(store.path, "sol-long-short")
    # the schema has no nullable form for these two, so the number is 0.0 and the
    # envelope above is the only source of the reason
    assert sheet.net_profit_pct == 0.0 and sheet.max_drawdown_pct == 0.0
    assert any("1 of 2" in note for note in sheet.notes)


def test_return_and_drawdown_available_with_two_rows(store):
    store.account("sol-long-short").equity("sol-long-short", [START, START * 0.99])
    metrics = build_paper_portfolio(store.path, books=["sol-long-short"])["books"][0]["metrics"]
    assert metrics["total_return"]["available"] is True
    assert metrics["total_return"]["value"] == pytest.approx(-1.0, abs=1e-9)
    assert metrics["max_drawdown"]["value"] == pytest.approx(-1.0, abs=1e-9)
    sheet = from_paper_book(store.path, "sol-long-short")
    assert sheet.net_profit_pct == pytest.approx(-1.0)
    assert sheet.max_drawdown_pct == pytest.approx(-1.0)
    assert len(sheet.drawdown_curve) == 2


# ── 4. win rate / profit factor for paper fills ──────────────────────────────


def test_win_rate_dash_for_paper_fills_without_closed_pnl(live_like):
    sheet = from_paper_book(live_like.path, "prof-adams-rsps")
    assert sheet.win_rate_pct is None
    assert sheet.profit_factor is None
    assert sheet.total_trades == 13
    assert len(sheet.trades) == 13
    assert sheet.trades[0].exit_reason == "paper_fill"
    assert sheet.overall.win_rate_n is None
    assert sheet.overall.percent_profitable == 0.0
    rsps = next(
        b
        for b in build_paper_portfolio(live_like.path)["books"]
        if b["strategy"] == "prof-adams-rsps"
    )
    for name in ("win_rate", "profit_factor", "avg_trade"):
        assert rsps["metrics"][name]["value"] is None
        assert rsps["metrics"][name]["reason"] == "no_closed_trade_pnl_source"
        assert "13 paper fills" in rsps["metrics"][name]["detail"]
    assert rsps["metrics"]["trades"]["available"] is True
    assert any("fills, not closed round trips" in note for note in sheet.notes)


def test_win_rate_carries_wilson_ci_when_closed_pnl_exists(tmp_path):
    s = Store(tmp_path / "pnl.sqlite", pnl_column=True)
    pnls = [10.0, -4.0, 8.0, 12.0, -2.5, 3.0, -1.0, 5.0, 9.0, -3.0, 2.0, 7.0, -6.0]
    assert sum(1 for p in pnls if p > 0) == 8
    s.account("prof-adams-rsps").equity("prof-adams-rsps", [START] * len(DAYS))
    s.fills("prof-adams-rsps", RSPS_FILLS, pnls=pnls)
    s.close()

    metrics = build_paper_portfolio(tmp_path / "pnl.sqlite", books=["prof-adams-rsps"])["books"][0][
        "metrics"
    ]
    rate = metrics["win_rate"]
    ci = wilson(8, 13)
    assert rate["available"] is True
    assert rate["value"] == pytest.approx(8 / 13 * 100.0)
    assert rate["n"] == 13 and rate["k"] == 8
    assert rate["refused"] is False and rate["low_sample"] is True
    assert rate["ci95"][0] == pytest.approx(ci.lo, abs=1e-6)
    assert rate["ci95"][1] == pytest.approx(ci.hi, abs=1e-6)
    assert metrics["profit_factor"]["available"] is True
    assert metrics["avg_trade"]["available"] is True

    sheet = from_paper_book(tmp_path / "pnl.sqlite", "prof-adams-rsps")
    assert sheet.win_rate_pct == pytest.approx(8 / 13 * 100.0)
    assert sheet.overall.win_rate_n == 13
    assert sheet.overall.win_rate_ci95 == (pytest.approx(ci.lo), pytest.approx(ci.hi))
    assert sheet.overall.wins == 8 and sheet.overall.losses == 5


def test_win_rate_refused_below_the_trade_floor(tmp_path):
    s = Store(tmp_path / "few.sqlite", pnl_column=True)
    s.account("prof-adams-rsps").equity("prof-adams-rsps", [START] * len(DAYS))
    s.fills(
        "prof-adams-rsps",
        RSPS_FILLS[:3],
        pnls=[5.0, -1.0, 2.0],
    )
    s.close()

    metrics = build_paper_portfolio(tmp_path / "few.sqlite", books=["prof-adams-rsps"])["books"][0][
        "metrics"
    ]
    rate = metrics["win_rate"]
    assert REFUSE_FLOOR == 10
    assert rate["value"] is None and rate["available"] is False
    assert rate["reason"] == "refused_below_floor"
    assert f"REFUSED — n < {REFUSE_FLOOR} (n=3)" == rate["detail"]
    assert rate["refused"] is True and rate["n"] == 3 and rate["k"] == 2
    sheet = from_paper_book(tmp_path / "few.sqlite", "prof-adams-rsps")
    assert sheet.win_rate_pct is None
    assert sheet.overall.percent_profitable == 0.0
    assert sheet.overall.win_rate_n == 3
    assert any("REFUSED" in note for note in sheet.notes)
    assert WARN_FLOOR == 30


def test_profit_factor_is_dash_without_a_losing_trade(tmp_path):
    s = Store(tmp_path / "allwin.sqlite", pnl_column=True)
    s.account("prof-adams-rsps").equity("prof-adams-rsps", [START] * len(DAYS))
    s.fills("prof-adams-rsps", RSPS_FILLS, pnls=[1.0] * len(RSPS_FILLS))
    s.close()
    metrics = build_paper_portfolio(tmp_path / "allwin.sqlite", books=["prof-adams-rsps"])["books"][
        0
    ]["metrics"]
    assert metrics["profit_factor"]["value"] is None
    assert metrics["profit_factor"]["reason"] == "no_losses"


def test_closed_pnl_reads_from_an_idless_paper_trades_table(tmp_path):
    """The adapter accepts a fill table without the runner's ``id`` column.

    ``_read_closed_pnls`` used to hard-code ``ORDER BY ts_ms, id``; on such a
    table that was an ``OperationalError``, not a fallback.
    """
    path = tmp_path / "idless.sqlite"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE paper_trades (ts_ms INTEGER, mode TEXT, symbol TEXT, side TEXT, "
        "size REAL, px REAL, fee REAL, strategy_id TEXT, pnl REAL)"
    )
    rows = [
        (
            _at_ms(DAYS[0]) + i * 1000,
            "paper",
            "BTC",
            "buy",
            0.01,
            91000.0,
            0.1,
            "btc-long-short",
            pnl,
        )
        for i, pnl in enumerate([2.0, -1.0] * 6)
    ]
    # Insert out of time order: the read must still come back sorted by ts_ms.
    conn.executemany("INSERT INTO paper_trades VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows[::-1])
    conn.commit()
    conn.close()

    book = read_paper_book(path, "btc-long-short")
    assert book.closed_pnls == tuple(pnl for _, _, _, _, _, _, _, _, pnl in rows)
    sheet = from_paper_book(path, "btc-long-short")
    assert sheet.total_trades == 12
    assert sheet.win_rate_pct == pytest.approx(50.0)
    assert sheet.overall.win_rate_n == 12


# ── 5. empty and off-mode books ──────────────────────────────────────────────


def test_empty_book_emits_an_honest_empty_payload(store):
    _flat_books(store)
    sheet = from_paper_book(store.path, "ghost-book")
    assert sheet.equity_curve == [] and sheet.trades == []
    assert sheet.total_trades == 0
    assert sheet.notes and "0 equity rows" in sheet.notes[0]
    payload = emit_paper_tearsheets(store.path, store.path.parent / "out")
    assert "books/ghost-book.json" not in payload
    portfolio = build_paper_portfolio(store.path, books=[*PAPER_BOOKS, "ghost-book"])
    ghost = next(b for b in portfolio["books"] if b["strategy"] == "ghost-book")
    assert ghost["equity_rows"] == 0
    assert ghost["metrics"]["total_return"]["reason"] == "insufficient_equity_rows"
    assert portfolio["portfolio"]["aggregate_basis"] == "common_days_all_books"
    assert portfolio["portfolio"]["metrics"]["total_return"]["reason"] == "no_common_equity_days"
    assert any("no day on which every book reports" in w for w in portfolio["warnings"])


def test_book_without_rows_in_the_requested_mode(store):
    store.account("btc-long-short", mode="live").equity(
        "btc-long-short", [START] * len(DAYS), mode="live"
    )
    sheet = from_paper_book(store.path, "btc-long-short")
    assert sheet.equity_curve == []
    assert any("holds live" in note for note in sheet.notes)
    portfolio = build_paper_portfolio(store.path, books=["btc-long-short"])
    assert any("store holds live" in w for w in portfolio["warnings"])


# ── 6. portfolio aggregate ───────────────────────────────────────────────────


def test_portfolio_sums_the_books_on_common_days(live_like):
    portfolio = build_paper_portfolio(live_like.path)
    assert portfolio["artifact"] == "paper_portfolio"
    assert portfolio["mode"] == "paper"
    assert [b["strategy"] for b in portfolio["books"]] == list(PAPER_BOOKS)
    expected = 3 * START + 26182.7313638987
    assert portfolio["portfolio"]["final_equity"] == pytest.approx(expected, abs=1e-6)
    assert portfolio["portfolio"]["coverage"]["rows"] == len(DAYS)
    assert portfolio["portfolio"]["book_count"] == 4
    assert len(portfolio["portfolio"]["equity_curve"]) == len(DAYS)
    assert portfolio["portfolio"]["metrics"]["max_drawdown"]["available"] is True
    assert portfolio["portfolio"]["metrics"]["sharpe"]["available"] is False


def test_portfolio_return_needs_two_common_days(store):
    # RSPS reports a single day, so the common window is one day: a point, not a return.
    for book in ("btc-long-short", "eth-long-short", "sol-long-short"):
        store.account(book).equity(book, [START] * len(DAYS))
    store.account("prof-adams-rsps").equity("prof-adams-rsps", [START], days=[DAYS[0]])
    portfolio = build_paper_portfolio(store.path)
    assert portfolio["portfolio"]["coverage"]["rows"] == 1
    for name in ("total_return", "max_drawdown"):
        m = portfolio["portfolio"]["metrics"][name]
        assert m["available"] is False
        assert m["reason"] == "insufficient_equity_rows"
        assert m["n"] == 1 and m["need"] == MIN_RETURN_ROWS
    assert portfolio["portfolio"]["metrics"]["sharpe"]["reason"] == "insufficient_equity_rows"


def test_portfolio_of_no_books(store):
    portfolio = build_paper_portfolio(store.path, books=[])
    assert portfolio["books"] == []
    assert portfolio["portfolio"]["metrics"]["total_return"]["reason"] == "no_books"


# ── 7. allocation copy: read from the store, or omitted ──────────────────────


def test_allocation_block_omitted_when_the_store_has_no_policy(store, tmp_path):
    _flat_books(store)
    portfolio = build_paper_portfolio(store.path)
    assert "allocation" not in portfolio
    assert any("allocation copy omitted" in w for w in portfolio["warnings"])
    digests = emit_paper_tearsheets(store.path, tmp_path / "out")
    text = "".join((tmp_path / "out" / name).read_text() for name in digests)
    for forbidden in ("Omega", "omega", "equal-weight", "equal weight", "Management", "cash ≥ 10%"):
        assert forbidden not in text


def test_allocation_echoes_the_stored_policy_verbatim(tmp_path):
    s = Store(
        tmp_path / "policy.sqlite",
        kv={"allocation_policy": {"policy": "omega-lookback-60d", "at_ms": 1794967200425}},
    )
    _flat_books(s)
    s.close()
    portfolio = build_paper_portfolio(tmp_path / "policy.sqlite")
    assert portfolio["allocation"]["policy"] == "omega-lookback-60d"
    assert portfolio["allocation"]["source_key"] == "allocation_policy"
    assert portfolio["allocation"]["record"]["at_ms"] == 1794967200425
    assert not any("allocation copy omitted" in w for w in portfolio["warnings"])


def test_a_plain_string_policy_is_accepted(tmp_path):
    s = Store(tmp_path / "policy2.sqlite", kv={"sizing_policy": "equal-weight-weekly"})
    _flat_books(s)
    s.close()
    portfolio = build_paper_portfolio(tmp_path / "policy2.sqlite")
    assert portfolio["allocation"]["policy"] == "equal-weight-weekly"
    assert portfolio["allocation"]["source_key"] == "sizing_policy"


# ── 8. read-only guarantee ───────────────────────────────────────────────────


def test_store_is_never_written(tmp_path, live_like):
    def snapshot() -> dict[str, tuple[int, int]]:
        return {
            p.name: (p.stat().st_mtime_ns, p.stat().st_size)
            for p in tmp_path.iterdir()
            if p.is_file()
        }

    before = snapshot()
    assert live_like.path.name in before
    emit_paper_tearsheets(live_like.path, tmp_path / "out")
    build_paper_portfolio(live_like.path)
    assert snapshot() == before
    assert not (tmp_path / "main.sqlite-wal").exists()
    assert not (tmp_path / "main.sqlite-shm").exists()


def _journal_mode_from_header(path: Path) -> int:
    """Byte 18 of the sqlite header: 1 = rollback journal, 2 = WAL."""
    return path.read_bytes()[18]


def _wal_snapshot(path: Path) -> None:
    """A WAL-mode store at rest: header says WAL, no -wal sibling left behind."""
    s = Store(path)
    _flat_books(s)
    s.fills("prof-adams-rsps", RSPS_FILLS)
    s.conn.execute("PRAGMA journal_mode = WAL")
    s.conn.commit()
    s.close()
    assert _journal_mode_from_header(path) == 2


def test_wal_snapshot_read_creates_no_sidecars_and_keeps_mtime(tmp_path):
    """The guarantee the review refused on: a WAL-mode store stays untouched.

    ``mode=ro`` alone makes SQLite create ``-wal``/``-shm`` on a WAL database.
    ``immutable=1`` skips locking and the WAL index, so the directory must be
    byte-identical after a full read.
    """
    path = tmp_path / "wal.sqlite"
    _wal_snapshot(path)

    def snapshot() -> dict[str, tuple[int, int]]:
        return {
            p.name: (p.stat().st_mtime_ns, p.stat().st_size)
            for p in tmp_path.iterdir()
            if p.is_file()
        }

    before = snapshot()
    emit_paper_tearsheets(path, tmp_path / "out")
    build_paper_portfolio(path)
    assert snapshot() == before
    assert not (tmp_path / "wal.sqlite-wal").exists()
    assert not (tmp_path / "wal.sqlite-shm").exists()


def test_wal_snapshot_with_uncheckpointed_frames_is_refused(tmp_path):
    """An immutable read cannot see WAL frames — fail loudly, never read stale."""
    path = tmp_path / "wal-live.sqlite"
    s = Store(path)
    _flat_books(s)
    s.conn.execute("PRAGMA journal_mode = WAL")
    s.conn.execute(
        "INSERT INTO paper_equity (strategy_id, day, mode, at_ms, equity_usd, net_flow_usd) "
        "VALUES ('prof-adams-rsps', '2026-11-23', 'paper', 1795010400425, 1.0, 0.0)"
    )
    s.conn.commit()
    try:
        wal = tmp_path / "wal-live.sqlite-wal"
        assert wal.is_file() and wal.stat().st_size > 0
        with pytest.raises(UncheckpointedWalError, match="uncheckpointed WAL"):
            from_paper_book(path, "prof-adams-rsps")
        res = _cli("--db", str(path), "--out", str(tmp_path / "out"))
        assert res.returncode == 2, res.stderr
        assert "uncheckpointed WAL" in res.stderr
    finally:
        s.close()


# ── 9. CLI ───────────────────────────────────────────────────────────────────


def _cli(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO / "digiquant" / "src")
    return subprocess.run(
        [sys.executable, "-m", "digiquant.tearsheet_paper", *args],
        capture_output=True,
        text=True,
        cwd=str(cwd or REPO),
        env=env,
        check=False,
    )


def test_cli_writes_deterministic_json(tmp_path, live_like):
    first, second = tmp_path / "a", tmp_path / "b"
    res = _cli("--db", str(live_like.path), "--out", str(first))
    assert res.returncode == 0, res.stderr
    assert _cli("--db", str(live_like.path), "--out", str(second)).returncode == 0

    for name in ("portfolio.json", *[f"books/{b}.json" for b in PAPER_BOOKS]):
        one = (first / name).read_bytes()
        assert one == (second / name).read_bytes(), name
        assert json.loads(one) is not None
    portfolio_text = (first / "portfolio.json").read_text()
    assert portfolio_text.startswith('{\n  "artifact"')  # sorted keys
    assert portfolio_text.endswith("\n")
    # the CLI prints the sha256 of each file it wrote
    lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
    assert len(lines) == len(PAPER_BOOKS) + 1
    assert all(len(ln.split()[0]) == 64 for ln in lines)


def test_cli_refuses_a_missing_store(tmp_path):
    res = _cli("--db", str(tmp_path / "nope.sqlite"), "--out", str(tmp_path / "out"))
    assert res.returncode == 2
    assert "paper store not found" in res.stderr
    assert not (tmp_path / "out").exists()


def test_cli_book_selection(tmp_path, live_like):
    res = _cli(
        "--db",
        str(live_like.path),
        "--out",
        str(tmp_path / "out"),
        "--book",
        "prof-adams-rsps",
        "--book",
        "btc-long-short",
    )
    assert res.returncode == 0, res.stderr
    assert (tmp_path / "out" / "books" / "prof-adams-rsps.json").exists()
    assert not (tmp_path / "out" / "books" / "eth-long-short.json").exists()
    portfolio = json.loads((tmp_path / "out" / "portfolio.json").read_text())
    assert [b["strategy"] for b in portfolio["books"]] == [
        "prof-adams-rsps",
        "btc-long-short",
    ]


def test_from_paper_book_accepts_a_string_path(live_like):
    sheet = from_paper_book(str(live_like.path), "btc-long-short")
    assert sheet.strategy == "btc-long-short"
    with pytest.raises(FileNotFoundError):
        from_paper_book(str(live_like.path) + ".missing", "btc-long-short")
