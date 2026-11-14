"""Bounded, synchronous atomic SQL ports with caller-owned resources.

D1's injected post accepts a JSON-compatible payload and returns an object with
``status_code: int`` and bounded ``content: bytes`` (e.g. httpx.Response). The
caller must enforce streaming/download limits too: this boundary cannot undo a
transport that has already buffered an unbounded response. No address, auth,
environment configuration, resource lifecycle or write retries belong here.

Project BLOBs as ``CASE WHEN blob IS NULL THEN NULL ELSE hex(blob) END AS
"__dq_blob_hex__blob"``. Both backends decode that reserved alias into ``blob``
bytes, preserving NULL and empty bytes. Raw D1 array results are ambiguous and
rejected.

Project every REAL expression with ``project_real(expression, column)``. The
fragment is trusted package SQL: it evaluates ``expression`` once and aliases
the result as ``__dq_real_text__<column>``. Callers use that one helper for
both backends. SQL NULL stays None. A finite REAL is returned as the value
itself, not as ``printf`` text: SQLite's ``printf`` decimal is not a lossless
encoding of every stored double, while SQLite already gave Python the original
float. D1 JSON may encode an integral REAL as an integer token. Text is accepted
only when the decimal is strictly closer to its parsed float than to either
neighbor. An integer token may also be a round-half-even tie when that token
is the ECMA-262 integer spelling of the parsed float. A crafted midpoint such
as ``2**53+1`` stays rejected. The result is ``float``. ``Inf`` / ``-Inf``, NaN, and non-real
storage produce the invalid marker and fail closed. After D1 has dispatched,
that failure is ``CommitOutcomeUnknown``; SQLite checks the value before
commit and rolls back. Naked D1 JSON is not a REAL channel. It turns
non-finite REAL into null and can turn an integral REAL into an integer token,
including values Python then rejects or silently reads as ``int``. Do not
select a REAL without the projection. A later metadata client builds
``project_real(expr, name)`` for every REAL select/returning expression and
writes ``CAST(? AS REAL)`` for a float parameter. ``expr`` and ``name`` are
package SQL, not user text.

Float parameters are JSON numbers whose token contains ``.`` or an exponent.
Integer tokens are only the safe range ``±(2**53-1)``. The transport must
reject every other integer token before ``prepare.bind`` and bind each finite
real-form token as a JavaScript number; that is what local D1 stores as REAL.
SQLite receives the original Python ``float``. Unsafe Python ``int`` values
still fail preflight and make no request. Signed zero is outside this
contract: SQLite REAL affinity stores ``-0`` as ``+0``, and a JSON number has
no signed zero. Nothing here is evidence about cloud D1.

SQL must be trusted package SQL, with transaction control left to the executor.
Schema-aware inline/object limits belong to the mutation owner; this port
bounds the complete encoded request and aggregate response to 1 MiB.
"""

from __future__ import annotations

import json
import math
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

from .d1_codecs import Row, SQLValue

_MAX_BYTES = 1024 * 1024
_SAFE_INT = 2**53 - 1
_BLOB_PREFIX = "__dq_blob_hex__"
_REAL_PREFIX = "__dq_real_text__"
_HEX = re.compile(r"(?:[0-9a-fA-F]{2})*")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class BoundStatement:
    sql: str
    params: tuple[SQLValue, ...]


class SQLExecutor(Protocol):
    def execute(self, sql: str, params: Sequence[SQLValue]) -> list[Row]: ...

    def batch(self, statements: Sequence[BoundStatement]) -> list[list[Row]]: ...


class ExecutorError(RuntimeError):
    """Sanitized failure. No SQL, values, response body or original exception."""

    def __init__(self, operation: str, category: str, status: int | None = None):
        self.operation = operation
        self.category = category
        self.status = status
        super().__init__(f"SQL {operation}: {category}" + (f" (status {status})" if status else ""))


