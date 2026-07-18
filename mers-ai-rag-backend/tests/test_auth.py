from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from auth.verifier import JWTVerificationError, SupabaseJWTVerifier


def _key_pair():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def _claims(**changes):
    claims = {
        "sub": "dispatcher-user",
        "iss": "https://test.supabase.co/auth/v1",
        "aud": "authenticated",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        "app_metadata": {"roles": ["dispatcher"]},
    }
    claims.update(changes)
    return claims


def test_supabase_verifier_validates_signature_and_reads_app_metadata_roles(monkeypatch):
    private, public = _key_pair()

    class FakeJWKClient:
        def __init__(self, url):
            assert url == "https://test.supabase.co/auth/v1/.well-known/jwks.json"

        def get_signing_key_from_jwt(self, token):
            assert token
            return SimpleNamespace(key=public)

    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKClient)
    token = jwt.encode(_claims(), private, algorithm="RS256")
    verified = SupabaseJWTVerifier(
        issuer="https://test.supabase.co/auth/v1"
    ).verify(token)
    assert verified.subject == "dispatcher-user"
    assert verified.roles == frozenset({"dispatcher"})
    assert verified.expires_at.tzinfo is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://wrong.supabase.co/auth/v1"},
        {"aud": "wrong-audience"},
        {"exp": datetime.now(UTC) - timedelta(seconds=1)},
    ],
)
def test_supabase_verifier_rejects_wrong_issuer_audience_and_expiry(
    monkeypatch, changes
):
    private, public = _key_pair()

    class FakeJWKClient:
        def __init__(self, url):
            pass

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=public)

    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKClient)
    token = jwt.encode(_claims(**changes), private, algorithm="RS256")
    with pytest.raises(JWTVerificationError):
        SupabaseJWTVerifier(issuer="https://test.supabase.co/auth/v1").verify(token)


def test_supabase_verifier_rejects_invalid_signature(monkeypatch):
    signing_private, _ = _key_pair()
    _, unrelated_public = _key_pair()

    class FakeJWKClient:
        def __init__(self, url):
            pass

        def get_signing_key_from_jwt(self, token):
            return SimpleNamespace(key=unrelated_public)

    monkeypatch.setattr(jwt, "PyJWKClient", FakeJWKClient)
    token = jwt.encode(_claims(), signing_private, algorithm="RS256")
    with pytest.raises(JWTVerificationError):
        SupabaseJWTVerifier(issuer="https://test.supabase.co/auth/v1").verify(token)
