"""Product session issuance, rotation, revocation and verifier isolation."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from digikey.crypto_keys import public_key_to_pem
from digikey.jwt_issue import issue_access_token, issue_license_token
from digikey.jwt_verify import JwtVerificationError, decode_token
from digikey.product_contract import product_issuer
from digikey.product_identity import put_user
from digikey.product_session import (
    RefreshReplay,
    UnknownSession,
    decode_product_token,
    issue_product_session,
    refresh_product_session,
    revoke_product_session,
)

from tests.dk.test_store_contract import FakeD1

pytestmark = pytest.mark.unit


class TransactionalD1(FakeD1):
    """Run each fake HTTP batch in one SQLite transaction, like D1."""

    fail_rotation = False

    def post(self, url, headers, body, content_type):
        payload = json.loads(body)
        statements = payload if isinstance(payload, list) else [payload]
        results = []
        with self.lock:
            self.posts.append({"statements": statements})
            try:
                with self.conn:
                    for item in statements:
                        if self.fail_rotation and item["sql"].startswith(
                            "UPDATE digikey_product_sessions SET used_at"
                        ):
                            raise sqlite3.IntegrityError("injected rotation failure")
                        cursor = self.conn.execute(item["sql"], item.get("params") or [])
                        rows = (
                            [dict(row) for row in cursor.fetchall()] if cursor.description else []
                        )
                        results.append(
                            {"success": True, "results": rows, "meta": {"served_by_primary": True}}
                        )
            except sqlite3.IntegrityError as exc:
                return 200, json.dumps({"success": False, "errors": [{"message": str(exc)}]})
        return 200, json.dumps({"success": True, "result": results})


@pytest.fixture(params=["sqlite", "d1"])
def backend(request, monkeypatch, tmp_path):
    from digikey.store.d1_store import D1Store
    from digikey.store.sqlalchemy_store import SqlAlchemyStore

    from digikey import db

    db._engine = None
    db._session_factory = None
    path = tmp_path / "sessions.db"
    fake = None
    if request.param == "sqlite":
        monkeypatch.setenv("DIGIKEY_DATABASE_URL", f"sqlite:///{path}")
        opened = SqlAlchemyStore()
    else:
        fake = TransactionalD1(path)
        opened = D1Store("test", account_id="test", api_token="test", http_post=fake.post)
    opened.init()
    yield request.param, opened, fake, path
    if db._engine is not None:
        db._engine.dispose()
    if fake:
        fake.conn.close()
    db._engine = None
    db._session_factory = None


@pytest.fixture
def store(backend):
    return backend[1]


@pytest.fixture
def key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def issued(store, key):
    put_user(store, project="core", user_id="u1", email_verified=True)
    return issue_product_session(store, key, kid="k", project="core", user_id="u1")


def test_claims_and_hash_only_storage(store, key, issued, backend):
    claims = decode_product_token(issued.access_token, public_key=key.public_key())
    assert set(claims.raw) == {
        "sub",
        "iss",
        "aud",
        "iat",
        "exp",
        "jti",
        "principal_kind",
        "project",
    }
    assert claims.sub == "u1"
    assert claims.iss == product_issuer()
    assert claims.aud == "digikey-product"
    assert claims.principal_kind == "product_session"
    assert claims.raw["project"] == "core"
    assert claims.exp == issued.access_exp == claims.raw["iat"] + 900
    assert len(claims.jti) == 32
    int(claims.jti, 16)
    row = store.get_jti(claims.jti)
    assert row["api_key_id"] is None
    assert row["subject"] == "core:u1"
    assert row["exp"] == issued.access_exp
    session = store.get_product_session(issued.session_id)
    assert session["refresh_hash"] == hashlib.sha256(issued.refresh_token.encode()).hexdigest()
    assert issued.refresh_token.encode() not in backend[3].read_bytes()
    if backend[2]:
        assert issued.refresh_token not in str(backend[2].posts)


def test_issuer_emits_a_single_product_audience(store, key, issued):
    refreshed = refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    for token in (issued.access_token, refreshed.access_token):
        payload = jwt.decode(token, options={"verify_signature": False})
        audience = payload["aud"]
        assert audience == "digikey-product"
        assert isinstance(audience, str)


def test_refresh_replay_refused(store, key, issued):
    second = refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    assert second.refresh_token != issued.refresh_token
    assert second.session_id != issued.session_id
    assert store.get_product_session(issued.session_id)["used_at"] is not None
    assert decode_product_token(second.access_token, public_key=key.public_key()).sub == "u1"
    with patch("digikey.product_session.jwt.encode", side_effect=AssertionError("signed replay")):
        with pytest.raises(RefreshReplay):
            refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)


def _successor(session_id: str, now: datetime) -> dict:
    return {
        "session_id": "successor-of-" + session_id,
        "project": "core",
        "user_id": "u1",
        "refresh_hash": "c" * 64,
        "access_jti": "d" * 32,
        "access_exp": int(now.timestamp()) + 900,
        "family_id": session_id,
        "refresh_exp": int(now.timestamp()) + 30 * 24 * 60 * 60,
    }


def test_refresh_expires_on_both_stores(store, key, backend):
    """An unused refresh credential dies at its expiry, including one issued 365 days ago."""
    from digikey.product_session import REFRESH_TTL_SEC

    put_user(store, project="core", user_id="u1", email_verified=True)
    start = datetime(2026, 6, 1, tzinfo=timezone.utc)
    live = issue_product_session(store, key, kid="k", project="core", user_id="u1", now=start)
    stored = store.get_product_session(live.session_id)
    assert stored["family_id"] == live.session_id
    assert stored["refresh_exp"] == int(start.timestamp()) + REFRESH_TTL_SEC
    refreshed = refresh_product_session(
        store,
        key,
        kid="k",
        refresh_token=live.refresh_token,
        now=start + timedelta(seconds=REFRESH_TTL_SEC - 1),
    )
    assert refreshed.session_id != live.session_id
    assert store.get_product_session(refreshed.session_id)["family_id"] == live.session_id

    stale = issue_product_session(store, key, kid="k", project="core", user_id="u1", now=start)
    deadline = start + timedelta(seconds=REFRESH_TTL_SEC)
    with patch("digikey.product_session.jwt.encode", side_effect=AssertionError("signed expired")):
        with pytest.raises(UnknownSession):
            refresh_product_session(
                store, key, kid="k", refresh_token=stale.refresh_token, now=deadline
            )
    assert store.get_product_session(stale.session_id)["used_at"] is None
    rotated = store.rotate_product_session(
        stale.session_id, _successor(stale.session_id, deadline), deadline
    )
    assert rotated is False
    assert store.get_product_session(stale.session_id)["used_at"] is None
    assert store.get_product_session("successor-of-" + stale.session_id) is None

    ancient_at = datetime.now(timezone.utc) - timedelta(days=365)
    ancient = issue_product_session(
        store, key, kid="k", project="core", user_id="u1", now=ancient_at
    )
    present = datetime.now(timezone.utc)
    with patch("digikey.product_session.jwt.encode", side_effect=AssertionError("signed ancient")):
        with pytest.raises(UnknownSession):
            refresh_product_session(
                store, key, kid="k", refresh_token=ancient.refresh_token, now=present
            )
    conn = sqlite3.connect(backend[3])
    try:
        assert conn.execute("SELECT count(*) FROM digikey_product_sessions").fetchone()[0] == 4
    finally:
        conn.close()


def test_refresh_replay_revokes_the_family(store, key, issued):
    """Reusing a consumed refresh revokes the successor chain, not only the presented row."""
    second = refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    third = refresh_product_session(store, key, kid="k", refresh_token=second.refresh_token)
    family = {
        row["family_id"]
        for row in (
            store.get_product_session(issued.session_id),
            store.get_product_session(second.session_id),
            store.get_product_session(third.session_id),
        )
    }
    assert family == {issued.session_id}
    with patch("digikey.product_session.jwt.encode", side_effect=AssertionError("signed replay")):
        with pytest.raises(RefreshReplay):
            refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    for session in (issued, second, third):
        row = store.get_product_session(session.session_id)
        assert row["revoked_at"] is not None
        claims = decode_product_token(session.access_token, public_key=key.public_key())
        assert store.get_jti(claims.jti)["revoked_at"] is not None
    with pytest.raises(UnknownSession):
        refresh_product_session(store, key, kid="k", refresh_token=third.refresh_token)


def test_lost_refresh_race_revokes_the_winning_family(store, key, issued):
    """A refresh that loses the consume race still revokes the winner's chain."""
    real_find = store.find_product_session
    started = {"done": False, "chain": None}

    def find_with_winner(refresh_hash):
        row = real_find(refresh_hash)
        if (
            not started["done"]
            and row is not None
            and row["session_id"] == issued.session_id
            and row["used_at"] is None
        ):
            started["done"] = True
            child = refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
            grandchild = refresh_product_session(
                store, key, kid="k", refresh_token=child.refresh_token
            )
            started["chain"] = (child, grandchild)
            return row
        return row

    with patch.object(store, "find_product_session", side_effect=find_with_winner):
        with pytest.raises(RefreshReplay):
            refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    child, grandchild = started["chain"]
    for session in (issued, child, grandchild):
        row = store.get_product_session(session.session_id)
        assert row["revoked_at"] is not None
        claims = decode_product_token(session.access_token, public_key=key.public_key())
        assert store.get_jti(claims.jti)["revoked_at"] is not None
    with pytest.raises(UnknownSession):
        refresh_product_session(store, key, kid="k", refresh_token=grandchild.refresh_token)


