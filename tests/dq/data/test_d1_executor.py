"""Atomic SQL contract; local D1 is selected explicitly, never substituted/skipped."""

from __future__ import annotations

import importlib
import importlib.util
import math
import os
import random
import sqlite3
import struct
from dataclasses import FrozenInstanceError
from pathlib import Path

import httpx
import pytest

pytest_plugins = ["tests.dq.data.conftest_d1"]
pytestmark = pytest.mark.unit


@pytest.fixture
def api():
    name = "digiquant.data.store.d1_executor"
    assert importlib.util.find_spec(name) is not None, "atomic SQL executor is missing"
    module = importlib.import_module(name)
    assert Path(module.__file__).is_relative_to(Path(__file__).resolve().parents[3])
    return module


@pytest.fixture
def executor(api, sql_backend):
    return sql_backend(api)


def test_frozen_statement(api):
    statement = api.BoundStatement("SELECT ?", (1,))
    with pytest.raises(FrozenInstanceError):
        statement.sql = "changed"


def test_ordered_results_and_precise_bind_readback(api, executor):
    executor.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value BLOB, body TEXT)", ())
    results = executor.batch(
        [
            api.BoundStatement(
                "INSERT INTO sample VALUES (?,?,?) RETURNING id",
                (1, b"\x00\xff", '{"n":null,"v":"0.1000000000000000001"}'),
            ),
            api.BoundStatement("INSERT INTO sample VALUES (?,?,?) RETURNING id", (2, b"", "null")),
            api.BoundStatement("INSERT INTO sample VALUES (?,?,?) RETURNING id", (3, None, None)),
            api.BoundStatement(
                'SELECT id, CASE WHEN value IS NULL THEN NULL ELSE hex(value) END AS "__dq_blob_hex__value", body FROM sample ORDER BY id',
                (),
            ),
        ]
    )
    assert results[:3] == [[{"id": 1}], [{"id": 2}], [{"id": 3}]]
    assert results[3] == [
        {"id": 1, "value": b"\x00\xff", "body": '{"n":null,"v":"0.1000000000000000001"}'},
        {"id": 2, "value": b"", "body": "null"},
        {"id": 3, "value": None, "body": None},
    ]
    assert executor.execute(
        "SELECT ? AS maximum, ? AS minimum", (9007199254740991, -9007199254740991)
    ) == [{"maximum": 9007199254740991, "minimum": -9007199254740991}]


def test_middle_constraint_failure_rolls_back_every_statement(api, executor):
    executor.execute("CREATE TABLE rollback_probe (id INTEGER PRIMARY KEY)", ())
    with pytest.raises(api.ExecutorError) as caught:
        executor.batch(
            [
                api.BoundStatement("INSERT INTO rollback_probe VALUES (?)", (1,)),
                api.BoundStatement("INSERT INTO rollback_probe VALUES (?)", (1,)),
                api.BoundStatement("INSERT INTO rollback_probe VALUES (?)", (2,)),
            ]
        )
    assert not isinstance(caught.value, api.CommitOutcomeUnknown)
    assert executor.execute("SELECT * FROM rollback_probe", ()) == []


def test_schema_triggers_and_fk_survive_transport(api, executor):
    from digiquant.data.store.d1_schema import schema_sql

    from tests.dq.data.conftest_d1 import sql_statements

    executor.execute("CREATE TABLE workspaces (id TEXT PRIMARY KEY)", ())
    for statement in sql_statements(schema_sql()):
        executor.execute(statement, ())
    executor.execute("INSERT INTO workspaces VALUES (?)", ("synthetic",))
    executor.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("thread", "synthetic"))
    with pytest.raises(api.ExecutorError):
        executor.batch(
            [
                api.BoundStatement(
                    "INSERT INTO checkpoints(thread_id,checkpoint_id,checkpoint) VALUES (?,?,?)",
                    ("thread", "cp", "{}"),
                ),
                api.BoundStatement(
                    "UPDATE checkpoint_thread_owners SET workspace_id=?", ("foreign",)
                ),
            ]
        )
    assert executor.execute("SELECT * FROM checkpoints", ()) == []
    with pytest.raises(api.ExecutorError):
        executor.execute("INSERT INTO checkpoint_thread_owners VALUES (?,?)", ("foreign", "absent"))


