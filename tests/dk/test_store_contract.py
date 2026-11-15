"""Durable-store contract for the SQLite adapter and the D1 HTTP fake.

The fake speaks the D1 envelope over a local SQLite file. It is not cloud proof.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import jwt
import pytest
from digikey.db_schema import Base
from digikey.key_crypto import generate_raw_key, hash_secret, verify_secret
from digikey.license_heartbeat import resolve_license_state
from digikey.store.errors import UniqueViolation
from fastapi.testclient import TestClient

ADMIN = "admin-secret"
BFF = "bff-secret"
TOKEN = "test-token-not-a-secret"
FIXED_EXP = 1700000000


class FakeD1:
    """HTTP fake. One lock per call so select-then-update can interleave."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.served_by_primary = True
        self.fail_insert_prefix: str | None = None
        self.posts: list[dict] = []

    def post(self, url, headers, body, content_type):
        del url, headers, content_type
        payload = json.loads(body)
        statements = payload if isinstance(payload, list) else [payload]
        results = []
        with self.lock:
            self.posts.append({"statements": statements})
            for item in statements:
                sql = item["sql"]
                params = item.get("params") or []
                upper = " ".join(sql.split()).upper()
                if self.fail_insert_prefix and upper.startswith(self.fail_insert_prefix):
                    return 500, json.dumps(
                        {"success": False, "errors": [{"message": "forced insert failure"}]}
                    )
                try:
                    cursor = self.conn.execute(sql, params)
                    rows = [dict(row) for row in cursor.fetchall()] if cursor.description else []
                    self.conn.commit()
                except sqlite3.IntegrityError as exc:
                    self.conn.rollback()
                    return 200, json.dumps(
                        {
                            "success": False,
                            "errors": [{"message": str(exc)}],
                            "result": [
                                {
                                    "success": False,
                                    "errors": [{"message": str(exc)}],
                                    "results": [],
                                    "meta": {"served_by_primary": self.served_by_primary},
                                }
                            ],
                        }
                    )
                results.append(
                    {
                        "success": True,
                        "results": rows,
                        "meta": {"served_by_primary": self.served_by_primary},
                    }
                )
        return 200, json.dumps({"success": True, "errors": [], "result": results})


def _reset_db() -> None:
    from digikey import db

    db._engine = None
    db._session_factory = None


@pytest.fixture(params=["sqlite", "d1"])
def backend(request, monkeypatch, tmp_path):
    _reset_db()
    fake = None
    db_path = tmp_path / "store.db"
    if request.param == "sqlite":
        monkeypatch.setenv("DIGIKEY_DATABASE_URL", f"sqlite:///{db_path}")
        monkeypatch.delenv("DIGIKEY_D1_API_TOKEN", raising=False)
        monkeypatch.delenv("DIGIKEY_D1_ACCOUNT_ID", raising=False)
    else:
        monkeypatch.setenv("DIGIKEY_DATABASE_URL", "d1://test-db")
        monkeypatch.setenv("DIGIKEY_D1_ACCOUNT_ID", "acct")
        monkeypatch.setenv("DIGIKEY_D1_API_TOKEN", TOKEN)
        for name in ("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN"):
            monkeypatch.setenv(name, f"other-{name}")
        fake = FakeD1(db_path)
        monkeypatch.setattr("digikey.store.d1_http.default_http_post", fake.post)
    from digikey.store import store

    opened = store()
    opened.init()
    yield request.param, opened, fake, db_path
    _reset_db()


def _issue_key(durable, **overrides):
    raw, prefix = generate_raw_key()
    fields = {
        "key_hash": hash_secret(raw),
        "key_prefix": prefix,
        "tenant_slug": "acme",
        "scopes": ["digigraph:chat"],
        "kind": "standard",
        "label": "desk",
    }
    fields.update(overrides)
    return raw, durable.insert_api_key(fields)


def test_issue_round_trip_never_stores_the_raw_key(backend) -> None:
    _name, durable, _fake, db_path = backend
    raw, row = _issue_key(durable)
    assert raw.encode() not in db_path.read_bytes()
    assert raw not in json.dumps(row, default=str)
    assert verify_secret(raw, row["key_hash"])
    assert len(row["key_prefix"]) == 16
    assert row["kind"] == "standard"
    assert row["scopes"] == ["digigraph:chat"]
    assert row["label"] == "desk"
    assert row["tenant_slug"] == "acme"
    assert isinstance(row["created_at"], datetime)
    assert row["created_at"].tzinfo is not None
    assert row["created_at"].utcoffset() == timezone.utc.utcoffset(row["created_at"])


