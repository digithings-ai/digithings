"""Local batch bootstrap for trace export (digithings#40).

A span batch is exported **once**, and the execution record that describes it
lives in a local append-only file whether or not the export succeeded. That is
the whole point of the bootstrap: a trace outage must not decide whether the
work is recorded, and a retry must not send a batch twice.

Three properties, in the order they matter:

1. **Durable first, exported second.** ``flush_batch`` writes the record with
   state ``pending`` before it calls the exporter, then marks it ``exported`` or
   ``unavailable``. A failed export leaves a readable record and an error type,
   never a hole.
2. **Idempotent by execution id.** A record already marked ``exported`` is
   returned as-is and the exporter is not called again, so a re-flush cannot
   duplicate that batch's span ids.
3. **Attributes are ids, hashes and counts.** Every span's attributes pass
   through :func:`digitrace.trace.apply_span_allowlist` at construction, so a
   prompt, a document body or an API key cannot reach an exporter even if a
   caller passes one.

Deliberately stdlib-only: the fixture exporter is local, and nothing here
imports the OTel SDK. The real OTLP leg, the R2 archive object and the
``tenant=<slug>/date=<YYYY-MM-DD>/<source>/<uuid>.ndjson`` key are the hosting
pipeline described in ``digitrace/ARCHITECTURE.md``; this module is the local
bootstrap those pieces plug into, not a replacement for them.

Two honest limits, neither of them the ticket's sequential case:

- **Sequential only.** Two concurrent ``flush_batch`` calls for one execution id
  can both read ``pending`` and both export. A lock belongs here before this is
  used across processes.
- **A store failure raises; an export failure does not.** Recording the batch is
  the point of the bootstrap, so a store that cannot write (ENOSPC, a read-only
  mount) is a real error the caller must see. An export failure is the case the
  record exists to absorb.

Nothing activates this implicitly: callers construct a :class:`LocalExecutionStore`
with an explicit path. There is no env var and no default location.
"""

from __future__ import annotations

import json
import os
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Any, BinaryIO, Literal, Protocol

from digitrace.trace import apply_span_allowlist

__all__ = [
    "ExecutionRecord",
    "ExportState",
    "FixtureExporter",
    "LocalExecutionStore",
    "SpanBatch",
    "SpanBatcher",
    "SpanExporter",
    "SpanRecord",
    "flush_batch",
    "new_batch",
]

#: ``pending`` is written before the attempt; exactly one terminal-or-retryable
#: state follows it. ``unavailable`` is not failure — it is "retry when the
#: collector is back", and the record stays readable meanwhile.
ExportState = Literal["pending", "exported", "unavailable"]

_SPAN_STATUSES: frozenset[str] = frozenset({"UNSET", "OK", "ERROR"})


def _utc_now() -> str:
    """ISO-8601 UTC with millisecond precision and a ``Z`` suffix."""
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _new_execution_id() -> str:
    return uuid.uuid4().hex


@dataclass(frozen=True, slots=True)
class SpanRecord:
    """One span, as this bootstrap needs it: identity plus allowlisted attributes.

    ``attributes`` is normalised in ``__post_init__`` — there is no code path
    that puts a non-allowlisted attribute on a record, which is why the exporter
    can trust what it receives.
    """

    span_id: str
    trace_id: str
    name: str
    started_ns: int
    ended_ns: int
    run_id: str | None = None
    attributes: Mapping[str, Any] = field(default_factory=dict)
    status: str = "UNSET"

    def __post_init__(self) -> None:
        if not self.span_id.strip():
            raise ValueError("span_id is required")
        if not self.trace_id.strip():
            raise ValueError("trace_id is required")
        if not self.name.strip():
            raise ValueError("name is required")
        if self.ended_ns < self.started_ns:
            raise ValueError("ended_ns must not precede started_ns")
        if self.status not in _SPAN_STATUSES:
            raise ValueError(f"status must be one of {sorted(_SPAN_STATUSES)}")
        object.__setattr__(
            self,
            "attributes",
            MappingProxyType(apply_span_allowlist(self.attributes)),
        )