class CommitOutcomeUnknown(ExecutorError):
    """Caller must reconcile exact intended identities before replaying a write."""


def project_real(expression: str, column: str) -> str:
    """Trusted REAL projection. ``expression`` is package SQL, not user text.

    A later bounded client wraps every REAL select or RETURNING expression with
    this helper and writes float parameters as ``CAST(? AS REAL)``. Finite
    REALs are selected as the value itself so neither backend decimal-formats
    them through ``printf``. The local D1 transport binds a finite JSON number;
    it does not accept a typed object.
    """
    if (
        type(expression) is not str
        or not expression
        or type(column) is not str
        or _IDENT.fullmatch(column) is None
    ):
        raise ValueError("invalid real projection")
    # One subquery evaluates expression once. Finite REAL stays REAL. Non-real
    # storage and nonfinite values stay a marker so SQL itself still succeeds:
    # SQLite then rolls back, and a dispatched D1 call stays CommitOutcomeUnknown.
    return (
        "(SELECT CASE WHEN typeof(v) = 'null' THEN NULL "
        "WHEN typeof(v) = 'real' AND v <= 1.7976931348623157e308 "
        "AND v >= -1.7976931348623157e308 AND v = v THEN v "
        "ELSE '__dq_real_invalid__' END FROM (SELECT "
        + expression
        + ' AS v)) AS "__dq_real_text__'
        + column
        + '"'
    )


def _ecma_integer_token(parsed: float) -> str | None:
    """ECMA-262 ToString when it is a plain integer token, else None.

    Workerd's JSON.stringify uses that form for integral numbers below 1e21.
    Python's shortest ``repr`` supplies the same digits; this only decides
    whether those digits are written as an integer.
    """
    if not math.isfinite(parsed):
        return None
    negative = math.copysign(1.0, parsed) < 0.0 and parsed != 0.0
    raw = repr(abs(parsed))
    match = re.fullmatch(r"(\d+)(?:\.(\d+))?(?:e([+-]\d+))?", raw)
    if match is None:
        return None
    intpart, frac, exp = match.group(1), match.group(2) or "", match.group(3)
    exponent = len(intpart) if exp is None else int(exp) + len(intpart)
    digits = (intpart + frac).rstrip("0") or "0"
    width = 1 if digits == "0" else len(digits)
    if not width <= exponent <= 21:
        return None
    token = "0" if digits == "0" else digits + ("0" * (exponent - width))
    return ("-" if negative else "") + token


def _decode_real(value: object) -> float | None:
    if value is None:
        return None
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("invalid real projection")
        return value
    integer_token = type(value) is int
    if integer_token:
        # D1 JSON.stringify can emit an integral REAL as a decimal integer.
        # That spelling is not always the exact integer of the double.
        value = str(value)
    if type(value) is not str:
        raise ValueError("invalid real projection")
    try:
        parsed = float(value)
        decimal = Decimal(value)
    except (ValueError, InvalidOperation, OverflowError):
        raise ValueError("invalid real projection") from None
    if not math.isfinite(parsed):
        raise ValueError("invalid real projection")
    # Reject a spelling closer to another float. Text ties fail closed. An
    # integer-token tie is accepted only when it is the ECMA integer spelling
    # of the parsed float, which is the token workerd emits for that double.
    distance = abs(decimal - Decimal(parsed))
    for edge in (math.inf, -math.inf):
        neighbor = math.nextafter(parsed, edge)
        if neighbor == parsed or not math.isfinite(neighbor):
            continue
        neighbor_distance = abs(decimal - Decimal(neighbor))
        if neighbor_distance < distance or (
            neighbor_distance == distance
            and not (integer_token and _ecma_integer_token(parsed) == value)
        ):
            raise ValueError("invalid real projection")
    return parsed


def _value(value: object) -> SQLValue:
    if value is None or type(value) in (str, bytes):
        return value
    if type(value) is int and abs(value) <= _SAFE_INT:
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("invalid SQL value")


