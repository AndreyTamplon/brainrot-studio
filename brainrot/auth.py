"""Keycloak authorization code flow. The browser only keeps opaque session cookies."""

import base64
import hashlib
import logging
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from joserfc import jwt
from joserfc.errors import JoseError
from joserfc.jwk import KeySet
from starlette.datastructures import MutableHeaders

from . import config, workspaces

router = APIRouter()
logger = logging.getLogger(__name__)
STUDIO = os.getenv("STUDIO_URL", "http://localhost:8000").rstrip("/")
ISSUER = os.getenv("KEYCLOAK_ISSUER", "http://localhost:8080/realms/brainrot").rstrip("/")
INTERNAL = os.getenv("KEYCLOAK_INTERNAL_URL", ISSUER).rstrip("/")
CLIENT_ID = os.getenv("KEYCLOAK_CLIENT_ID", "brainrot-studio")
CALLBACK = STUDIO + "/auth/callback"
OIDC = "/protocol/openid-connect/"
SESSION_COOKIE = "brainrot_session"
FLOW_COOKIE = "brainrot_login"
SESSION_TTL = 8 * 3600
FLOW_TTL = 600
COOKIE = {"httponly": True, "secure": STUDIO.startswith("https://"), "samesite": "lax"}


@contextmanager
def _db():
    # Keep the login index outside every user's workspace and media tree.
    path = config.DATA / "sessions.sqlite"
    if not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS sessions (
            digest TEXT PRIMARY KEY, id TEXT, name TEXT, email TEXT, expires INTEGER)""")
        db.execute("""CREATE TABLE IF NOT EXISTS logins (
            digest TEXT PRIMARY KEY, nonce TEXT, verifier TEXT, expires INTEGER)""")
        with db:
            yield db
    finally:
        db.close()


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def issue_session(user: dict) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with _db() as db:
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        db.execute(
            "INSERT INTO sessions VALUES (?,?,?,?,?)",
            (_digest(token), user["id"], user["name"], user["email"], now + SESSION_TTL),
        )
    return token


def current_user(request: Request) -> dict | None:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    with _db() as db:
        row = db.execute(
            "SELECT id,name,email FROM sessions WHERE digest=? AND expires>?",
            (_digest(token), int(time.time())),
        ).fetchone()
    return dict(row) if row else None


def session_valid(request: Request) -> bool:
    """Check again while streaming. Logout also revokes connections in other tabs."""
    return current_user(request) is not None


def _revoke(request):
    if token := request.cookies.get(SESSION_COOKIE):
        with _db() as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (_digest(token),))


@router.get("/auth/login")
@router.get("/auth/register")
def start_login(request: Request):
    # A cookie set on 127.0.0.1 would be lost on the callback at localhost.
    register = request.url.path == "/auth/register"
    if request.url.hostname == "127.0.0.1" and urlsplit(STUDIO).hostname == "localhost":
        return RedirectResponse(STUDIO + request.url.path, status_code=303)
    state, nonce, binding = (secrets.token_urlsafe(32) for _ in range(3))
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    now = int(time.time())
    with _db() as db:
        db.execute("DELETE FROM logins WHERE expires <= ?", (now,))
        db.execute(
            "INSERT INTO logins VALUES (?,?,?,?)",
            (_digest(binding + ":" + state), nonce, verifier, now + FLOW_TTL),
        )
    query = urlencode(
        {
            "client_id": CLIENT_ID,
            "response_type": "code",
            "scope": "openid profile email",
            "redirect_uri": CALLBACK,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge.decode().rstrip("="),
            "code_challenge_method": "S256",
            "ui_locales": "ru",
        }
    )
    endpoint = "registrations" if register else "auth"
    response = RedirectResponse(ISSUER + OIDC + endpoint + "?" + query, status_code=303)
    response.set_cookie(FLOW_COOKIE, binding, max_age=FLOW_TTL, path="/auth", **COOKIE)
    return response


def _identity(id_token, jwks, nonce):
    keys = KeySet.import_key_set(
        {
            "keys": [
                key
                for key in jwks["keys"]
                if key.get("kty") == "RSA"
                and key.get("use", "sig") == "sig"
                and key.get("alg", "RS256") == "RS256"
            ]
        }
    )
    claims = jwt.decode(id_token, keys, algorithms=["RS256"]).claims
    jwt.JWTClaimsRegistry(
        iss={"essential": True, "value": ISSUER},
        sub={"essential": True},
        aud={"essential": True, "value": CLIENT_ID},
        exp={"essential": True},
        iat={"essential": True},
        nonce={"essential": True, "value": nonce},
    ).validate(claims)
    now = time.time()
    if (
        claims["nonce"] != nonce
        or claims["aud"] not in (CLIENT_ID, [CLIENT_ID])
        or claims.get("azp", CLIENT_ID) != CLIENT_ID
        or claims["exp"] <= now
        or claims["iat"] < now - FLOW_TTL
    ):
        raise ValueError("Invalid identity claims")
    email = claims.get("email", "")
    return {
        "id": _digest(ISSUER + "\x00" + claims["sub"]),
        "name": claims.get("name") or claims.get("preferred_username") or email or "Автор",
        "email": email,
    }


async def _exchange(code, login):
    # The issuer is always public. Only the server talks to the Docker hostname.
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        token = await client.post(
            INTERNAL + OIDC + "token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": CALLBACK,
                "client_id": CLIENT_ID,
                "code_verifier": login["verifier"],
            },
        )
        token.raise_for_status()
        certs = await client.get(INTERNAL + OIDC + "certs")
        certs.raise_for_status()
        return _identity(token.json()["id_token"], certs.json(), login["nonce"])


@router.get("/auth/callback")
async def callback(request: Request):
    query = request.query_params
    binding = request.cookies.get(FLOW_COOKIE, "")
    state = query.get("state", "")
    digest = _digest(binding + ":" + state)
    with _db() as db:
        login = db.execute(
            "DELETE FROM logins WHERE digest=? AND expires>? RETURNING nonce,verifier",
            (digest, int(time.time())),
        ).fetchone()
    failure = RedirectResponse("/?auth_error=1", status_code=303)
    if not login or not query.get("code") or query.get("iss", ISSUER) != ISSUER or "error" in query:
        return failure
    try:
        user = await _exchange(query["code"], login)
    except (httpx.HTTPError, JoseError, ValueError, TypeError, KeyError) as exc:
        # Never log authorization codes, tokens, response bodies or personally identifying data.
        logger.warning("Keycloak login failed (%s)", type(exc).__name__)
        return failure
    _revoke(request)
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie(FLOW_COOKIE, path="/auth", **COOKIE)
    response.set_cookie(SESSION_COOKIE, issue_session(user), max_age=SESSION_TTL, **COOKIE)
    return response


@router.post("/auth/logout")
def logout(request: Request):
    _revoke(request)
    # Use Keycloak's logout confirmation instead of putting an ID token in the URL.
    query = urlencode(
        {
            "client_id": CLIENT_ID,
            "post_logout_redirect_uri": STUDIO + "/",
            "ui_locales": "ru",
            "kc_locale": "ru",
        }
    )
    response = JSONResponse({"url": ISSUER + OIDC + "logout?" + query})
    response.delete_cookie(SESSION_COOKIE, **COOKIE)
    response.delete_cookie(FLOW_COOKIE, path="/auth", **COOKIE)
    return response


@router.get("/api/me")
def me(request: Request):
    return request.state.user


class SessionMiddleware:
    """Keep the workspace bound until a streaming or file response has finished."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        path = scope["path"]
        private = path.startswith(("/api/", "/media/")) and path != "/api/health"

        async def send_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "DENY"
                if private or path.startswith("/auth/"):
                    headers["Cache-Control"] = "private, no-store"
            await send(message)

        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if (origin is not None and origin != STUDIO) or request.headers.get(
                "sec-fetch-site"
            ) in {"cross-site", "same-site"}:
                response = JSONResponse({"detail": "Недопустимый источник запроса"}, 403)
                return await response(scope, receive, send_headers)
        # A stale tab must not write its draft to a different user's new session.
        # Only the session cookie grants access. The optional header can only deny it.
        expected = request.headers.get("x-studio-user")
        guard_logout = path == "/auth/logout" and expected is not None
        if not private and not guard_logout:
            return await self.app(scope, receive, send_headers)
        user = current_user(request)
        if not user or (expected is not None and expected != user["id"]):
            response = JSONResponse({"detail": "Требуется вход в студию"}, 401)
            return await response(scope, receive, send_headers)
        if guard_logout:
            return await self.app(scope, receive, send_headers)
        request.state.user = user
        workspaces.ensure(user["id"])
        with workspaces.scope(user["id"]):
            await self.app(scope, receive, send_headers)