@pytest.mark.parametrize(
    "value",
    [True, 9007199254740992, -9007199254740992, float("nan"), float("inf"), [], {}, object()],
)
def test_unsafe_input_rejected_before_transport(api, value):
    def forbidden(_):
        pytest.fail("preflight reached transport")

    with pytest.raises(api.ExecutorError):
        api.D1Executor(forbidden).execute("SELECT ?", (value,))


@pytest.mark.parametrize("kind", ["params", "statements", "payload", "late-invalid"])
def test_entire_batch_preflight_before_any_io(api, kind):
    def forbidden(_):
        pytest.fail("preflight reached transport")

    statements = [api.BoundStatement("SELECT 1", ())]
    if kind == "params":
        statements.append(api.BoundStatement("SELECT ?", (0,) * 101))
    elif kind == "statements":
        statements *= 101
    elif kind == "payload":
        statements.append(api.BoundStatement("SELECT ?", ("é" * (1024 * 1024),)))
    else:
        statements.append(api.BoundStatement("SELECT ?", (True,)))
    with pytest.raises(api.ExecutorError):
        api.D1Executor(forbidden).batch(statements)


def test_caps_accept_boundary_and_preserve_payload_shape(api):
    seen = []

    def post(payload):
        seen.append(payload)
        results = (
            [{"success": True, "results": [{"value": 1}]} for _ in payload]
            if isinstance(payload, list)
            else {"success": True, "results": [{"value": 1}]}
        )
        return httpx.Response(200, json={"success": True, "result": results})

    executor = api.D1Executor(post)
    assert executor.execute("SELECT ?", (b"\x00\xff",)) == [{"value": 1}]
    assert seen[0] == {"sql": "SELECT ?", "params": [[0, 255]]}
    assert len(executor.batch([api.BoundStatement("SELECT ?", (0,) * 100)] * 100)) == 100
    assert seen[1][0]["params"] == [0] * 100


@pytest.mark.parametrize(
    "body",
    [
        {"success": False, "errors": [{"message": "PRIVATE_SQL_STATE"}]},
        {
            "success": True,
            "result": [
                {"success": True, "results": []},
                {"success": False, "error": "PRIVATE_SQL_STATE"},
            ],
        },
    ],
)
def test_http_200_application_failure_is_definitive_and_sanitized(api, body):
    executor = api.D1Executor(lambda _: httpx.Response(200, json=body))
    with pytest.raises(api.ExecutorError) as caught:
        executor.batch([api.BoundStatement("PRIVATE_SQL_STATE", ("secret",))] * 2)
    assert not isinstance(caught.value, api.CommitOutcomeUnknown)
    assert "PRIVATE" not in str(caught.value)
    assert "secret" not in str(caught.value)
    assert caught.value.__cause__ is None
    assert caught.value.__suppress_context__


@pytest.mark.parametrize(
    "body",
    [
        {"success": True, "result": [{"success": True, "results": []}]},
        {"success": True, "result": [{"success": True, "results": []}, {"results": []}]},
        {
            "success": True,
            "result": [
                {"success": True, "results": []},
                {"success": True, "results": [{"v": 9007199254740992}]},
            ],
        },
        {
            "success": True,
            "result": [
                {"success": True, "results": []},
                {"success": True, "results": [{"v": [0, 255]}]},
            ],
        },
        {
            "success": True,
            "result": [
                {"success": True, "results": []},
                {"success": True, "results": [{"__dq_blob_hex__v": "GG"}]},
            ],
        },
    ],
)
def test_truncated_or_corrupt_result_is_unknown_never_partial_success(api, body):
    with pytest.raises(api.CommitOutcomeUnknown):
        api.D1Executor(lambda _: httpx.Response(200, json=body)).batch(
            [api.BoundStatement("SELECT 1", ())] * 2
        )


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(503, text="PRIVATE"),
        httpx.Response(200, content=b"x" * (1024 * 1024 + 1)),
        httpx.Response(200, content=b'{"success":true,"success":false}'),
        httpx.Response(200, content=b"not json"),
    ],
)
def test_status_invalid_json_and_response_bound_are_unknown(api, response):
    with pytest.raises(api.CommitOutcomeUnknown) as caught:
        api.D1Executor(lambda _: response).execute("PRIVATE", ())
    assert "PRIVATE" not in str(caught.value)