def test_services_null_stays_distinct_from_empty_list(backend) -> None:
    _name, durable, _fake, _path = backend
    empty = durable.insert_license(
        {
            "license_id": "lic-empty",
            "customer_slug": "acme",
            "hosts": ["app.example"],
            "services": [],
            "expires_at": FIXED_EXP,
        }
    )
    absent = durable.insert_license(
        {
            "license_id": "lic-absent",
            "customer_slug": "acme",
            "hosts": ["app.example"],
            "services": None,
            "expires_at": FIXED_EXP,
        }
    )
    assert empty["services"] == []
    assert absent["services"] is None


def test_duplicate_key_prefix_and_subject(backend) -> None:
    _name, durable, _fake, _path = backend
    raw, row = _issue_key(durable)
    del raw
    with pytest.raises(UniqueViolation):
        durable.insert_api_key(
            {
                "key_hash": hash_secret("dgk_live_other"),
                "key_prefix": row["key_prefix"],
                "tenant_slug": "acme",
                "scopes": ["digigraph:chat"],
                "kind": "standard",
            }
        )
    durable.create_profile_pointer(subject="alice", tenant_slug="acme")
    with pytest.raises(ValueError):
        durable.create_profile_pointer(subject="alice", tenant_slug="acme")


def test_integer_params_compare_and_hex_jti_is_accepted(backend) -> None:
    name, durable, fake, _path = backend
    jti = uuid.uuid4().hex
    assert len(jti) == 32 and "-" not in jti
    durable.insert_jti({"jti": jti, "api_key_id": None, "subject": "alice", "exp": 100})
    assert [row["jti"] for row in durable.list_live_jtis_for_subject("alice", 50)] == [jti]
    assert durable.list_live_jtis_for_subject("alice", 100) == []
    if name == "d1":
        assert fake is not None
        bound = [
            item.get("params")
            for call in fake.posts
            for item in call["statements"]
            if "exp >" in item["sql"]
        ]
        assert bound
        flat = [param for params in bound for param in params]
        assert "50" in flat or "100" in flat
        assert all(isinstance(param, str) for param in flat)


def test_expired_jti_is_left_out_of_revoke_enumeration(backend) -> None:
    _name, durable, _fake, _path = backend
    _raw, key = _issue_key(durable)
    live = uuid.uuid4().hex
    stale = uuid.uuid4().hex
    durable.insert_jti({"jti": live, "api_key_id": key["id"], "subject": None, "exp": FIXED_EXP})
    durable.insert_jti({"jti": stale, "api_key_id": key["id"], "subject": None, "exp": 10})
    found = durable.list_live_jtis_for_key(key["id"], 1_000)
    assert [row["jti"] for row in found] == [live]


def test_license_states(backend) -> None:
    _name, durable, _fake, _path = backend
    now = 1_700_000_000
    durable.insert_license(
        {
            "license_id": "lic-expired",
            "customer_slug": "acme",
            "hosts": ["app.example"],
            "services": None,
            "expires_at": now - 10_000,
        }
    )
    durable.insert_license(
        {
            "license_id": "lic-live",
            "customer_slug": "acme",
            "hosts": ["app.example"],
            "services": ["digisearch-corpus"],
            "expires_at": now + 10_000,
        }
    )
    durable.revoke_license("lic-live")
    expired = durable.heartbeat_license("lic-expired")
    revoked = durable.heartbeat_license("lic-live")
    missing = durable.heartbeat_license("lic-missing")
    assert resolve_license_state(
        row_exists=True,
        revoked=False,
        expires_at=expired["expires_at"],
        now=now,
    ) == "expired"
    assert resolve_license_state(
        row_exists=True,
        revoked=revoked["revoked_at"] is not None,
        expires_at=revoked["expires_at"],
        now=now,
    ) == "revoked"
    assert resolve_license_state(
        row_exists=missing is not None,
        revoked=False,
        expires_at=None,
        now=now,
    ) == "unknown"


