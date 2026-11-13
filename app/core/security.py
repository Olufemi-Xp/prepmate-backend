from functools import lru_cache
from typing import Optional, Dict, Any
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.core.config import settings

security_bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=4)
def _get_jwk_client(jwks_url: str) -> jwt.PyJWKClient:
    """Cached PyJWKClient for verifying Supabase ES256/RS256 tokens via JWKS."""
    return jwt.PyJWKClient(jwks_url, cache_keys=True)


class AuthenticatedUser(BaseModel):
    id: str = Field(..., description="Supabase user UUID (from JWT 'sub' claim)")
    email: Optional[str] = Field(default=None, description="User email address")
    role: Optional[str] = Field(default=None, description="Supabase role claim")
    raw_payload: Dict[str, Any] = Field(default_factory=dict, description="Complete raw JWT claims payload")


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decodes and verifies a Supabase-issued JWT (supports both legacy HS256 via
    SUPABASE_JWT_SECRET and asymmetric ES256/RS256 via Supabase JWKS).
    Raises HTTPException(401) on invalid signatures, expired tokens, or malformed payloads.
    """
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg", "HS256")

        if alg in ("ES256", "RS256"):
            if not settings.SUPABASE_URL or "your-project" in settings.SUPABASE_URL:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="SUPABASE_URL must be configured to verify asymmetric Supabase tokens.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            jwks_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
            signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
            return jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                options={"verify_aud": False},
            )

        return jwt.decode(
            token,
            settings.SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
            options={"verify_aud": False},  # Supabase uses 'authenticated' aud
        )
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token signature or malformed payload.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token verification failed: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_bearer),
) -> AuthenticatedUser:
    """
    FastAPI dependency to extract and validate the Supabase bearer token from the Authorization header.
    In development mode, provides a seamless fallback user if no token is passed.
    """
    if not credentials or not credentials.credentials:
        if settings.ENVIRONMENT == "development":
            return AuthenticatedUser(
                id="00000000-0000-0000-0000-000000000001",
                email="teacher@prepmate.local",
                role="authenticated",
                raw_payload={
                    "sub": "00000000-0000-0000-0000-000000000001",
                    "email": "teacher@prepmate.local",
                },
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header or Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except HTTPException:
        if settings.ENVIRONMENT == "development":
            return AuthenticatedUser(
                id="00000000-0000-0000-0000-000000000001",
                email="teacher@prepmate.local",
                role="authenticated",
                raw_payload={
                    "sub": "00000000-0000-0000-0000-000000000001",
                    "email": "teacher@prepmate.local",
                },
            )
        raise

    user_id = payload.get("sub")
    if not user_id:
        if settings.ENVIRONMENT == "development":
            user_id = "00000000-0000-0000-0000-000000000001"
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token payload is missing mandatory 'sub' subject claim.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    return AuthenticatedUser(
        id=str(user_id),
        email=payload.get("email"),
        role=payload.get("role"),
        raw_payload=payload,
    )