def test_lost_ack_has_no_blind_retry_and_identity_can_be_reconciled(api, executor):
    executor.execute("CREATE TABLE ack_probe (id TEXT PRIMARY KEY, value TEXT)", ())
    calls = []

    def commit_then_disconnect(payload):
        calls.append(payload)
        executor.execute(payload["sql"], tuple(payload["params"]))
        raise ConnectionError("PRIVATE state headers params")

    with pytest.raises(api.CommitOutcomeUnknown) as caught:
        api.D1Executor(commit_then_disconnect).execute(
            "INSERT INTO ack_probe VALUES (?,?)", ("stable-id", "same-value")
        )
    assert len(calls) == 1
    assert executor.execute("SELECT * FROM ack_probe WHERE id=?", ("stable-id",)) == [
        {"id": "stable-id", "value": "same-value"}
    ]
    assert "PRIVATE" not in str(caught.value)
    assert caught.value.__cause__ is None


def test_sqlite_refuses_caller_transaction_and_enforces_fk(api):
    connection = sqlite3.connect(":memory:")
    try:
        executor = api.SQLiteExecutor(connection)
        executor.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)", ())
        executor.execute("CREATE TABLE child (id INTEGER REFERENCES parent(id))", ())
        with pytest.raises(api.ExecutorError):
            executor.execute("INSERT INTO child VALUES (?)", (1,))
        connection.execute("INSERT INTO parent VALUES (7)")
        with pytest.raises(api.ExecutorError):
            api.SQLiteExecutor(connection)
        with pytest.raises(api.ExecutorError):
            executor.batch([api.BoundStatement("INSERT INTO parent VALUES (8)", ())])
        assert connection.in_transaction
        connection.rollback()
        assert executor.execute("SELECT * FROM parent", ()) == []
        connection.execute("PRAGMA foreign_keys=OFF")
        with pytest.raises(api.ExecutorError):
            executor.execute("INSERT INTO child VALUES (?)", (1,))
    finally:
        connection.close()


def test_sqlite_oversize_results_roll_back_mutation(api):
    connection = sqlite3.connect(":memory:")
    try:
        executor = api.SQLiteExecutor(connection)
        executor.execute("CREATE TABLE bounded (value TEXT)", ())
        with pytest.raises(api.ExecutorError):
            executor.batch(
                [
                    api.BoundStatement("INSERT INTO bounded VALUES (?)", ("x" * 600000,)),
                    api.BoundStatement(
                        "SELECT value FROM bounded UNION ALL SELECT value FROM bounded", ()
                    ),
                ]
            )
        assert executor.execute("SELECT * FROM bounded", ()) == []
    finally:
        connection.close()


def test_atomic_executor_module_available():
    assert importlib.util.find_spec("digiquant.data.store.d1_executor") is not None, (
        "atomic SQL executor is missing"
    )


@pytest.mark.parametrize(
    "sql",
    [
        "COMMIT",
        "-- comment\nEND",
        "/* comment */ ROLLBACK",
        "SAVEPOINT x",
        "RELEASE x",
        "BEGIN",
        "SELECT 1; INSERT INTO side_effect VALUES (1)",
    ],
)
def test_transaction_control_and_multiple_statements_rejected_before_io(api, sql):
    def forbidden(_):
        pytest.fail("unsafe transaction SQL reached transport")

    with pytest.raises(api.ExecutorError):
        api.D1Executor(forbidden).batch(
            [api.BoundStatement("SELECT 1", ()), api.BoundStatement(sql, ())]
        )


