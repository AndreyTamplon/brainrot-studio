"""Offline checks for the same OIDC flow used in Docker."""

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from joserfc import jwt
from joserfc.jwk import RSAKey

from brainrot import auth, workspaces


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(auth.router)
    app.add_middleware(auth.SessionMiddleware)

    @app.get("/api/private")
    def workspace():
        return {"id": workspaces.require_user()}

    return TestClient(app, base_url=auth.STUDIO, follow_redirects=False)


@pytest.fixture(scope="module")
def signing_key():
    return RSAKey.generate_key(parameters={"kid": "test-key"})


def fake_keycloak(monkeypatch, login, key, *, claims=None, invalid_signature=False):
    """Issue a real signed ID token from a local stub, with no network or stored credentials."""

    def handler(request):
        if request.method == "POST":
            assert str(request.url) == auth.INTERNAL + auth.OIDC + "token"
            form = parse_qs(request.content.decode())
            assert form["redirect_uri"] == [auth.CALLBACK]
            assert form["code"] == ["fixture"]
            assert form["client_id"] == [auth.CLIENT_ID]
            digest = hashlib.sha256(form["code_verifier"][0].encode()).digest()
            assert login["code_challenge"] == [
                base64.urlsafe_b64encode(digest).decode().rstrip("=")
            ]
            now = int(time.time())
            payload = {
                "sub": "author-1",
                "iss": auth.ISSUER,
                "aud": auth.CLIENT_ID,
                "iat": now,
                "exp": now + 60,
                "nonce": login["nonce"][0],
                "name": "Автор",
                "email": "author@example.org",
                **(claims or {}),
            }
            signer = RSAKey.generate_key() if invalid_signature else key
            token = jwt.encode({"alg": "RS256", "kid": "test-key"}, payload, signer)
            return httpx.Response(200, json={"id_token": token})
        assert str(request.url) == auth.INTERNAL + auth.OIDC + "certs"
        return httpx.Response(200, json={"keys": [key.as_dict()]})

    client_class = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client_class(transport=httpx.MockTransport(handler), **kw),
    )


@pytest.mark.parametrize("route,endpoint", [("login", "auth"), ("register", "registrations")])
def test_login_logout(client, monkeypatch, signing_key, route, endpoint):
    assert client.get("/api/me").status_code == 401
    assert client.get("/media/media/example.mp4").status_code == 401
    response = client.get("/auth/" + route)
    assert response.status_code == 303
    redirect = response.headers["location"]
    assert redirect.startswith(auth.ISSUER + auth.OIDC + endpoint + "?")
    query = parse_qs(urlsplit(redirect).query)
    assert query["code_challenge_method"] == ["S256"]
    assert "code_verifier" not in query
    assert query["redirect_uri"] == [auth.CALLBACK]
    fake_keycloak(monkeypatch, query, signing_key)
    params = {"state": query["state"][0], "code": "fixture", "iss": auth.ISSUER}
    binding = client.cookies.get(auth.FLOW_COOKIE)
    callback = client.get("/auth/callback", params=params)
    assert callback.headers["location"] == "/"
    cookie = callback.headers.get_list("set-cookie")
    assert any(auth.SESSION_COOKIE in c and "HttpOnly" in c and "SameSite=lax" in c for c in cookie)
    assert not client.cookies.get(auth.FLOW_COOKIE)
    user = client.get("/api/me")
    assert user.json() == {
        "id": hashlib.sha256((auth.ISSUER + "\x00author-1").encode()).hexdigest(),
        "name": "Автор",
        "email": "author@example.org",
    }
    assert "no-store" in user.headers["cache-control"]
    assert client.get("/api/private").json()["id"] == user.json()["id"]
    assert workspaces.user_id() is None

    # An already used login state stays consumed even with the original browser cookie.
    client.cookies.set(auth.FLOW_COOKIE, binding, path="/auth")
    assert client.get("/auth/callback", params=params).headers["location"] == "/?auth_error=1"
    token = client.cookies.get(auth.SESSION_COOKIE)
    for headers in [{"origin": "http://localhost:9000"}, {"sec-fetch-site": "cross-site"}]:
        assert client.post("/auth/logout", headers=headers).status_code == 403
    assert client.get("/api/me").status_code == 200
    logout = client.post("/auth/logout", headers={"origin": auth.STUDIO})
    assert logout.json()["url"].startswith(auth.ISSUER + auth.OIDC + "logout?")
    assert "id_token" not in logout.json()["url"]
    assert client.get("/api/me").status_code == 401
    client.cookies.set(auth.SESSION_COOKIE, token)
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize(
    "claims",
    [
        {"iss": "https://other.example"},
        {"aud": "other-client"},
        {"azp": "other-client"},
        {"iat": 1},
        {"exp": 1},
        {"nonce": "invalid"},
        {"sub": ""},
        None,
    ],
)
def test_invalid_identity_is_rejected(client, monkeypatch, signing_key, claims):
    start = client.get("/auth/login")
    query = parse_qs(urlsplit(start.headers["location"]).query)
    fake_keycloak(monkeypatch, query, signing_key, claims=claims, invalid_signature=claims is None)
    response = client.get("/auth/callback", params={"state": query["state"][0], "code": "fixture"})
    assert response.headers["location"] == "/?auth_error=1"
    assert client.get("/api/me").status_code == 401


def test_state_bound_to_browser_and_time(client, monkeypatch):
    async def no_exchange(*args):
        pytest.fail("A failed state check must not attempt a code exchange")

    monkeypatch.setattr(auth, "_exchange", no_exchange)
    start = client.get("/auth/login")
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    params = {"state": state, "code": "fixture"}
    other = TestClient(client.app, follow_redirects=False)
    assert other.get("/auth/callback", params=params).headers["location"] == "/?auth_error=1"
    with auth._db() as db:
        db.execute("UPDATE logins SET expires=0")
    assert client.get("/auth/callback", params=params).headers["location"] == "/?auth_error=1"


def test_session_expiration(client):
    cookie = auth.issue_session({"id": "a" * 64, "name": "A", "email": "a@example.org"})
    client.cookies.set(auth.SESSION_COOKIE, cookie)
    assert client.get("/api/me").status_code == 200
    with auth._db() as db:
        db.execute("UPDATE sessions SET expires=0")
    assert client.get("/api/me").status_code == 401


def test_stale_tab_cannot_act_as_new_user(client):
    old_tab = {"X-Studio-User": "a" * 64}
    new_tab = {"X-Studio-User": "b" * 64}
    assert client.get("/api/private", headers=old_tab).status_code == 401
    token = auth.issue_session({"id": "b" * 64, "name": "B", "email": "b@example.org"})
    client.cookies.set(auth.SESSION_COOKIE, token)
    assert client.post("/api/private", headers=old_tab).status_code == 401
    assert client.post("/auth/logout", headers=old_tab).status_code == 401
    assert client.get("/api/private", headers=new_tab).status_code == 200
    assert client.post("/auth/logout", headers=new_tab).status_code == 200
    assert client.get("/api/private", headers=new_tab).status_code == 401