def test_jti_inserted_after_family_revocation_stays_revoked(store, key, issued):
    """Registering the winner's access JTI after the loser revokes cannot leave it live."""
    stale = store.get_product_session(issued.session_id)
    real_find = store.find_product_session
    real_insert = store.insert_jti

    def insert_after_loser(fields):
        reads = iter([stale, real_find(stale["refresh_hash"])])

        def find_snapshot(_refresh_hash):
            return next(reads)

        with patch.object(store, "find_product_session", side_effect=find_snapshot):
            with pytest.raises(RefreshReplay):
                refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
        real_insert(fields)

    with patch.object(store, "insert_jti", side_effect=insert_after_loser):
        winner = refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    assert store.get_product_session(winner.session_id)["revoked_at"] is not None
    claims = decode_product_token(winner.access_token, public_key=key.public_key())
    assert store.get_jti(claims.jti)["revoked_at"] is not None


def test_expired_access_rejected(store, key):
    put_user(store, project="core", user_id="u1", email_verified=True)
    old = issue_product_session(
        store,
        key,
        kid="k",
        project="core",
        user_id="u1",
        now=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    with pytest.raises(JwtVerificationError):
        decode_product_token(old.access_token, public_key=key.public_key())


@pytest.mark.parametrize("kind", ["machine", "license"])
def test_other_token_kinds_rejected(key, kind):
    if kind == "machine":
        token, _ = issue_access_token(key, kid="k", sub="key:1", tenant_slug="t", scopes=["read"])
    else:
        token, _, _ = issue_license_token(
            key, kid="k", customer_slug="acme", hosts=["acme.example"]
        )
    with pytest.raises(JwtVerificationError):
        decode_product_token(token, public_key=key.public_key())


def test_revoke_only_own_jti_and_verifier_stays_stateless(store, key, issued):
    other = issue_product_session(store, key, kid="k", project="core", user_id="u1")
    revoke_product_session(store, session_id=issued.session_id)
    claims = decode_product_token(issued.access_token, public_key=key.public_key())
    assert store.get_jti(claims.jti)["revoked_at"] is not None
    assert store.get_product_session(issued.session_id)["revoked_at"] is not None
    other_claims = decode_product_token(other.access_token, public_key=key.public_key())
    assert store.get_jti(other_claims.jti)["revoked_at"] is None
    with pytest.raises(UnknownSession):
        refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)


