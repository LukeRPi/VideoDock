"""Autenticazione opzionale tramite variabile d'ambiente APP_PASSWORD e cookie firmato."""

from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse

from .config import get_settings

SESSION_COOKIE_NAME = "videodock_session"
SESSION_MAX_AGE_SECONDS = 14 * 24 * 3600  # 14 giorni

PUBLIC_PATHS = {
    "/api/health",
    "/api/auth/login",
    "/api/auth/logout",
    "/api/auth/status",
    "/login",
    "/static/css/style.css",
    "/favicon.ico",
}


def is_auth_enabled() -> bool:
    return bool(get_settings().app_password)


def _password_fingerprint(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()[:16]


def verify_password(candidate: str) -> bool:
    expected = get_settings().app_password
    if not expected:
        return True
    return hmac.compare_digest(candidate, expected)


def create_session_token() -> str:
    settings = get_settings()
    ts = str(int(time.time()))
    payload = f"{ts}:{_password_fingerprint(settings.app_password)}"
    sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{ts}.{sig}"


def verify_session_token(token: str | None) -> bool:
    settings = get_settings()
    if not settings.app_password:
        return True
    if not token or "." not in token:
        return False
    ts_str, provided_sig = token.split(".", 1)
    try:
        ts = int(ts_str)
    except ValueError:
        return False
    if time.time() - ts > SESSION_MAX_AGE_SECONDS:
        return False
    payload = f"{ts_str}:{_password_fingerprint(settings.app_password)}"
    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


async def auth_middleware(request: Request, call_next):
    if not is_auth_enabled():
        return await call_next(request)

    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith("/api/fonts/"):
        return await call_next(request)

    token = request.cookies.get(SESSION_COOKIE_NAME)
    if verify_session_token(token):
        return await call_next(request)

    if path.startswith("/api/"):
        return JSONResponse(
            status_code=401,
            content={"detail": "Accesso richiesto. Inserisci la password."},
        )
    return RedirectResponse(url="/login", status_code=303)
