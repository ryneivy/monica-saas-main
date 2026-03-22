"""JWT authentication and middleware for Monica SaaS."""
from __future__ import annotations

import time
from http.cookies import SimpleCookie

import jwt as pyjwt
from fastapi import Request, WebSocket, HTTPException
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware

TOKEN_EXPIRY = 30 * 24 * 3600  # 30 days
ADMIN_EXPIRY = 24 * 3600  # 1 day

PUBLIC_PATHS = {"/api/auth/login", "/api/auth/logout", "/api/notifications"}
PUBLIC_PREFIXES = ("/static/",)


def create_token(user_id: str, secret: str) -> str:
    return pyjwt.encode(
        {"user_id": user_id, "exp": time.time() + TOKEN_EXPIRY},
        secret, algorithm="HS256",
    )

def decode_token(token: str, secret: str) -> dict | None:
    try:
        return pyjwt.decode(token, secret, algorithms=["HS256"])
    except (pyjwt.ExpiredSignatureError, pyjwt.InvalidTokenError):
        return None

def create_admin_token(secret: str) -> str:
    return pyjwt.encode(
        {"is_admin": True, "exp": time.time() + ADMIN_EXPIRY},
        secret, algorithm="HS256",
    )

def decode_admin_token(token: str, secret: str) -> dict | None:
    try:
        payload = pyjwt.decode(token, secret, algorithms=["HS256"])
        if payload.get("is_admin"):
            return payload
        return None
    except (pyjwt.ExpiredSignatureError, pyjwt.InvalidTokenError):
        return None


class AuthMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, secret: str, admin_prefix: str = "/admin"):
        super().__init__(app)
        self.secret = secret
        self.admin_prefix = admin_prefix

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in PUBLIC_PATHS or any(path.startswith(p) for p in PUBLIC_PREFIXES) or path.startswith(self.admin_prefix):
            return await call_next(request)
        token = request.cookies.get("monica_token")
        if not token:
            if path.startswith("/api/") or path.startswith("/ws/"):
                return JSONResponse({"error": "未登录"}, status_code=401)
            return await call_next(request)
        payload = decode_token(token, self.secret)
        if not payload:
            if path.startswith("/api/") or path.startswith("/ws/"):
                return JSONResponse({"error": "登录已过期"}, status_code=401)
            return await call_next(request)
        request.state.user_id = payload["user_id"]
        return await call_next(request)


def get_user_id_from_ws(websocket: WebSocket, secret: str) -> str | None:
    token = websocket.cookies.get("monica_token")
    if not token:
        return None
    payload = decode_token(token, secret)
    return payload["user_id"] if payload else None
