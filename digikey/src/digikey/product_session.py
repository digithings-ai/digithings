"""Product-only RS256 sessions with single-use, hash-only refresh credentials."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import jwt
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey

from digikey.jwt_verify import JwtVerificationError
from digikey.models import TokenClaims
from digikey.product_contract import PRODUCT_AUDIENCE, PRODUCT_PRINCIPAL, product_issuer
from digikey.product_identity import _check_project
from digikey.store.protocol import DurableStore


class RefreshReplay(Exception):
    """A consumed refresh credential cannot issue another session."""


class UnknownSession(Exception):
    """The user or active session does not exist."""


@dataclass(frozen=True)
class ProductSession:
    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    session_id: str
    access_exp: int


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _prepare(
    private_key: RSAPrivateKey, *, kid: str, project: str, user_id: str, now: datetime
) -> tuple[ProductSession, dict[str, Any]]:
    iat = int(now.timestamp())
    exp = iat + 900
    jti = uuid.uuid4().hex
    token = jwt.encode(
        {
            "sub": user_id,
            "iss": product_issuer(),
            "aud": PRODUCT_AUDIENCE,
            "iat": iat,
            "exp": exp,
            "jti": jti,
            "principal_kind": PRODUCT_PRINCIPAL,
            "project": project,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": kid},
    )
    result = ProductSession(str(token), secrets.token_urlsafe(32), uuid.uuid4().hex, exp)
    return result, {
        "session_id": result.session_id,
        "project": project,
        "user_id": user_id,
        "refresh_hash": _hash(result.refresh_token),
        "access_jti": jti,
        "access_exp": exp,
    }


def _record_jti(store: DurableStore, row: dict[str, Any]) -> None:
    store.insert_jti(
        {
            "jti": row["access_jti"],
            "api_key_id": None,
            "subject": f"{row['project']}:{row['user_id']}",
            "exp": row["access_exp"],
        }
    )


def issue_product_session(
    store: DurableStore,
    private_key: RSAPrivateKey,
    *,
    kid: str,
    project: str,
    user_id: str,
    now: datetime | None = None,
) -> ProductSession:
    """Issue only for an existing user in this project."""
    _check_project(project)
    if store.get_product_user(project, user_id) is None:
        raise UnknownSession("unknown product user")
    result, row = _prepare(
        private_key,
        kid=kid,
        project=project,
        user_id=user_id,
        now=now or datetime.now(timezone.utc),
    )
    store.insert_product_session(row)
    _record_jti(store, row)
    return result


def refresh_product_session(
    store: DurableStore,
    private_key: RSAPrivateKey,
    *,
    kid: str,
    refresh_token: str,
    now: datetime | None = None,
) -> ProductSession:
    """Consume the old credential and insert its successor atomically."""
    old = store.find_product_session(_hash(refresh_token))
    if old is None or old["revoked_at"] is not None:
        raise UnknownSession("unknown or revoked product session")
    if old["used_at"] is not None:
        raise RefreshReplay("refresh credential already consumed")
    if store.get_product_user(old["project"], old["user_id"]) is None:
        raise UnknownSession("unknown product user")
    timestamp = now or datetime.now(timezone.utc)
    result, row = _prepare(
        private_key, kid=kid, project=old["project"], user_id=old["user_id"], now=timestamp
    )
    if not store.rotate_product_session(old["session_id"], row, timestamp):
        raise RefreshReplay("refresh credential no longer active")
    _record_jti(store, row)
    return result


def revoke_product_session(
    store: DurableStore,
    *,
    session_id: str,
    now: datetime | None = None,
) -> None:
    """Revoke this session and only its access JTI; decoding remains stateless."""
    row = store.get_product_session(session_id)
    if row is None:
        raise UnknownSession("unknown product session")
    timestamp = now or datetime.now(timezone.utc)
    store.set_product_session_revoked_at(session_id, timestamp)
    store.mark_jtis_revoked([row["access_jti"]], timestamp)


def decode_product_token(token: str, *, public_key: RSAPublicKey) -> TokenClaims:
    """Verify the product contract independently of the machine verifier."""
    try:
        payload = jwt.decode(
            token,
            public_key,
            algorithms=["RS256"],
            audience=PRODUCT_AUDIENCE,
            issuer=product_issuer(),
            options={
                "require": ["sub", "iss", "aud", "iat", "exp", "jti", "principal_kind", "project"],
                "strict_aud": True,
            },
        )
        if payload["principal_kind"] != PRODUCT_PRINCIPAL:
            raise JwtVerificationError("invalid product principal")
        _check_project(payload["project"])
        return TokenClaims(
            sub=payload["sub"],
            iss=payload["iss"],
            aud=payload["aud"],
            exp=payload["exp"],
            jti=payload["jti"],
            principal_kind=PRODUCT_PRINCIPAL,
            raw=payload,
        )
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise JwtVerificationError("invalid product token") from exc