def test_truncated_ack_after_real_atomic_batch_requires_identity_reconciliation(api, executor):
    executor.execute("CREATE TABLE truncated_ack (id INTEGER PRIMARY KEY)", ())
    calls = []

    def truncate_ack(payload):
        calls.append(payload)
        results = executor.batch(
            [api.BoundStatement(item["sql"], tuple(item["params"])) for item in payload]
        )
        return httpx.Response(
            200, json={"success": True, "result": [{"success": True, "results": results[0]}]}
        )

    with pytest.raises(api.CommitOutcomeUnknown):
        api.D1Executor(truncate_ack).batch(
            [
                api.BoundStatement("INSERT INTO truncated_ack VALUES (?) RETURNING id", (1,)),
                api.BoundStatement("INSERT INTO truncated_ack VALUES (?) RETURNING id", (2,)),
            ]
        )
    assert len(calls) == 1
    assert executor.execute("SELECT id FROM truncated_ack ORDER BY id", ()) == [
        {"id": 1},
        {"id": 2},
    ]


def test_singleton_return_validation_rolls_back_sqlite_mutation(api):
    connection = sqlite3.connect(":memory:")
    try:
        executor = api.SQLiteExecutor(connection)
        executor.execute("CREATE TABLE singleton (id INTEGER)", ())
        with pytest.raises(api.ExecutorError):
            executor.execute(
                "INSERT INTO singleton VALUES (1) RETURNING 9007199254740992 AS unsafe", ()
            )
        assert executor.execute("SELECT * FROM singleton", ()) == []
    finally:
        connection.close()


def test_post_dispatch_malformed_blob_and_duplicate_alias_are_unknown(api):
    for row in [{"v": 1, "__dq_blob_hex__v": "00"}, {"__dq_blob_hex__v": "0"}, {"v": True}]:
        with pytest.raises(api.CommitOutcomeUnknown):
            api.D1Executor(
                lambda _: httpx.Response(
                    200, json={"success": True, "result": {"success": True, "results": [row]}}
                )
            ).execute("SELECT 1", ())


def test_sqlite_commit_error_after_commit_is_indeterminate(api):
    class LostCommit(sqlite3.Connection):
        lose_ack = False

        def commit(self):
            super().commit()
            if self.lose_ack:
                raise sqlite3.OperationalError("PRIVATE commit ack")

    connection = sqlite3.connect(":memory:", factory=LostCommit)
    try:
        executor = api.SQLiteExecutor(connection)
        executor.execute("CREATE TABLE commit_ack (id INTEGER PRIMARY KEY)", ())
        connection.lose_ack = True
        with pytest.raises(api.CommitOutcomeUnknown) as caught:
            executor.execute("INSERT INTO commit_ack VALUES (1)", ())
        assert "PRIVATE" not in str(caught.value)
        connection.lose_ack = False
        assert executor.execute("SELECT * FROM commit_ack", ()) == [{"id": 1}]
    finally:
        connection.close()


def test_backend_accepts_100_params_and_100_statements(api, executor):
    assert executor.execute("SELECT " + "+".join(["?"] * 100) + " AS total", (1,) * 100) == [
        {"total": 100}
    ]
    assert executor.batch([api.BoundStatement("SELECT ? AS value", (n,)) for n in range(100)]) == [
        [{"value": n}] for n in range(100)
    ]


if os.environ.get("D1_LOCAL_TEST") == "1":

    def test_real_worker_http_limits_and_application_failure(api, local_d1_client):
        assert local_d1_client.get("/").status_code == 405
        assert local_d1_client.post("/", content=b"x" * (1024 * 1024 + 1)).status_code == 413
        response = local_d1_client.post(
            "/", json={"sql": "SELECT * FROM missing_synthetic_table", "params": []}
        )
        assert response.status_code == 200
        assert response.json() == {"success": False}
        with pytest.raises(api.ExecutorError) as caught:
            api.D1Executor(lambda _: response).execute("SELECT 1", ())
        assert not isinstance(caught.value, api.CommitOutcomeUnknown)

    def test_worker_rejects_unsafe_integer_tokens_and_binds_real_tokens(local_d1_client):
        headers = {"content-type": "application/json"}
        unsafe = local_d1_client.post(
            "/",
            content=b'{"sql":"SELECT ? AS v","params":[9007199254740993]}',
            headers=headers,
        )
        assert unsafe.status_code == 200
        assert unsafe.json() == {"success": False}
        bound = local_d1_client.post(
            "/",
            content=(
                b'{"sql":"SELECT typeof(v) AS ty, printf(\'%!.17g\', v) AS t '
                b'FROM (SELECT ? AS v)","params":[1e+20]}'
            ),
            headers=headers,
        )
        assert bound.status_code == 200
        assert bound.json()["success"] is True
        assert bound.json()["result"]["results"] == [{"ty": "real", "t": "1.0e+20"}]


