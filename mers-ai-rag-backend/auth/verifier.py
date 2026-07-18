from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Mapping


class JWTVerificationError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class VerifiedJWT:
    subject: str
    roles: frozenset[str]
    expires_at: datetime
    claims: Mapping[str, Any]


class SupabaseJWTVerifier:
    """Verify Supabase access tokens against the project's published JWKS."""

    def __init__(self, *, issuer: str, audience: str = "authenticated") -> None:
        issuer = issuer.rstrip("/")
        if not issuer:
            raise ValueError("Supabase JWT issuer is required")
        self._issuer = issuer
        self._audience = audience
        self._jwks_url = f"{issuer}/.well-known/jwks.json"
        self._jwks_client: Any = None

    def verify(self, token: str) -> VerifiedJWT:
        try:
            import jwt

            if self._jwks_client is None:
                self._jwks_client = jwt.PyJWKClient(self._jwks_url)
            signing_key = self._jwks_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256"],
                audience=self._audience,
                issuer=self._issuer,
                options={"require": ["sub", "iss", "aud", "exp"]},
            )
        except Exception as exc:
            raise JWTVerificationError("Invalid dispatcher access token") from exc

        metadata = claims.get("app_metadata")
        raw_roles = metadata.get("roles", []) if isinstance(metadata, dict) else []
        if isinstance(raw_roles, str):
            raw_roles = [raw_roles]
        roles = frozenset(str(role) for role in raw_roles if isinstance(role, str))
        raw_expiry = claims["exp"]
        if isinstance(raw_expiry, datetime):
            expires_at = raw_expiry.astimezone(UTC)
        else:
            expires_at = datetime.fromtimestamp(float(raw_expiry), tz=UTC)
        return VerifiedJWT(
            subject=str(claims["sub"]),
            roles=roles,
            expires_at=expires_at,
            claims=claims,
        )
