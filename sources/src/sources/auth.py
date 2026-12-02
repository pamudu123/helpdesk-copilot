"""Bearer-token verification (HS256, aud=authenticated) and the ASGI auth middleware."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass

import jwt
from starlette.types import ASGIApp, Receive, Scope, Send

# Paths that do not need a user token. /admin/* (demo controls) uses X-Admin-Token instead.
PUBLIC_PATHS = {"/health", "/admin/state"}
PUBLIC_PREFIXES = ("/admin/",)


class Unauthorized(Exception):
    pass


@dataclass(frozen=True)
class User:
    sub: str
    email: str | None

    def claims_json(self) -> str:
        # Only the claims RLS needs; built with json.dumps and passed as a bind parameter.
        return json.dumps({"sub": self.sub, "role": "authenticated"})


def verify_token(token: str, secret: str) -> User:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=["HS256"],
            audience="authenticated",
            options={"require": ["sub", "exp", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise Unauthorized(f"invalid token ({type(exc).__name__})") from None
    if claims.get("role") not in (None, "authenticated"):
        raise Unauthorized("invalid token (role)")
    try:
        sub = str(uuid.UUID(str(claims["sub"])))
    except ValueError:
        raise Unauthorized("invalid token (sub)") from None
    return User(sub=sub, email=claims.get("email"))


def bearer_from_header(value: str | None) -> str:
    if not value:
        raise Unauthorized("missing bearer token")
    scheme, _, token = value.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise Unauthorized("missing bearer token")
    return token.strip()


def user_from_authorization(value: str | None, secret: str) -> User:
    return verify_token(bearer_from_header(value), secret)


class BearerAuthMiddleware:
    """Rejects every HTTP request without a valid user token, except PUBLIC_PATHS.

    The verified user is stored in scope["state"]["user"]. MCP tool handlers additionally
    re-verify the Authorization header of the HTTP request that carried the tool call
    (see runtime.current_user), so a token is bound to each individual call.
    """

    def __init__(self, app: ASGIApp, secret: str) -> None:
        self.app = app
        self.secret = secret

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "").rstrip("/") if scope["type"] == "http" else ""
        if scope["type"] != "http" or path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES):
            await self.app(scope, receive, send)
            return
        header = None
        for k, v in scope.get("headers", []):
            if k == b"authorization":
                header = v.decode("latin-1")
                break
        try:
            user = user_from_authorization(header, self.secret)
        except Unauthorized as exc:
            body = json.dumps({"error": {"code": "unauthorized", "message": str(exc)}}).encode()
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json"),
                            (b"www-authenticate", b'Bearer realm="sources"'),
                            (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return
        scope.setdefault("state", {})["user"] = user
        await self.app(scope, receive, send)
