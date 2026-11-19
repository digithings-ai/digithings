"""Ledger: append-only, same id + same hash is a no-op, different hash is refused."""

import json

import pytest
from digiquant.trading.contracts import SetupCandidate
from digiquant.trading.ledger import JsonFileLedger, Ledger, LedgerConflict

pytestmark = pytest.mark.unit


def _candidate(rsi: int = 14) -> SetupCandidate:
    return SetupCandidate(
        candidate_id="BTC-USD:a:1",
        instrument="BTC-USD",
        family="a",
        direction="long",
        params={"rsi_length": rsi},
    )


def test_first_write_then_the_same_payload_is_a_noop() -> None:
    ledger = Ledger()
    assert ledger.record(_candidate()) == "written"
    assert ledger.record(_candidate()) == "noop"
    assert len(ledger.entries("candidate")) == 1


def test_a_changed_payload_under_the_same_id_is_refused() -> None:
    ledger = Ledger()
    ledger.record(_candidate(14))
    with pytest.raises(LedgerConflict):
        ledger.record(_candidate(21))


def test_the_file_backend_survives_a_restart(tmp_path) -> None:
    path = tmp_path / "ledger.jsonl"
    first = Ledger(JsonFileLedger(path))
    first.record(_candidate())

    second = Ledger(JsonFileLedger(path))
    assert second.record(_candidate()) == "noop"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    assert len(lines) == 1


def test_the_ledger_exposes_no_update_or_delete() -> None:
    ledger = Ledger()
    for name in ("update", "delete", "remove", "overwrite", "truncate"):
        assert not hasattr(ledger, name)


def test_entries_are_keyed_by_kind_so_ids_can_repeat_across_kinds() -> None:
    from digiquant.trading.contracts import ScoreTerms, TradeSuggestion

    ledger = Ledger()
    c = _candidate()
    s = TradeSuggestion(
        suggestion_id=c.candidate_id,
        instrument="BTC-USD",
        candidate_id=c.candidate_id,
        direction="long",
        entry=100.0,
        stop=95.0,
        targets=[110.0],
        terms=ScoreTerms.of(0.5, 0.2, 0.3),
        reason="trend 0.50",
    )
    ledger.record(c)
    ledger.record(s)
    assert len(ledger.entries("candidate")) == 1
    assert len(ledger.entries("suggestion")) == 1
