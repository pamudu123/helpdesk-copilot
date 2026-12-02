"""Bearer JWT verification (HS256, JWT_SECRET, aud "authenticated")."""
from __future__ import annotations

import jwt
from fastapi import HTTPException, Request

from .context import RequestUser


class AuthError(Exception):
    pass


def verify_token(token: str, secret: str) -> RequestUser:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={"require": ["sub", "exp", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise AuthError(type(exc).__name__) from None
    if claims.get("role", "authenticated") != "authenticated":
        raise AuthError("bad role")
    sub = claims.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthError("bad sub")
    return RequestUser(sub=sub, email=claims.get("email"))


def bearer_from_request(request: Request) -> str:
    header = request.headers.get("authorization") or ""
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(status_code=401, detail="missing bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    return token.strip()


def authenticate(request: Request, secret: str) -> tuple[str, RequestUser]:
    token = bearer_from_request(request)
    try:
        user = verify_token(token, secret)
    except AuthError:
        raise HTTPException(status_code=401, detail="invalid token",
                            headers={"WWW-Authenticate": "Bearer"}) from None
    return token, user