def _wire(value: SQLValue) -> object:
    return list(value) if isinstance(value, bytes) else value


def _encoded(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


# Only skip leading/trailing comments, never rewrite SQL literals or trigger bodies.
_SQL_PADDING = re.compile(r"(?:\s+|--[^\n]*(?:\n|$)|/\*.*?\*/)*", re.DOTALL)


def _one_statement(sql: str) -> None:
    start = _SQL_PADDING.match(sql).end()
    token = re.match(r"[A-Za-z]+", sql[start:])
    if token is None or token[0].upper() in {
        "BEGIN",
        "COMMIT",
        "END",
        "ROLLBACK",
        "SAVEPOINT",
        "RELEASE",
        "PRAGMA",
        "ATTACH",
        "DETACH",
        "VACUUM",
    }:
        raise ValueError("executor owns transaction/connection control")
    # complete_statement understands quoted semicolons and CREATE TRIGGER bodies.
    for match in re.finditer(";", sql):
        end = match.end()
        if sqlite3.complete_statement(sql[:end]):
            if _SQL_PADDING.fullmatch(sql[end:]) is None:
                raise ValueError("multiple statements")
            break


def _preflight(statements: Sequence[BoundStatement], *, single: bool, operation: str) -> object:
    try:
        if not 1 <= len(statements) <= 100:
            raise ValueError("statement limit")
        payload = []
        for statement in statements:
            if not isinstance(statement, BoundStatement):
                raise TypeError("statement type")
            if type(statement.sql) is not str or not statement.sql.strip():
                raise ValueError("empty SQL")
            _one_statement(statement.sql)
            if type(statement.params) is not tuple or len(statement.params) > 100:
                raise ValueError("parameter limit/type")
            payload.append(
                {"sql": statement.sql, "params": [_wire(_value(v)) for v in statement.params]}
            )
        result = payload[0] if single else payload
        if len(_encoded(result)) > _MAX_BYTES:
            raise ValueError("request limit")
        return result
    except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError):
        raise ExecutorError(operation, "preflight") from None


def _rows(rows: object) -> list[Row]:
    if type(rows) is not list:
        raise ValueError("rows type")
    decoded = []
    for row in rows:
        if type(row) is not dict:
            raise ValueError("row type")
        output: Row = {}
        for key, value in row.items():
            if type(key) is not str:
                raise ValueError("column type")
            if key.startswith(_BLOB_PREFIX):
                key = key[len(_BLOB_PREFIX) :]
                if not key or (
                    value is not None and (type(value) is not str or not _HEX.fullmatch(value))
                ):
                    raise ValueError("invalid blob projection")
                value = bytes.fromhex(value) if value is not None else None
            elif key.startswith(_REAL_PREFIX):
                key = key[len(_REAL_PREFIX) :]
                if not key:
                    raise ValueError("invalid real projection")
                value = _decode_real(value)
            if key in output:
                raise ValueError("duplicate column")
            output[key] = _value(value)
        decoded.append(output)
    return decoded


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class D1Executor:
    """Validate every application result; never blindly replay a dispatched call."""

    def __init__(self, post: Callable[[object], object]):
        self._post = post

    def execute(self, sql: str, params: Sequence[SQLValue]) -> list[Row]:
        return self._dispatch((BoundStatement(sql, tuple(params)),), single=True)[0]

    def batch(self, statements: Sequence[BoundStatement]) -> list[list[Row]]:
        return self._dispatch(statements, single=False)

    def _dispatch(self, statements: Sequence[BoundStatement], *, single: bool) -> list[list[Row]]:
        operation = "execute" if single else "batch"
        payload = _preflight(statements, single=single, operation=operation)
        try:
            response = self._post(payload)
        except Exception:
            raise CommitOutcomeUnknown(operation, "transport") from None
        status = None
        try:
            status = response.status_code
            if type(status) is not int or not 100 <= status <= 599:
                status = None
                raise ValueError("invalid status")
            if not 200 <= status < 300:
                raise ValueError("HTTP failure")
            body = response.content
            if type(body) is not bytes or len(body) > _MAX_BYTES:
                raise ValueError("response limit/type")
            envelope = json.loads(body, object_pairs_hook=_unique_object)
            if type(envelope) is not dict:
                raise ValueError("envelope type")
            if envelope.get("success") is False:
                raise ExecutorError(operation, "application", status) from None
            if envelope.get("success") is not True or envelope.get("errors"):
                raise ValueError("invalid success envelope")
            results = envelope.get("result")
            results = [results] if single and type(results) is dict else results
            if type(results) is not list or len(results) != len(statements):
                raise ValueError("result count")
            # Check every result before exposing any row. Failure of an atomic
            # binding.batch is definitive; missing/malformed acknowledgments aren't.
            for result in results:
                if type(result) is not dict:
                    raise ValueError("result type")
                if result.get("success") is False:
                    raise ExecutorError(operation, "application", status) from None
                if result.get("success") is not True or result.get("error") or result.get("errors"):
                    raise ValueError("invalid result")
            return [_rows(result.get("results")) for result in results]
        except ExecutorError:
            raise
        except Exception:
            raise CommitOutcomeUnknown(operation, "response", status) from None


