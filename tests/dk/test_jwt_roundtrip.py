"""JWT issue/decode roundtrip (RS256)."""

import pytest

pytestmark = pytest.mark.unit

jwt = pytest.importorskip("jwt")


@pytest.fixture()
def key_setup(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from digikey.crypto_keys import private_key_to_pem, public_key_to_pem

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_pem = private_key_to_pem(key)
    pub_pem = public_key_to_pem(key.public_key())
    monkeypatch.setenv("DIGIKEY_ISSUER", "http://test-digikey")
    monkeypatch.setenv("DIGIKEY_AUDIENCE", "digi-ecosystem")
    return priv_pem, pub_pem


def test_issue_and_decode(key_setup, monkeypatch):
    from digikey.jwt_issue import issue_access_token
    from digikey.jwt_verify import decode_token

    priv_pem, pub_pem = key_setup
    monkeypatch.setenv("DIGIKEY_PUBLIC_KEY_PEM", pub_pem)
    from cryptography.hazmat.primitives import serialization

    priv = serialization.load_pem_private_key(priv_pem.encode(), password=None)

    token, jti = issue_access_token(
        priv,
        kid="t1",
        sub="key:x",
        tenant_slug="acme",
        scopes=["digigraph:chat"],
        key_pub="dgk_prefix",
    )
    assert jti
    claims = decode_token(token)
    assert claims.tenant_slug == "acme"
    assert "digigraph:chat" in claims.scopes
    assert claims.key_pub == "dgk_prefix"


def test_decode_allows_a_few_seconds_of_future_iat_and_rejects_thirty(key_setup, monkeypatch):
    """A just-issued token whose iat is slightly ahead of the verifier clock must
    verify. Thirty seconds ahead, and a token expired thirty seconds ago, must not.
    """
    from datetime import timedelta

    import digikey.jwt_issue as issue_mod
    from cryptography.hazmat.primitives import serialization
    from digikey.jwt_issue import issue_access_token
    from digikey.jwt_verify import JwtVerificationError, decode_token

    priv_pem, pub_pem = key_setup
    monkeypatch.setenv("DIGIKEY_PUBLIC_KEY_PEM", pub_pem)
    monkeypatch.delenv("DIGIKEY_JWKS_URL", raising=False)
    priv = serialization.load_pem_private_key(priv_pem.encode(), password=None)
    real_datetime = issue_mod.datetime

    def _issue_ahead(seconds: int) -> str:
        class _Clock(real_datetime):
            @classmethod
            def now(cls, tz=None):  # type: ignore[no-untyped-def]
                return real_datetime.now(tz) + timedelta(seconds=seconds)

        monkeypatch.setattr(issue_mod, "datetime", _Clock)
        token, _jti = issue_access_token(
            priv,
            kid="t1",
            sub="key:x",
            tenant_slug="acme",
            scopes=["digigraph:chat"],
        )
        monkeypatch.setattr(issue_mod, "datetime", real_datetime)
        return token

    assert decode_token(_issue_ahead(2)).tenant_slug == "acme"
    with pytest.raises(JwtVerificationError):
        decode_token(_issue_ahead(30))
    expired, _jti = issue_access_token(
        priv,
        kid="t1",
        sub="key:x",
        tenant_slug="acme",
        scopes=["digigraph:chat"],
        ttl_sec=-30,
    )
    with pytest.raises(JwtVerificationError):
        decode_token(expired)
