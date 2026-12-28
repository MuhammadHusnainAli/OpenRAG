"""FastAPI dependencies and cookie helpers.

``current_user`` is the single source of authenticated identity: it reads the
access token (httpOnly cookie, or ``Authorization: Bearer``) or a personal API key
(``Authorization: Bearer orag_…``), validates it, loads the user, and enforces
active + verified status. ``user_id`` is taken ONLY from here.
"""

from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core import broker, cache, token_cache
from app.core.db import DB
from app.core.security import API_KEY_PREFIX, decode_access_token, sha256_hex
from app.data.models import User
from app.data.repositories import api_keys as key_repo
from app.data.repositories import users as user_repo

_settings = get_settings()

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
REFRESH_PATH = "/api/auth"


#  cookie helpers 
def set_access_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        ACCESS_COOKIE,
        token,
        max_age=_settings.access_token_ttl_min * 60,
        httponly=True,
        secure=_settings.cookie_secure,
        samesite="lax",
        domain=_settings.cookie_domain,
        path="/",
    )


def set_refresh_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=_settings.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=_settings.cookie_secure,
        samesite="lax",
        domain=_settings.cookie_domain,
        path=REFRESH_PATH,
    )


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE, domain=_settings.cookie_domain, path="/")
    response.delete_cookie(REFRESH_COOKIE, domain=_settings.cookie_domain, path=REFRESH_PATH)


#  identity 
def _extract_token(request: Request) -> str | None:
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        return token
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return None


async def _user_id_from_api_key(db: AsyncSession, raw: str) -> str | None:
    key = await key_repo.get_active_by_hash(db, sha256_hex(raw))
    if key is None:
        return None
    await key_repo.touch(db, key)
    return str(key.user_id)


async def _user_id_from_jwt(db: AsyncSession, token: str) -> str | None:
    try:
        payload = decode_access_token(token)
    except jwt.PyJWTError:
        return None
    # Fast path: in-memory denylist kept coherent by RabbitMQ fan-out.
    # If the broker is degraded, fall back to the durable Postgres denylist.
    jti = payload["jti"]
    if token_cache.is_revoked(jti):
        return None
    if not broker.connected and await cache.is_access_jti_revoked(db, jti):
        return None
    return payload["sub"]


async def current_user(
    request: Request, db: AsyncSession = DB
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )

    token = _extract_token(request)
    if not token:
        raise credentials_error
    via_api_key = token.startswith(API_KEY_PREFIX)
    resolve = _user_id_from_api_key if via_api_key else _user_id_from_jwt
    user_id = await resolve(db, token)
    if user_id is None:
        raise credentials_error

    user = await user_repo.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise credentials_error

    if _settings.require_email_verification and not user.email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified. Please check your inbox.",
        )

    request.state.via_api_key = via_api_key
    return user


async def interactive_user(request: Request, user: User = Depends(current_user)) -> User:
    """A signed-in session, not an API key — for credential management, so a leaked
    key can't mint more keys or take over the account."""
    if request.state.via_api_key:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed with an API key.")
    return user
