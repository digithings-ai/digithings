"""Project-scoped identity storage and the product audience boundary."""

import inspect
import os
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from digikey.crypto_keys import private_key_to_pem, public_key_to_pem
from digikey.product_contract import PRODUCT_AUDIENCE, PRODUCT_PRINCIPAL, product_issuer
from digikey.product_identity import (
    IdentityConflict,
    NotAMember,
    assert_member,
    attach_identity,
    list_user_ids,
    put_membership,
    put_user,
    user_for_subject,
)
from pydantic import ValidationError

pytestmark = pytest.mark.unit


@pytest.fixture()
def store(monkeypatch, tmp_path):
    from digikey.store.sqlalchemy_store import SqlAlchemyStore

    from digikey import db

    monkeypatch.setenv("DIGIKEY_DATABASE_URL", f"sqlite:///{tmp_path / 'identity.db'}")
    db._engine = None
    db._session_factory = None
    opened = SqlAlchemyStore()
    opened.init()
    yield opened
    db._engine.dispose()
    db._engine = None
    db._session_factory = None


def test_machine_and_license_audiences_stay():
    from digikey.jwt_issue import DEFAULT_AUDIENCE, LICENSE_AUDIENCE

    assert DEFAULT_AUDIENCE == "digi-ecosystem"
    assert LICENSE_AUDIENCE == "digichat-license"


@pytest.mark.parametrize(
    "issuer, expected",
    [
        (None, "http://127.0.0.1:8005"),
        ("", "http://127.0.0.1:8005"),
        ("https://issuer///", "https://issuer"),
    ],
)
def test_product_issuer(monkeypatch, issuer, expected):
    monkeypatch.delenv("DIGIKEY_ISSUER", raising=False)
    if issuer is not None:
        monkeypatch.setenv("DIGIKEY_ISSUER", issuer)
    assert product_issuer() == expected


def test_same_provider_subject_in_two_projects_stays_two_users(store):
    for project, user in [("core", "u-core"), ("twelve-x", "u-12x")]:
        put_user(store, project=project, user_id=user, email_verified=False)
        attach_identity(
            store, project=project, provider="google", provider_subject="sub-a", user_id=user
        )
    assert (
        user_for_subject(store, project="core", provider="google", provider_subject="sub-a")
        == "u-core"
    )
    assert (
        user_for_subject(store, project="twelve-x", provider="google", provider_subject="sub-a")
        == "u-12x"
    )


def test_duplicate_provider_subject_rejected(store):
    for user in ["u1", "u2"]:
        put_user(store, project="core", user_id=user, email_verified=True)
    attach_identity(store, project="core", provider="github", provider_subject="gh-1", user_id="u1")
    for user in ["u1", "u2"]:
        with pytest.raises(IdentityConflict):
            attach_identity(
                store, project="core", provider="github", provider_subject="gh-1", user_id=user
            )
    assert (
        user_for_subject(store, project="core", provider="github", provider_subject="gh-1") == "u1"
    )


def test_unverified_user_is_not_matched_to_another(store):
    for user, subject in [("u1", "subj-1"), ("u2", "subj-2")]:
        put_user(store, project="core", user_id=user, email_verified=False)
        attach_identity(
            store, project="core", provider="email", provider_subject=subject, user_id=user
        )
        assert (
            user_for_subject(store, project="core", provider="email", provider_subject=subject)
            == user
        )
    assert (
        user_for_subject(store, project="core", provider="email", provider_subject="missing")
        is None
    )
    assert (
        user_for_subject(store, project="core", provider="google", provider_subject="subj-1")
        is None
    )


def test_same_user_id_in_two_projects_stays_two_rows(store):
    put_user(store, project="core", user_id="same", email_verified=True)
    put_user(store, project="twelve-x", user_id="same", email_verified=False)
    assert list_user_ids(store, project="core") == ["same"]
    assert list_user_ids(store, project="twelve-x") == ["same"]


def test_cross_workspace_denied(store):
    put_user(store, project="core", user_id="u1", email_verified=True)
    put_membership(store, project="core", workspace_id="ws-a", user_id="u1", role="owner")
    assert_member(store, project="core", user_id="u1", workspace_id="ws-a")
    for project, workspace, user in [
        ("core", "ws-b", "u1"),
        ("twelve-x", "ws-a", "u1"),
        ("core", "ws-a", "u2"),
    ]:
        with pytest.raises(NotAMember):
            assert_member(store, project=project, user_id=user, workspace_id=workspace)


@pytest.mark.parametrize(
    "operation, kwargs",
    [
        (put_user, {"user_id": "u1", "email_verified": False}),
        (attach_identity, {"provider": "google", "provider_subject": "s", "user_id": "u1"}),
        (user_for_subject, {"provider": "google", "provider_subject": "s"}),
        (list_user_ids, {}),
        (put_membership, {"workspace_id": "ws", "user_id": "u1", "role": "owner"}),
        (assert_member, {"workspace_id": "ws", "user_id": "u1"}),
    ],
)
def test_unknown_project_rejected(store, operation, kwargs):
    with pytest.raises(ValueError):
        operation(store, project="other", **kwargs)


def test_grant_types_stay_machine_and_bff(monkeypatch):
    monkeypatch.setenv("DIGIKEY_PRIVATE_KEY_PEM", os.environ["_PYTEST_DIGIKEY_PRIVATE_PEM"])
    from digikey import server

    assert "product_session" not in inspect.getsource(server)
    for grant in ("api_key", "bff_session"):
        assert server.TokenRequest(grant_type=grant).grant_type == grant
    with pytest.raises(ValidationError):
        server.TokenRequest(grant_type="product_session")


def test_machine_audience_verifier_rejects_product_session(monkeypatch):
    from digikey.jwt_verify import JwtVerificationError, decode_token, decode_token_local
    from digikey.license_verify import LicenseVerificationError, verify_license_token

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key_to_pem(key)
    public_pem = public_key_to_pem(key.public_key())
    monkeypatch.setenv("DIGIKEY_AUDIENCE", "digi-ecosystem")
    monkeypatch.setenv("DIGIKEY_PUBLIC_KEY_PEM", public_pem)
    monkeypatch.delenv("DIGIKEY_JWKS_URL", raising=False)
    assert PRODUCT_AUDIENCE == "digikey-product"
    assert PRODUCT_PRINCIPAL == "product_session"
    token = jwt.encode(
        {
            "aud": PRODUCT_AUDIENCE,
            "iss": product_issuer(),
            "principal_kind": PRODUCT_PRINCIPAL,
            "sub": "u1",
            "exp": int(time.time()) + 300,
        },
        private_pem,
        algorithm="RS256",
    )
    with pytest.raises(JwtVerificationError):
        decode_token(token)
    with pytest.raises(JwtVerificationError):
        decode_token_local(token, private_pem)
    with pytest.raises(LicenseVerificationError) as exc:
        verify_license_token(token, public_key_pem=public_pem)
    assert exc.value.reason == "aud_mismatch"