def _project_real(expression, column):
    """Trusted REAL projection the production helper has to emit unchanged."""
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


_FINITE_REALS = (
    1e20,
    -1e20,
    float(2**53),
    -float(2**53),
    math.nextafter(float(2**53), math.inf),
    math.nextafter(float(2**53), -math.inf),
    math.nextafter(-float(2**53), math.inf),
    math.nextafter(-float(2**53), -math.inf),
    1.5,
    -1.5,
    0.1,
    -0.1,
    1.0,
    -1.0,
    math.nextafter(1.0, 2.0),
    1.7976931348623157e308,
    -1.7976931348623157e308,
    5e-324,
    -5e-324,
    2.2250738585072014e-308,
)


def test_projected_real_text_decodes_and_lossy_text_is_unknown(api):
    def response(value):
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {"success": True, "results": [{"__dq_real_text__v": value}]},
            },
        )

    executor = api.D1Executor(lambda _: response("1.0e+20"))
    assert executor.execute("SELECT " + _project_real("CAST(? AS REAL)", "v"), (1e20,)) == [
        {"v": 1e20}
    ]
    assert type(executor.execute("SELECT 1", ())[0]["v"]) is float
    assert api.D1Executor(lambda _: response(None)).execute("SELECT 1", ()) == [{"v": None}]
    assert api.D1Executor(lambda _: response("0.1")).execute("SELECT 1", ()) == [{"v": 0.1}]
    assert api.D1Executor(lambda _: response("0.10000000000000001")).execute("SELECT 1", ()) == [
        {"v": 0.1}
    ]
    for value in ("Inf", "-Inf", "__dq_real_invalid__", "9007199254740993", "9007199254740993.0"):
        with pytest.raises(api.CommitOutcomeUnknown):
            api.D1Executor(lambda _, value=value: response(value)).execute("SELECT 1", ())
    naked = httpx.Response(
        200,
        json={"success": True, "result": {"success": True, "results": [{"v": 10**20}]}},
    )
    with pytest.raises(api.CommitOutcomeUnknown):
        api.D1Executor(lambda _: naked).execute("SELECT 1", ())


@pytest.mark.parametrize("value", [2**53, -(2**53), 2**53 + 1, -(2**53 + 1)])
def test_unsafe_integers_do_not_reach_transport(api, value):
    def forbidden(_payload):
        pytest.fail("unsafe integer reached transport")

    with pytest.raises(api.ExecutorError) as caught:
        api.D1Executor(forbidden).execute("SELECT ?", (value,))
    assert not isinstance(caught.value, api.CommitOutcomeUnknown)


def test_integer_and_real_results_keep_python_types(api, executor):
    row = executor.execute(
        "SELECT ? AS i, " + _project_real("CAST(? AS REAL)", "r"),
        (2**53 - 1, float(2**53)),
    )[0]
    assert type(row["i"]) is int and row["i"] == 2**53 - 1
    assert type(row["r"]) is float and row["r"] == float(2**53)
    one = executor.execute(
        "SELECT ? AS i, " + _project_real("CAST(? AS REAL)", "r"),
        (1, 1.0),
    )[0]
    assert type(one["i"]) is int and one["i"] == 1
    assert type(one["r"]) is float and one["r"] == 1.0