def _required_str(raw: Mapping[str, Any], key: str) -> str:
    """A field the record cannot exist without. Absence is malformed, not ``KeyError``."""
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"malformed execution record: {key} is required")
    return value


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    """The durable local record of one batch's export attempt and outcome."""

    execution_id: str
    run_id: str | None
    span_ids: tuple[str, ...]
    export_state: ExportState
    created_at: str
    updated_at: str
    error_type: str | None = None

    def __post_init__(self) -> None:
        if not self.execution_id.strip():
            raise ValueError("execution_id is required")
        if not self.created_at or not self.updated_at:
            raise ValueError("created_at and updated_at are required")
        if not self.span_ids or any(not isinstance(s, str) or not s.strip() for s in self.span_ids):
            raise ValueError("span_ids must be a non-empty tuple of non-empty strings")
        if self.error_type is not None and not isinstance(self.error_type, str):
            raise ValueError("error_type must be a string when set")

    @classmethod
    def pending(
        cls,
        execution_id: str,
        *,
        run_id: str | None,
        span_ids: Sequence[str],
    ) -> ExecutionRecord:
        now = _utc_now()
        return cls(
            execution_id=execution_id,
            run_id=run_id,
            span_ids=tuple(span_ids),
            export_state="pending",
            created_at=now,
            updated_at=now,
        )

    def to_json(self) -> str:
        return json.dumps(
            {
                "execution_id": self.execution_id,
                "run_id": self.run_id,
                "span_ids": list(self.span_ids),
                "export_state": self.export_state,
                "created_at": self.created_at,
                "updated_at": self.updated_at,
                "error_type": self.error_type,
            },
            sort_keys=True,
            separators=(",", ":"),
        )

    @classmethod
    def from_json(cls, line: str) -> ExecutionRecord:
        try:
            raw = json.loads(line)
        except json.JSONDecodeError as exc:  # pragma: no cover - guarded by the store
            raise ValueError(f"malformed execution record: {exc}") from exc
        if not isinstance(raw, dict):
            raise ValueError("malformed execution record: not an object")
        state = raw.get("export_state")
        if state not in ("pending", "exported", "unavailable"):
            raise ValueError(f"malformed execution record: bad export_state {state!r}")
        span_ids = raw.get("span_ids")
        if not isinstance(span_ids, list) or not all(isinstance(s, str) for s in span_ids):
            raise ValueError("malformed execution record: span_ids must be a list of strings")
        return cls(
            execution_id=_required_str(raw, "execution_id"),
            run_id=raw.get("run_id"),
            span_ids=tuple(span_ids),
            export_state=state,
            created_at=_required_str(raw, "created_at"),
            updated_at=_required_str(raw, "updated_at"),
            error_type=raw.get("error_type"),
        )