def test_wrong_issuer_rejected(key, issued, monkeypatch):
    monkeypatch.setenv("DIGIKEY_ISSUER", "http://evil.example")
    with pytest.raises(JwtVerificationError):
        decode_product_token(issued.access_token, public_key=key.public_key())


def test_machine_verifier_still_rejects_product(key, issued, monkeypatch):
    monkeypatch.setenv("DIGIKEY_AUDIENCE", "digi-ecosystem")
    monkeypatch.setenv("DIGIKEY_PUBLIC_KEY_PEM", public_key_to_pem(key.public_key()))
    monkeypatch.delenv("DIGIKEY_JWKS_URL", raising=False)
    product = jwt.decode(issued.access_token, options={"verify_signature": False})
    assert product["aud"] == "digikey-product"
    with pytest.raises(JwtVerificationError, match="Audience"):
        decode_token(issued.access_token)
    machine, _ = issue_access_token(key, kid="k", sub="key:1", tenant_slug="t", scopes=["read"])
    assert decode_token(machine).aud == "digi-ecosystem"


def test_unknown_user_before_signing(store, key):
    with patch(
        "digikey.product_session.jwt.encode", side_effect=AssertionError("signed missing user")
    ):
        with pytest.raises(UnknownSession):
            issue_product_session(store, key, kid="k", project="core", user_id="absent")