def test_concurrent_jti_inserts_and_lost_update_bump(backend) -> None:
    _name, durable, _fake, _path = backend
    errors: list[BaseException] = []

    def insert(jti: str) -> None:
        try:
            durable.insert_jti(
                {"jti": jti, "api_key_id": None, "subject": "conc", "exp": FIXED_EXP}
            )
        except BaseException as exc:
            errors.append(exc)

    first, second = uuid.uuid4().hex, uuid.uuid4().hex
    threads = [threading.Thread(target=insert, args=(jti,)) for jti in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    stored = {row["jti"] for row in durable.list_live_jtis_for_subject("conc", 1_000)}
    assert stored == {first, second}

    durable.create_profile_pointer(subject="bumped", tenant_slug="acme")

    def bump() -> None:
        try:
            durable.bump_profile_version("bumped")
        except BaseException as exc:
            errors.append(exc)

    bumpers = [threading.Thread(target=bump) for _ in range(2)]
    for thread in bumpers:
        thread.start()
    for thread in bumpers:
        thread.join()
    assert errors == []
    assert durable.get_profile_pointer("bumped")["profile_version"] in {2, 3}


def test_schema_matches_db_schema_and_accepts_hex_jti() -> None:
    from digikey.store.d1_store import _SCHEMA_PATH, _split_sql

    text = _SCHEMA_PATH.read_text(encoding="utf-8")
    code = "\n".join(line.split("--", 1)[0] for line in text.splitlines())
    # Existing tables keep their permissive contract. Product sessions restrict
    # project names independently of the machine-key/JTI storage contract.
    legacy_code = "\n".join(
        statement for statement in _split_sql(code) if "digikey_product_sessions" not in statement
    )
    assert "CHECK" not in legacy_code.upper()
    assert "CHAR(36)" not in code.upper()
    assert "jti TEXT PRIMARY KEY NOT NULL" in text
    columns: dict[str, dict[str, bool]] = {}
    indexes: dict[str, tuple[bool, tuple[str, ...]]] = {}
    for statement in _split_sql(text):
        upper = statement.upper()
        if upper.startswith("CREATE TABLE"):
            name = statement.split("(")[0].split()[-1]
            # SQLite understands composite primary keys; splitting on commas does not.
            with sqlite3.connect(":memory:") as schema_db:
                schema_db.execute(statement)
                columns[name] = {
                    row[1]: not bool(row[3])
                    for row in schema_db.execute(f"PRAGMA table_info({name})")
                }
        elif upper.startswith("CREATE"):
            unique = upper.startswith("CREATE UNIQUE INDEX")
            after = statement.split("EXISTS", 1)[1].strip()
            idx_name = after.split()[0]
            col_part = statement[statement.index("(") + 1 : statement.rindex(")")]
            indexes[idx_name] = (unique, tuple(part.strip() for part in col_part.split(",")))
    sa_columns = {
        table.name: {column.name: bool(column.nullable) for column in table.columns}
        for table in Base.metadata.tables.values()
    }
    sa_indexes = {
        index.name: (bool(index.unique), tuple(column.name for column in index.columns))
        for table in Base.metadata.tables.values()
        for index in table.indexes
    }
    assert columns == sa_columns
    assert indexes == sa_indexes


def test_database_url_routing(monkeypatch) -> None:
    from digikey.store import store

    from digikey import db

    monkeypatch.delenv("DIGIKEY_DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DIGIKEY_DATABASE_URL is not set"):
        db.database_url()

    monkeypatch.setenv("DIGIKEY_DATABASE_URL", "d1://abc")
    called: list[str] = []

    def _normalize(url: str) -> str:
        called.append(url)
        return url

    original_normalize = db._normalize_postgres_driver
    monkeypatch.setattr(db, "_normalize_postgres_driver", _normalize)
    assert db.database_url() == "d1://abc"
    assert called == []
    monkeypatch.setattr(db, "_normalize_postgres_driver", original_normalize)

    def _create_engine(*_args, **_kwargs):
        raise AssertionError("d1:// must not call create_engine")

    monkeypatch.setattr(db, "create_engine", _create_engine)
    db._engine = object()
    with pytest.raises(RuntimeError, match="does not use a SQLAlchemy engine"):
        db.get_engine()
    db._engine = None
    with pytest.raises(RuntimeError, match="does not use a SQLAlchemy engine"):
        db.get_engine()

    for name in ("CLOUDFLARE_API_TOKEN", "VECTORIZE_API_TOKEN", "D1_API_TOKEN"):
        monkeypatch.setenv(name, "present")
    monkeypatch.delenv("DIGIKEY_D1_API_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="DIGIKEY_D1_API_TOKEN is not set"):
        store()
    monkeypatch.setenv("DIGIKEY_D1_API_TOKEN", TOKEN)
    monkeypatch.delenv("DIGIKEY_D1_ACCOUNT_ID", raising=False)
    with pytest.raises(RuntimeError, match="DIGIKEY_D1_ACCOUNT_ID is not set"):
        store()
    monkeypatch.setenv("DIGIKEY_D1_ACCOUNT_ID", "acct")
    opened = store()
    assert type(opened).__name__ == "D1Store"
    assert TOKEN not in repr(opened)

    monkeypatch.setenv("DIGIKEY_DATABASE_URL", "postgres://db.example/digikey")
    assert db.database_url() == "postgresql+psycopg://db.example/digikey"
    assert type(store()).__name__ == "SqlAlchemyStore"
    db._engine = None
    db._session_factory = None


@pytest.fixture(params=["sqlite", "d1"])
def client(request, monkeypatch, tmp_path):
    fakeredis = pytest.importorskip("fakeredis")
    from digikey import blocklist

    _reset_db()
    blocklist.reset_client_cache()
    db_path = tmp_path / "http.db"
    fake = None
    if request.param == "sqlite":
        monkeypatch.setenv("DIGIKEY_DATABASE_URL", f"sqlite:///{db_path}")
    else:
        monkeypatch.setenv("DIGIKEY_DATABASE_URL", "d1://test-db")
        monkeypatch.setenv("DIGIKEY_D1_ACCOUNT_ID", "acct")
        monkeypatch.setenv("DIGIKEY_D1_API_TOKEN", TOKEN)
        fake = FakeD1(db_path)
        monkeypatch.setattr("digikey.store.d1_http.default_http_post", fake.post)
    monkeypatch.setenv("DIGIKEY_ALLOW_EPHEMERAL_KEY", "1")
    monkeypatch.setenv("DIGIKEY_ADMIN_TOKEN", ADMIN)
    monkeypatch.setenv("DIGIKEY_BFF_TOKEN", BFF)
    monkeypatch.setenv("DIGIKEY_BLOCKLIST_REDIS_URL", "redis://fake")
    monkeypatch.setenv("DIGIKEY_RL_PER_MIN", "100000")
    monkeypatch.setenv("DIGIKEY_RL_BURST", "100000")
    from digikey.ratelimit import reset_limiter_for_tests

    reset_limiter_for_tests()
    redis = fakeredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(blocklist, "_get_client", lambda: redis)
    from digikey.server import app

    with TestClient(app) as http:
        yield request.param, http, fake, redis, db_path
    reset_limiter_for_tests()
    blocklist.reset_client_cache()
    _reset_db()


def _admin(http: TestClient, path: str, **kwargs):
    headers = {"Authorization": f"Bearer {ADMIN}"}
    headers.update(kwargs.pop("headers", {}))
    return http.post(path, headers=headers, **kwargs)


def _create_key(http: TestClient) -> tuple[str, str]:
    response = _admin(
        http,
        "/v1/admin/keys",
        json={"tenant_slug": "acme", "label": "test", "scopes": ["digigraph:chat"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return body["id"], body["api_key"]


def _exchange_key(http: TestClient, api_key: str) -> dict:
    response = http.post("/v1/oauth/token", json={"grant_type": "api_key", "api_key": api_key})
    assert response.status_code == 200, response.text
    return response.json()


def _exchange_bff(http: TestClient, subject: str) -> dict:
    response = http.post(
        "/v1/oauth/token",
        headers={"Authorization": f"Bearer {BFF}"},
        json={"grant_type": "bff_session", "tenant_slug": "acme", "subject": subject},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _key_row(client_bundle, key_id: str) -> dict:
    from digikey.store import store

    return store().get_api_key(key_id)


def test_key_revoke_writes_redis_before_revoked_at(client, monkeypatch) -> None:
    from digikey import blocklist

    _name, http, _fake, _redis, _path = client
    key_id, raw = _create_key(http)
    _exchange_key(http, raw)
    seen: list[object] = []
    real = blocklist.write_blocklist_bulk

    def spy(entries):
        seen.append(_key_row(client, key_id)["revoked_at"])
        return real(entries)

    monkeypatch.setattr(blocklist, "write_blocklist_bulk", spy)
    response = _admin(http, f"/v1/admin/keys/{key_id}/revoke")
    assert response.status_code == 200, response.text
    assert seen == [None]
    assert _key_row(client, key_id)["revoked_at"] is not None
    assert response.json()["jtis_invalidated"] == 1

    def down(_entries):
        raise blocklist.BlocklistUnavailable("down")

    monkeypatch.setattr(blocklist, "write_blocklist_bulk", down)
    key_id_2, raw_2 = _create_key(http)
    _exchange_key(http, raw_2)
    failed = _admin(http, f"/v1/admin/keys/{key_id_2}/revoke")
    assert failed.status_code == 503
    assert "auth_backend_unavailable" in failed.text
    assert _key_row(client, key_id_2)["revoked_at"] is None

    monkeypatch.setattr(blocklist, "write_blocklist_bulk", real)
    again = _admin(http, f"/v1/admin/keys/{key_id}/revoke")
    assert again.status_code == 200
    blocked = http.post("/v1/oauth/token", json={"grant_type": "api_key", "api_key": raw})
    assert blocked.status_code == 401
    assert "key revoked" in blocked.text


def test_revoke_count_skips_expired_jtis(client) -> None:
    _name, http, _fake, _redis, _path = client
    from digikey.store import store

    key_id, raw = _create_key(http)
    _exchange_key(http, raw)
    _exchange_key(http, raw)
    store().insert_jti(
        {"jti": uuid.uuid4().hex, "api_key_id": key_id, "subject": None, "exp": 10}
    )
    response = _admin(http, f"/v1/admin/keys/{key_id}/revoke")
    assert response.status_code == 200, response.text
    assert response.json()["jtis_invalidated"] == 2


def test_bff_revoke_is_subject_scoped_and_rehydrates(client) -> None:
    from digikey.blocklist_rehydrate import rehydrate_blocklist_from_db
    from digikey.store import store

    from digikey import blocklist

    _name, http, _fake, redis, _path = client
    alice = _exchange_bff(http, "alice")
    bob = _exchange_bff(http, "bob")
    alice_jti = jwt.decode(alice["access_token"], options={"verify_signature": False})["jti"]
    bob_jti = jwt.decode(bob["access_token"], options={"verify_signature": False})["jti"]
    store().insert_jti(
        {"jti": uuid.uuid4().hex, "api_key_id": None, "subject": "alice", "exp": 10}
    )
    seen: list[object] = []
    real = blocklist.write_blocklist_bulk

    def spy(entries):
        rows = store().list_live_jtis_for_subject("alice", 1_000)
        seen.append(all(store().get_jti(row["jti"])["revoked_at"] is None for row in rows))
        return real(entries)

    monkeypatch_spy = spy
    blocklist.write_blocklist_bulk = monkeypatch_spy  # type: ignore[method-assign]
    try:
        response = _admin(http, "/v1/admin/bff-sessions/revoke", json={"subject": "alice"})
    finally:
        blocklist.write_blocklist_bulk = real
    assert response.status_code == 200, response.text
    assert seen == [True]
    assert response.json()["jtis_invalidated"] == 1
    assert store().get_jti(alice_jti)["revoked_at"] is not None
    assert store().get_jti(bob_jti)["revoked_at"] is None

    redis.flushall()
    written = rehydrate_blocklist_from_db(store())
    assert written == 1
    assert redis.exists(f"jti:{alice_jti}")
    assert not redis.exists(f"jti:{bob_jti}")

    def down(_entries):
        raise blocklist.BlocklistUnavailable("down")

    blocklist.write_blocklist_bulk = down  # type: ignore[method-assign]
    try:
        failed = _admin(http, "/v1/admin/bff-sessions/revoke", json={"subject": "bob"})
    finally:
        blocklist.write_blocklist_bulk = real
    assert failed.status_code == 503
    assert "auth_backend_unavailable" in failed.text
    assert store().get_jti(bob_jti)["revoked_at"] is None


def test_replica_read_fails_closed_on_heartbeat(client) -> None:
    name, http, fake, _redis, _path = client
    if name != "d1":
        return
    from digikey.jwt_issue import issue_license_token
    from digikey.server import _kid, _private_key
    from digikey.store import store

    token, license_id, exp = issue_license_token(
        _private_key,
        kid=_kid,
        customer_slug="acme",
        hosts=["app.example"],
        services=None,
        term_days=30,
    )
    store().insert_license(
        {
            "license_id": license_id,
            "customer_slug": "acme",
            "hosts": ["app.example"],
            "services": None,
            "expires_at": exp,
        }
    )
    body = {
        "license_id": license_id,
        "customer": "acme",
        "license_status": "valid",
        "version": "1",
        "hosts_configured": ["app.example"],
        "started_at": "2026-11-14T00:00:00Z",
        "seq": 1,
    }
    ok = http.post(
        "/v1/licenses/heartbeat",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
    )
    assert ok.status_code == 200, ok.text
    assert fake is not None
    fake.served_by_primary = False
    failed = http.post(
        "/v1/licenses/heartbeat",
        headers={"Authorization": f"Bearer {token}"},
        json=body,
    )
    assert failed.status_code == 503
    assert "license_store_unavailable" in failed.text
    assert "unknown_license" not in failed.text


def _fixed_token(jti: str) -> str:
    return jwt.encode({"jti": jti, "exp": FIXED_EXP, "sub": "fixed"}, "secret", algorithm="HS256")


def test_duplicate_jti_returns_the_token_only_when_the_row_matches(client, monkeypatch) -> None:
    from digikey.store import store

    _name, http, _fake, _redis, _path = client
    jti = uuid.uuid4().hex
    token = _fixed_token(jti)
    monkeypatch.setattr("digikey.server.issue_access_token", lambda *_a, **_k: (token, jti))
    key_id, raw = _create_key(http)
    first = _exchange_key(http, raw)
    assert first["access_token"] == token
    second = _exchange_key(http, raw)
    assert second["access_token"] == token
    assert store().get_jti(jti)["exp"] == FIXED_EXP
    assert store().get_jti(jti)["api_key_id"] == key_id

    other_jti = uuid.uuid4().hex
    other = _fixed_token(other_jti)
    monkeypatch.setattr("digikey.server.issue_access_token", lambda *_a, **_k: (other, other_jti))
    _exchange_key(http, raw)
    _key_b, raw_b = _create_key(http)
    mismatch = http.post("/v1/oauth/token", json={"grant_type": "api_key", "api_key": raw_b})
    assert mismatch.status_code == 503
    assert "token issuance unavailable" in mismatch.text
    assert other not in mismatch.text
    assert store().get_jti(other_jti)["api_key_id"] == key_id

    bff_jti = uuid.uuid4().hex
    bff_token = _fixed_token(bff_jti)
    monkeypatch.setattr(
        "digikey.server.issue_access_token", lambda *_a, **_k: (bff_token, bff_jti)
    )
    _exchange_bff(http, "alice")
    conflict = http.post(
        "/v1/oauth/token",
        headers={"Authorization": f"Bearer {BFF}"},
        json={"grant_type": "bff_session", "tenant_slug": "acme", "subject": "bob"},
    )
    assert conflict.status_code == 503
    assert bff_token not in conflict.text
    stored = store().get_jti(bff_jti)
    assert stored["subject"] == "alice"
    assert stored["exp"] == FIXED_EXP


def test_forced_jti_insert_failure_returns_503_without_a_token(client, monkeypatch) -> None:
    name, http, fake, _redis, _path = client
    _key_id, raw = _create_key(http)
    if name == "sqlite":

        def boom(*_args, **_kwargs):
            raise RuntimeError("simulated jti_issued insert failure")

        monkeypatch.setattr("digikey.server.JtiIssuedRow", boom)
    else:
        assert fake is not None
        fake.fail_insert_prefix = "INSERT INTO DIGIKEY_JTI_ISSUED"
        before = len(fake.posts)
    response = http.post("/v1/oauth/token", json={"grant_type": "api_key", "api_key": raw})
    assert response.status_code == 503
    assert "token issuance unavailable" in response.text
    assert "access_token" not in response.json()
    if name == "d1":
        inserts = [
            item
            for call in fake.posts[before:]
            for item in call["statements"]
            if item["sql"].lstrip().upper().startswith("INSERT INTO DIGIKEY_JTI_ISSUED")
        ]
        assert len(inserts) == 1


def test_served_by_primary_false_refuses_exchange(client) -> None:
    name, http, fake, _redis, _path = client
    if name != "d1":
        return
    _key_id, raw = _create_key(http)
    assert fake is not None
    fake.served_by_primary = False
    response = http.post("/v1/oauth/token", json={"grant_type": "api_key", "api_key": raw})
    assert response.status_code == 503
    assert "token issuance unavailable" in response.text
    assert "access_token" not in response.text
