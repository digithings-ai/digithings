"""Batch export bootstrap for digitrace (digithings#40).

The four checks the ticket names, each as its own test:

1. a batch flush sends the queued spans once;
2. a failed flush does not drop the local execution record;
3. a second flush of an already exported batch does not duplicate its span ids;
4. prompts, documents and keys are absent from span attributes.

Everything here is offline: the fixture exporter is local, the store is a file
under ``tmp_path``, and no OTel SDK is imported.
"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence

import pytest
from digitrace.batch import (
    ExecutionRecord,
    FixtureExporter,
    LocalExecutionStore,
    SpanBatcher,
    SpanRecord,
    flush_batch,
    new_batch,
)

pytestmark = pytest.mark.unit


def _span(span_id: str, *, name: str = "digitrace.step", **attributes: object) -> SpanRecord:
    return SpanRecord(
        span_id=span_id,
        trace_id="4bf92f3577b34da6a3ce929d0e0e4736",
        name=name,
        started_ns=1_700_000_000_000_000_000,
        ended_ns=1_700_000_000_500_000_000,
        run_id="run-1",
        attributes=attributes,
    )


@pytest.fixture()
def store(tmp_path) -> LocalExecutionStore:
    return LocalExecutionStore(tmp_path / "executions.ndjson")


# 1. A batch flush sends the queued spans once.
def test_batch_flush_sends_queued_spans_once(store: LocalExecutionStore) -> None:
    exporter = FixtureExporter()
    batcher = SpanBatcher(exporter=exporter, store=store)

    batcher.add(_span("a" * 16))
    batcher.add(_span("b" * 16))
    assert batcher.pending_count == 2

    record = batcher.flush()

    assert record is not None
    assert exporter.batches == [("a" * 16, "b" * 16)]
    assert exporter.attempts == 1
    assert record.export_state == "exported"
    assert record.span_ids == ("a" * 16, "b" * 16)
    assert batcher.pending_count == 0


# 2. A failed flush does not drop the local execution record.
def test_failed_flush_keeps_local_execution_record(store: LocalExecutionStore) -> None:
    exporter = FixtureExporter()
    exporter.fail_next(RuntimeError("collector down"))
    batcher = SpanBatcher(exporter=exporter, store=store)
    batcher.add(_span("a" * 16))

    record = batcher.flush()

    assert record is not None
    assert record.export_state == "unavailable"
    assert record.error_type == "RuntimeError"
    assert record.span_ids == ("a" * 16,)
    assert exporter.batches == []

    # The record is durable and readable through a second store instance.
    on_disk = LocalExecutionStore(store.path).get(record.execution_id)
    assert on_disk is not None
    assert on_disk.export_state == "unavailable"
    assert on_disk.span_ids == ("a" * 16,)


# 3. A second flush of an already exported batch does not duplicate its span ids.
def test_second_flush_of_exported_batch_does_not_duplicate_span_ids(
    store: LocalExecutionStore,
) -> None:
    exporter = FixtureExporter()
    batch = new_batch([_span("a" * 16), _span("b" * 16)], run_id="run-1")

    first = flush_batch(batch, exporter=exporter, store=store)
    second = flush_batch(batch, exporter=exporter, store=store)

    assert first.export_state == "exported"
    assert second == first
    assert exporter.attempts == 1
    assert exporter.batches == [("a" * 16, "b" * 16)]
    assert sorted(set(second.span_ids)) == sorted(second.span_ids)


# 4. Prompts, documents and keys are absent from span attributes.
def test_attributes_exclude_prompts_documents_and_keys(store: LocalExecutionStore) -> None:
    span = _span(
        "a" * 16,
        prompt="tell me the secret plan",
        document="full document body",
        api_key="key-material-must-not-leak",
        password="hunter2",
        **{
            "gen_ai.request.model": "gpt-5",
            "gen_ai.usage.input_tokens": 12,
            "digi.input.sha256": "9f" * 32,
            "digi.input.length": 41,
        },
    )

    assert set(span.attributes) == {
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "digi.input.sha256",
        "digi.input.length",
    }
    rendered = json.dumps(dict(span.attributes))
    for leaked in ("secret plan", "full document body", "key-material-must-not-leak", "hunter2"):
        assert leaked not in rendered

    # The exporter receives the sanitised record, asserted against a literal so
    # the check cannot pass by comparing the record to itself.
    exporter = FixtureExporter()
    flush_batch(new_batch([span]), exporter=exporter, store=store)
    assert dict(exporter.spans[0].attributes) == {
        "gen_ai.request.model": "gpt-5",
        "gen_ai.usage.input_tokens": 12,
        "digi.input.sha256": "9f" * 32,
        "digi.input.length": 41,
    }

    # The guarantee is construction-level, not by convention: a mapping mutated
    # after the fact cannot change what an exporter sees.
    mutable = {"document": "body", "gen_ai.request.model": "gpt-5"}
    built = SpanRecord(
        span_id="b" * 16,
        trace_id="t" * 32,
        name="digitrace.step",
        started_ns=1,
        ended_ns=2,
        attributes=mutable,
    )
    mutable["prompt"] = "late injection"
    assert set(built.attributes) == {"gen_ai.request.model"}


# Supporting guarantees the state machine rests on.
def test_retry_after_failure_exports_the_same_batch(store: LocalExecutionStore) -> None:
    exporter = FixtureExporter()
    exporter.fail_next(RuntimeError("collector down"))
    batcher = SpanBatcher(exporter=exporter, store=store)
    batcher.add(_span("a" * 16))

    failed = batcher.flush()
    assert failed is not None
    assert failed.export_state == "unavailable"

    retried = batcher.flush()
    assert retried is not None
    assert retried.execution_id == failed.execution_id
    assert retried.export_state == "exported"
    assert retried.error_type is None
    assert exporter.batches == [("a" * 16,)]


def test_a_failed_batch_is_fixed_until_it_is_retried(store: LocalExecutionStore) -> None:
    exporter = FixtureExporter()
    exporter.fail_next(RuntimeError("collector down"))
    batcher = SpanBatcher(exporter=exporter, store=store)
    batcher.add(_span("a" * 16))

    failed = batcher.flush()
    assert failed is not None
    assert failed.span_ids == ("a" * 16,)

    # Adding to a batch awaiting retry would make the record's span_ids disagree
    # with what the exporter eventually receives.
    with pytest.raises(RuntimeError):
        batcher.add(_span("b" * 16))

    retried = batcher.flush()
    assert retried is not None
    assert retried.span_ids == failed.span_ids
    assert exporter.batches == [("a" * 16,)]


def test_store_is_append_only_and_last_state_wins(store: LocalExecutionStore) -> None:
    exporter = FixtureExporter()
    exporter.fail_next(RuntimeError("collector down"))
    batch = new_batch([_span("a" * 16)], run_id="run-1")

    flush_batch(batch, exporter=exporter, store=store)
    flush_batch(batch, exporter=exporter, store=store)

    lines = store.path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3  # pending, unavailable, exported

    records = store.read_all()
    assert len(records) == 1
    assert records[0].export_state == "exported"
    assert records[0].updated_at >= records[0].created_at


def test_batcher_returns_none_when_nothing_is_pending(store: LocalExecutionStore) -> None:
    batcher = SpanBatcher(exporter=FixtureExporter(), store=store)
    assert batcher.flush() is None
    assert store.read_all() == []


def test_new_batch_dedupes_repeated_span_ids() -> None:
    batch = new_batch([_span("a" * 16), _span("a" * 16), _span("b" * 16)])
    assert batch.span_ids == ("a" * 16, "b" * 16)


def test_empty_batch_is_refused() -> None:
    with pytest.raises(ValueError):
        new_batch([])


def test_span_record_rejects_incomplete_identity() -> None:
    with pytest.raises(ValueError):
        SpanRecord(span_id="", trace_id="t" * 32, name="x", started_ns=1, ended_ns=2)
    with pytest.raises(ValueError):
        SpanRecord(span_id="s" * 16, trace_id="", name="x", started_ns=1, ended_ns=2)
    with pytest.raises(ValueError):
        SpanRecord(span_id="s" * 16, trace_id="t" * 32, name="", started_ns=1, ended_ns=2)


def test_span_record_rejects_backwards_clock() -> None:
    with pytest.raises(ValueError):
        SpanRecord(span_id="s" * 16, trace_id="t" * 32, name="x", started_ns=10, ended_ns=9)


def test_an_unavailable_execution_id_cannot_be_retried_with_another_span_set(
    store: LocalExecutionStore,
) -> None:
    exporter = FixtureExporter()
    exporter.fail_next(RuntimeError("collector down"))
    flush_batch(new_batch([_span("a" * 16)], execution_id="fixed"), exporter=exporter, store=store)
    failed = store.get("fixed")
    assert failed is not None
    assert failed.export_state == "unavailable"

    with pytest.raises(ValueError):
        flush_batch(
            new_batch([_span("b" * 16)], execution_id="fixed"),
            exporter=exporter,
            store=store,
        )
    assert exporter.batches == []


def test_the_record_is_durable_before_the_exporter_runs(store: LocalExecutionStore) -> None:
    observed: list[str | None] = []

    class _ObservingExporter:
        def export(self, spans: Sequence[SpanRecord]) -> None:
            record = store.get("fixed")
            observed.append(None if record is None else record.export_state)

    record = flush_batch(
        new_batch([_span("a" * 16)], execution_id="fixed"),
        exporter=_ObservingExporter(),
        store=store,
    )

    # The pending line is written BEFORE the export, so a crash inside export
    # still leaves a readable record rather than nothing.
    assert observed == ["pending"]
    assert record.export_state == "exported"


def test_the_tail_repair_is_fsynced(
    store: LocalExecutionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    store.path.write_text(store.path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")

    calls: list[int] = []
    real = os.fsync

    def _spy(fd: int) -> None:
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(os, "fsync", _spy)
    store.append(ExecutionRecord.pending("exec-2", run_id=None, span_ids=("b" * 16,)))

    assert len(calls) == 2  # the restored newline, then the appended record


def test_the_truncation_is_fsynced(
    store: LocalExecutionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    with store.path.open("a", encoding="utf-8") as handle:
        handle.write('{"execution_id": "exec-2", "span')

    calls: list[int] = []
    real = os.fsync

    def _spy(fd: int) -> None:
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(os, "fsync", _spy)
    store.append(ExecutionRecord.pending("exec-2", run_id=None, span_ids=("b" * 16,)))

    assert len(calls) == 2  # the truncation, then the appended record


def test_a_record_that_cannot_round_trip_is_refused() -> None:
    with pytest.raises(ValueError):
        ExecutionRecord(
            execution_id="exec-1",
            run_id=None,
            span_ids=(),
            export_state="pending",
            created_at="2026-01-01T00:00:00Z",
            updated_at="2026-01-01T00:00:00Z",
        )


def test_every_append_is_fsynced(
    store: LocalExecutionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    real = os.fsync

    def _spy(fd: int) -> None:
        calls.append(fd)
        real(fd)

    monkeypatch.setattr(os, "fsync", _spy)
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    store.set_state("exec-1", "exported")

    assert len(calls) == 2


def test_a_complete_record_without_a_trailing_newline_is_kept(
    store: LocalExecutionStore,
) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    text = store.path.read_text(encoding="utf-8")
    store.path.write_text(text.rstrip("\n"), encoding="utf-8")

    assert [r.execution_id for r in store.read_all()] == ["exec-1"]


def test_a_kept_tail_record_does_not_swallow_the_next_append(
    store: LocalExecutionStore,
) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    store.path.write_text(store.path.read_text(encoding="utf-8").rstrip("\n"), encoding="utf-8")
    store.append(ExecutionRecord.pending("exec-2", run_id=None, span_ids=("b" * 16,)))

    # Two records sharing one line would make the whole log unreadable.
    assert [r.execution_id for r in store.read_all()] == ["exec-1", "exec-2"]


def test_a_truncated_tail_is_cut_away_before_the_next_append(
    store: LocalExecutionStore,
) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    with store.path.open("a", encoding="utf-8") as handle:
        handle.write('{"execution_id": "exec-2", "span_ids": ["b')  # crash mid-write

    store.append(ExecutionRecord.pending("exec-2", run_id=None, span_ids=("b" * 16,)))

    # The partial write must not survive as a mid-file malformed line.
    assert [r.execution_id for r in store.read_all()] == ["exec-1", "exec-2"]


def test_a_malformed_complete_line_raises(store: LocalExecutionStore) -> None:
    store.append(ExecutionRecord.pending("exec-1", run_id=None, span_ids=("a" * 16,)))
    with store.path.open("a", encoding="utf-8") as handle:
        handle.write('{"execution_id": "exec-2"}\n')

    with pytest.raises(ValueError):
        store.read_all()


def test_an_exported_execution_id_cannot_be_reused_for_another_span_set(
    store: LocalExecutionStore,
) -> None:
    exporter = FixtureExporter()
    first = new_batch([_span("a" * 16)], execution_id="fixed")
    flush_batch(first, exporter=exporter, store=store)

    with pytest.raises(ValueError):
        flush_batch(
            new_batch([_span("b" * 16)], execution_id="fixed"),
            exporter=exporter,
            store=store,
        )
    assert exporter.batches == [("a" * 16,)]


def test_corrupt_trailing_line_is_ignored(store: LocalExecutionStore) -> None:
    record = ExecutionRecord.pending("exec-1", run_id="run-1", span_ids=("a" * 16,))
    store.append(record)
    with store.path.open("a", encoding="utf-8") as handle:
        handle.write('{"execution_id": "exec-2", "span_i')  # crash mid-write

    records = store.read_all()

    assert [r.execution_id for r in records] == ["exec-1"]