class LocalExecutionStore:
    """Append-only NDJSON file of :class:`ExecutionRecord` versions.

    Every state change appends one line and fsyncs it, so the file survives a
    crash or a restart mid-batch. ``read_all`` folds the log by
    ``execution_id`` — the last line for an id wins — which keeps the history
    while giving callers a single current record per execution.

    A trailing line with no newline is ambiguous: either a write cut short by a
    crash (dropped) or a complete record whose final newline was lost (kept,
    because dropping an ``exported`` line would revert it to ``pending`` and
    re-export the batch). A malformed *complete* line is not dropped silently:
    it raises, so corruption is visible rather than quietly skipped.
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    @property
    def path(self) -> Path:
        return self._path

    def _repair_tail(self) -> None:
        """Make the file end on a record boundary before appending.

        The file can end without a newline in two ways, and they need opposite
        repairs. A *complete* record that lost its newline is kept and the
        newline is written back. A *truncated* record is a crash artifact: it is
        cut away, because leaving it in place followed by an append would turn a
        dropped tail into a mid-file malformed line, which ``read_all`` raises on.
        """
        if not self._path.exists() or self._path.stat().st_size == 0:
            return
        size = self._path.stat().st_size
        with self._path.open("rb") as handle:
            boundary = self._last_newline_offset(handle, size)
            if boundary == size:
                return
            handle.seek(boundary)
            tail = handle.read(size - boundary)
        try:
            ExecutionRecord.from_json(tail.decode("utf-8"))
        except ValueError:
            # Not a record: drop the partial write entirely.
            with self._path.open("r+b") as handle:
                handle.truncate(boundary)
                handle.flush()
                os.fsync(handle.fileno())
            return
        with self._path.open("a", encoding="utf-8") as repair:
            repair.write("\n")
            repair.flush()
            os.fsync(repair.fileno())

    @staticmethod
    def _last_newline_offset(handle: BinaryIO, size: int) -> int:
        """Offset just past the last newline, scanning backwards in chunks.

        Reading the whole log on every append would make appends quadratic in
        the number of records; only the tail after the last newline is needed.
        """
        chunk = 8192
        position = size
        while position > 0:
            start = max(0, position - chunk)
            handle.seek(start)
            found = handle.read(position - start).rfind(b"\n")
            if found != -1:
                return start + found + 1
            position = start
        return 0

    def append(self, record: ExecutionRecord) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._repair_tail()
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(record.to_json() + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def read_all(self) -> list[ExecutionRecord]:
        if not self._path.exists():
            return []
        text = self._path.read_text(encoding="utf-8")
        lines = text.splitlines()
        if text and not text.endswith("\n") and lines:
            # A complete record whose newline was lost to a crash is kept; only a
            # truncated one is dropped. Dropping a complete ``exported`` line
            # would revert the record to ``pending`` and re-export the batch.
            try:
                ExecutionRecord.from_json(lines[-1])
            except ValueError:
                lines = lines[:-1]
        folded: dict[str, ExecutionRecord] = {}
        for line in lines:
            if not line.strip():
                continue
            record = ExecutionRecord.from_json(line)
            folded[record.execution_id] = record
        return list(folded.values())

    def get(self, execution_id: str) -> ExecutionRecord | None:
        # read_all folds the log, so there is at most one current record per id.
        for record in self.read_all():
            if record.execution_id == execution_id:
                return record
        return None

    def set_state(
        self,
        execution_id: str,
        state: ExportState,
        *,
        error_type: str | None = None,
    ) -> ExecutionRecord:
        current = self.get(execution_id)
        if current is None:
            raise KeyError(f"no execution record {execution_id!r}")
        updated = ExecutionRecord(
            execution_id=current.execution_id,
            run_id=current.run_id,
            span_ids=current.span_ids,
            export_state=state,
            created_at=current.created_at,
            updated_at=_utc_now(),
            error_type=error_type,
        )
        self.append(updated)
        return updated


class SpanExporter(Protocol):
    """The one method the batcher needs. The fixture and an OTLP exporter both fit."""

    def export(self, spans: Sequence[SpanRecord]) -> None: ...


class FixtureExporter:
    """Local exporter for tests and fixtures: records batches, sends nothing.

    ``fail_next`` queues one failure so the ``unavailable`` path is exercised
    without a network and without a monkeypatched SDK.
    """

    def __init__(self) -> None:
        self.batches: list[tuple[str, ...]] = []
        self.spans: list[SpanRecord] = []
        self.attempts = 0
        self._failures: list[BaseException] = []

    def fail_next(self, exc: BaseException | None = None) -> None:
        self._failures.append(exc if exc is not None else RuntimeError("fixture export failure"))

    def export(self, spans: Sequence[SpanRecord]) -> None:
        self.attempts += 1
        if self._failures:
            raise self._failures.pop(0)
        self.batches.append(tuple(span.span_id for span in spans))
        self.spans.extend(spans)


@dataclass(frozen=True, slots=True)
class SpanBatch:
    """A fixed set of spans with the identity its execution record is keyed by."""

    execution_id: str
    run_id: str | None
    spans: tuple[SpanRecord, ...]

    @property
    def span_ids(self) -> tuple[str, ...]:
        return tuple(span.span_id for span in self.spans)


def new_batch(
    spans: Iterable[SpanRecord],
    *,
    run_id: str | None = None,
    execution_id: str | None = None,
) -> SpanBatch:
    """Build a batch, dropping repeated span ids (first occurrence wins)."""
    unique: dict[str, SpanRecord] = {}
    for span in spans:
        unique.setdefault(span.span_id, span)
    if not unique:
        raise ValueError("a batch needs at least one span")
    return SpanBatch(
        execution_id=execution_id or _new_execution_id(),
        run_id=run_id,
        spans=tuple(unique.values()),
    )


def flush_batch(
    batch: SpanBatch,
    *,
    exporter: SpanExporter,
    store: LocalExecutionStore,
) -> ExecutionRecord:
    """Write the record, export once, then mark the outcome.

    Already ``exported`` returns the stored record with no second export call.
    An ``unavailable`` batch is retried under the same ``execution_id``, so the
    retry cannot masquerade as a new execution.

    An export failure is recorded, not raised: tracing is not the work, and a
    collector outage must not break the caller.
    """
    existing = store.get(batch.execution_id)
    if existing is not None:
        if existing.span_ids != batch.span_ids:
            # Applies to ``unavailable`` too: retrying it with other spans would
            # export them while the durable record still listed the old ones.
            raise ValueError(
                f"execution {batch.execution_id!r} is already "
                f"{existing.export_state} with a different span set"
            )
        if existing.export_state == "exported":
            return existing
    if existing is None:
        existing = ExecutionRecord.pending(
            batch.execution_id,
            run_id=batch.run_id,
            span_ids=batch.span_ids,
        )
        store.append(existing)
    try:
        exporter.export(batch.spans)
    except Exception as exc:  # a trace outage must not reach the caller
        return store.set_state(
            batch.execution_id,
            "unavailable",
            error_type=type(exc).__name__,
        )
    return store.set_state(batch.execution_id, "exported")


class SpanBatcher:
    """Queue spans, flush them as one batch, and retry the *same* batch on failure.

    A successful flush starts a new batch id; a failed flush keeps the batch and
    its id, so ``flush()`` again is a retry rather than a second batch. The span
    set is fixed at that point: adding spans to a batch whose export is awaiting
    retry would make the durable record's ``span_ids`` disagree with what the
    exporter receives, so ``add`` refuses until the batch is resolved.
    """

    def __init__(
        self,
        *,
        exporter: SpanExporter,
        store: LocalExecutionStore,
        run_id: str | None = None,
        execution_id_factory: Callable[[], str] = _new_execution_id,
    ) -> None:
        self._exporter = exporter
        self._store = store
        self._run_id = run_id
        self._execution_id_factory = execution_id_factory
        self._execution_id: str = execution_id_factory()
        self._pending: list[SpanRecord] = []
        self._batch: SpanBatch | None = None

    @property
    def pending_count(self) -> int:
        return len(self._pending)

    @property
    def execution_id(self) -> str:
        return self._execution_id

    def add(self, span: SpanRecord) -> None:
        if self._batch is not None:
            raise RuntimeError("a batch is awaiting retry; flush it before adding more spans")
        self._pending.append(span)

    def flush(self) -> ExecutionRecord | None:
        if self._batch is None:
            if not self._pending:
                return None
            self._batch = new_batch(
                self._pending,
                run_id=self._run_id,
                execution_id=self._execution_id,
            )
        record = flush_batch(self._batch, exporter=self._exporter, store=self._store)
        if record.export_state == "exported":
            self._batch = None
            self._pending.clear()
            self._execution_id = self._execution_id_factory()
        return record