def test_finite_reals_bind_return_and_reread(api, executor):
    executor.execute("CREATE TABLE real_probe (id INTEGER PRIMARY KEY, v REAL)", ())
    insert = (
        "INSERT INTO real_probe (id, v) VALUES (?, CAST(? AS REAL)) RETURNING "
        + _project_real("v", "v")
    )
    read = "SELECT " + _project_real("v", "v") + " FROM real_probe WHERE id = ?"
    for index, value in enumerate(_FINITE_REALS, start=1):
        returned = executor.execute(insert, (index, value))
        assert returned == [{"v": value}]
        assert type(returned[0]["v"]) is float
        stored = executor.execute(read, (index,))
        assert stored == [{"v": value}]
        assert type(stored[0]["v"]) is float
    literal = executor.execute("SELECT " + _project_real("CAST(1e20 AS REAL)", "v"), ())
    assert literal == [{"v": 1e20}]
    assert type(literal[0]["v"]) is float
    assert api.project_real("CAST(? AS REAL)", "v") == _project_real("CAST(? AS REAL)", "v")
    assert api.project_real("v", "v") == _project_real("v", "v")
    assert api.project_real("CAST(1e20 AS REAL)", "v") == _project_real("CAST(1e20 AS REAL)", "v")


def test_projected_null_stays_none(api, executor):
    executor.execute("CREATE TABLE null_probe (id INTEGER PRIMARY KEY, v REAL)", ())
    insert = "INSERT INTO null_probe (id, v) VALUES (1, NULL) RETURNING " + _project_real("v", "v")
    assert executor.execute(insert, ()) == [{"v": None}]
    assert executor.execute("SELECT " + _project_real("v", "v") + " FROM null_probe", ()) == [
        {"v": None}
    ]
    bound = "INSERT INTO null_probe (id, v) VALUES (2, ?) RETURNING " + _project_real("v", "v")
    assert executor.execute(bound, (None,)) == [{"v": None}]


# These three are finite values whose SQLite printf('%!.17g') and '%!.26g'
# text round to a neighbor. The stored REAL matches the input.
_REAL_COUNTEREXAMPLES = (
    -9.097389682345519e286,
    1.0458220302921197e247,
    -5.705804795017551e-179,
)


def _exponent_span():
    """One finite nonzero double per frexp exponent from a fixed 20_000-pattern draw."""
    drawn = random.Random(58)
    chosen = {}
    for _ in range(20000):
        value = struct.unpack("<d", drawn.getrandbits(64).to_bytes(8, "little"))[0]
        if not math.isfinite(value) or value == 0.0:
            continue
        chosen.setdefault(math.frexp(value)[1], value)
    return tuple(chosen[exponent] for exponent in sorted(chosen))


def _assert_projected_bits(actual, expected):
    assert type(actual) is float, (expected, actual)
    assert struct.pack("<d", actual) == struct.pack("<d", expected), (expected, actual)


def _roundtrip_reals(api, executor, table, values):
    executor.execute(f"CREATE TABLE {table} (id INTEGER PRIMARY KEY, v REAL)", ())
    projected = api.project_real("v", "v")
    insert = f"INSERT INTO {table} (id, v) VALUES (?, CAST(? AS REAL)) RETURNING " + projected
    read = f"SELECT {projected} FROM {table} WHERE id = ?"
    # SQLite returns the stored double on a naked REAL read. D1 JSON turns an
    # integral REAL above 2**53 into an integer token, which this port rejects
    # unless it went through project_real. That naked read is not the D1 channel.
    raw = f"SELECT v AS stored FROM {table} WHERE id = ?"
    rows = list(enumerate(values, start=1))
    sqlite = isinstance(executor, api.SQLiteExecutor)
    for offset in range(0, len(rows), 100):
        chunk = rows[offset : offset + 100]
        returned = executor.batch(
            [api.BoundStatement(insert, (index, value)) for index, value in chunk]
        )
        reread = executor.batch([api.BoundStatement(read, (index,)) for index, _ in chunk])
        stored = (
            executor.batch([api.BoundStatement(raw, (index,)) for index, _ in chunk])
            if sqlite
            else None
        )
        assert len(returned) == len(reread) == len(chunk)
        if stored is not None:
            assert len(stored) == len(chunk)
        for position, ((_index, value), back, again) in enumerate(
            zip(chunk, returned, reread, strict=True)
        ):
            assert list(back[0]) == ["v"]
            _assert_projected_bits(back[0]["v"], value)
            assert list(again[0]) == ["v"]
            _assert_projected_bits(again[0]["v"], value)
            if stored is not None:
                _assert_projected_bits(stored[position][0]["stored"], value)