def test_unknown_refresh_and_revoke(store, key):
    with pytest.raises(UnknownSession):
        refresh_product_session(store, key, kid="k", refresh_token="absent")
    with pytest.raises(UnknownSession):
        revoke_product_session(store, session_id="absent")


def test_wrong_signature_and_principal_rejected(key, issued):
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    with pytest.raises(JwtVerificationError):
        decode_product_token(issued.access_token, public_key=other.public_key())
    payload = jwt.decode(issued.access_token, options={"verify_signature": False})
    payload["principal_kind"] = "api_key"
    token = jwt.encode(payload, key, algorithm="RS256")
    with pytest.raises(JwtVerificationError):
        decode_product_token(token, public_key=key.public_key())


def test_failed_rotation_rolls_back_old_and_new(store, key, issued, backend):
    from digikey.store.errors import StoreUnavailable
    from sqlalchemy import event

    from digikey import db

    def fail_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO digikey_product_sessions"):
            raise RuntimeError("injected rotation failure")

    if backend[2]:
        backend[2].fail_rotation = True
    else:
        event.listen(db._engine, "before_cursor_execute", fail_insert)
    try:
        with pytest.raises((RuntimeError, StoreUnavailable)):
            refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
    finally:
        if backend[2]:
            backend[2].fail_rotation = False
        else:
            event.remove(db._engine, "before_cursor_execute", fail_insert)
    assert store.get_product_session(issued.session_id)["used_at"] is None
    conn = sqlite3.connect(backend[3])
    try:
        assert conn.execute("SELECT count(*) FROM digikey_product_sessions").fetchone()[0] == 1
    finally:
        conn.close()
    refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)


def test_competing_refreshes_issue_once(store, key, issued):
    def refresh():
        try:
            return refresh_product_session(store, key, kid="k", refresh_token=issued.refresh_token)
        except RefreshReplay:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: refresh(), range(2)))
    assert sum(result is not None for result in results) == 1


def test_session_table_rejects_unknown_project(store):
    from digikey.store.errors import StoreUnavailable
    from sqlalchemy.exc import IntegrityError

    with pytest.raises((IntegrityError, StoreUnavailable)):
        store.insert_product_session(
            {
                "session_id": "invalid-project",
                "project": "other",
                "user_id": "u1",
                "refresh_hash": "a" * 64,
                "access_jti": "b" * 32,
                "access_exp": 1700000000,
                "family_id": "invalid-project",
                "refresh_exp": 1700000000,
            }
        )
    assert store.get_product_session("invalid-project") is None
