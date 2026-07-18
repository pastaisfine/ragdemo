from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass
from datetime import datetime

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth.verifier import JWTVerificationError, SupabaseJWTVerifier


@dataclass(frozen=True, slots=True)
class DispatcherPrincipal:
    subject: str
    roles: frozenset[str]
    expires_at: datetime


_bearer = HTTPBearer(auto_error=False)
_verifier: SupabaseJWTVerifier | None = None


def get_dispatcher_verifier() -> SupabaseJWTVerifier | None:
    global _verifier
    if _verifier is not None:
        return _verifier
    issuer = os.getenv("SUPABASE_JWT_ISSUER")
    if not issuer:
        supabase_url = os.getenv("SUPABASE_URL")
        if supabase_url:
            issuer = f"{supabase_url.rstrip('/')}/auth/v1"
    if not issuer:
        return None
    _verifier = SupabaseJWTVerifier(
        issuer=issuer,
        audience=os.getenv("SUPABASE_JWT_AUDIENCE", "authenticated"),
    )
    return _verifier


async def require_dispatcher(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    verifier: SupabaseJWTVerifier | None = Depends(get_dispatcher_verifier),
) -> DispatcherPrincipal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Dispatcher bearer token required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if verifier is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Dispatcher authentication is not configured.",
        )
    try:
        verified = await asyncio.to_thread(verifier.verify, credentials.credentials)
    except JWTVerificationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid dispatcher bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if "dispatcher" not in verified.roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dispatcher role required.",
        )
    return DispatcherPrincipal(verified.subject, verified.roles, verified.expires_at)