def test_real_counterexamples_roundtrip_returning_and_reread(api, executor):
    _roundtrip_reals(api, executor, "real_counter", _REAL_COUNTEREXAMPLES)


def test_d1_integer_token_tie_roundtrips(api, executor):
    _roundtrip_reals(api, executor, "real_tie", (5.237225627836872e17,))


def test_exponent_spanning_reals_roundtrip_in_bounded_batches(api, executor):
    _roundtrip_reals(api, executor, "real_span", _exponent_span())


def test_projected_json_number_keeps_exact_float_and_rejects_inexact_integer(api):
    def response(value):
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {"success": True, "results": [{"__dq_real_text__v": value}]},
            },
        )

    assert api.D1Executor(lambda _: response(1.25)).execute("SELECT 1", ()) == [{"v": 1.25}]
    integral = api.D1Executor(lambda _: response(2**53)).execute("SELECT 1", ())
    assert integral == [{"v": float(2**53)}]
    assert type(integral[0]["v"]) is float
    # Not the exact integer of its double (65316304657367072). Still closer to
    # that double than to either neighbor, which is how D1 JSON spells it.
    rounded = api.D1Executor(lambda _: response(65316304657367070)).execute("SELECT 1", ())
    assert rounded == [{"v": 65316304657367072.0}]
    assert type(rounded[0]["v"]) is float
    # Workerd spells this even significand as an integer token that sits on a
    # midpoint. The integer token round-trips; the same digits as text do not.
    tie = 523722562783687200
    tied = api.D1Executor(lambda _: response(tie)).execute("SELECT 1", ())
    assert tied == [{"v": 5.237225627836872e17}]
    assert type(tied[0]["v"]) is float
    with pytest.raises(api.CommitOutcomeUnknown):
        api.D1Executor(lambda _: response(str(tie))).execute("SELECT 1", ())
    with pytest.raises(api.CommitOutcomeUnknown):
        api.D1Executor(lambda _: response(2**53 + 1)).execute("SELECT 1", ())


def test_real_projection_evaluates_a_volatile_expression_once(api):
    connection = sqlite3.connect(":memory:")
    calls = 0

    def counter():
        nonlocal calls
        calls += 1
        return 1.25

    connection.create_function("dq_real_once", 0, counter)
    try:
        row = api.SQLiteExecutor(connection).execute(
            "SELECT " + api.project_real("dq_real_once()", "v"), ()
        )
        assert row == [{"v": 1.25}]
        assert calls == 1
    finally:
        connection.close()


def test_nonfinite_real_mutation_is_not_a_successful_null(api, executor):
    executor.execute("CREATE TABLE nonfinite_probe (id INTEGER PRIMARY KEY)", ())
    statement = "INSERT INTO nonfinite_probe (id) VALUES (1) RETURNING " + _project_real(
        "1e999", "v"
    )
    with pytest.raises(api.ExecutorError) as caught:
        executor.execute(statement, ())
    durable = executor.execute("SELECT id FROM nonfinite_probe", ())
    assert "1e999" not in str(caught.value)
    assert caught.value.__cause__ is None
    if isinstance(executor, api.SQLiteExecutor):
        assert not isinstance(caught.value, api.CommitOutcomeUnknown)
        assert durable == []
    else:
        assert isinstance(caught.value, api.CommitOutcomeUnknown)
        assert durable == [{"id": 1}]


def test_sqlite_explicit_transactions_work_with_autocommit_connection(api):
    connection = sqlite3.connect(":memory:", autocommit=True)
    try:
        executor = api.SQLiteExecutor(connection)
        executor.execute("CREATE TABLE autocommit_probe (id INTEGER PRIMARY KEY)", ())
        assert not connection.in_transaction
        with pytest.raises(api.ExecutorError):
            executor.batch(
                [
                    api.BoundStatement("INSERT INTO autocommit_probe VALUES (1)", ()),
                    api.BoundStatement("INSERT INTO autocommit_probe VALUES (1)", ()),
                ]
            )
        assert not connection.in_transaction
        assert executor.execute("SELECT * FROM autocommit_probe", ()) == []
    finally:
        connection.close()