class SQLiteExecutor:
    """Borrow an idle connection; never commit or roll back caller-owned work."""

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection
        self._idle("setup")
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            self._foreign_keys("setup")
        except sqlite3.Error:
            raise ExecutorError("setup", "connection") from None

    def _idle(self, operation: str) -> None:
        if self._connection.in_transaction:
            raise ExecutorError(operation, "caller-transaction") from None

    def _foreign_keys(self, operation: str) -> None:
        if self._connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
            raise ExecutorError(operation, "foreign-keys") from None

    def _finish(self, *, commit: bool) -> None:
        # autocommit=True makes Connection.commit()/rollback() no-ops, so an
        # explicit BEGIN would stay open and a failed statement would survive.
        if self._connection.autocommit is True:
            self._connection.execute("COMMIT" if commit else "ROLLBACK")
            return
        if commit:
            self._connection.commit()
            return
        self._connection.rollback()

    def execute(self, sql: str, params: Sequence[SQLValue]) -> list[Row]:
        return self.batch((BoundStatement(sql, tuple(params)),))[0]

    def batch(self, statements: Sequence[BoundStatement]) -> list[list[Row]]:
        _preflight(statements, single=False, operation="batch")
        self._idle("batch")
        begun = False
        committing = False
        try:
            self._foreign_keys("batch")
            self._connection.execute("BEGIN IMMEDIATE")
            begun = True
            results = []
            size = 2
            for statement in statements:
                cursor = self._connection.execute(statement.sql, statement.params)
                rows = []
                if cursor.description:
                    names = [column[0] for column in cursor.description]
                    if len(set(names)) != len(names):
                        raise ValueError("duplicate column")
                    for values in cursor:
                        row = dict(zip(names, values, strict=True))
                        size += len(_encoded({k: _wire(_value(v)) for k, v in row.items()})) + 1
                        if size > _MAX_BYTES:
                            raise ValueError("response limit")
                        rows.append(row)
                size += 3
                if size > _MAX_BYTES:
                    raise ValueError("response limit")
                results.append(_rows(rows))
            committing = True
            self._finish(commit=True)
            return results
        except Exception:
            if committing and not self._connection.in_transaction:
                raise CommitOutcomeUnknown("batch", "commit") from None
            if begun:
                try:
                    self._finish(commit=False)
                except sqlite3.Error:
                    raise CommitOutcomeUnknown("batch", "rollback") from None
            raise ExecutorError("batch", "statement-or-result") from None
