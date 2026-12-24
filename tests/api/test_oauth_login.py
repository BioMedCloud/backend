"""
Google and GitHub logins with the requests to the providers replaced.
"""
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import src.api.routers.auth_github as auth_github
import src.api.routers.auth_google as auth_google
from src.config.settings import settings
from tests.api.common import TEST_USER_ACCOUNTS

from .test_auth import login

EMAIL = TEST_USER_ACCOUNTS[0].email
EXCHANGE_ROUTE = "/api/auth/oauth/token"


class StubSession:
    """Use the session of the test, but don't let the code under test close it."""

    def __init__(self, session: Session):
        self.session = session

    def __getattr__(self, name: str):
        return getattr(self.session, name)

    def close(self):
        pass


@pytest.fixture(autouse=True)
def providers(monkeypatch: pytest.MonkeyPatch, db_session: Session):
    async def google(code: str, redirect_uri: str):
        return {"email": EMAIL, "email_verified": code != "unverified"}

    async def github(code: str, redirect_uri: str):
        return {"resolved_email": EMAIL}

    for module, prefix in (auth_google, "GOOGLE"), (auth_github, "GITHUB"):
        monkeypatch.setattr(module, "SessionLocal", lambda: StubSession(db_session))
        for name in "CLIENT_ID", "CLIENT_SECRET", "REDIRECT_URI":
            monkeypatch.setenv(f"{prefix}_{name}", "x")
    monkeypatch.setattr(auth_google, "_fetch_google_userinfo", google)
    monkeypatch.setattr(auth_github, "_fetch_github_profile_and_email", github)
    monkeypatch.setenv("FRONTEND_REDIRECT_URL", "http://localhost:8000/user/login?a=b")


def start(client: TestClient, provider: str) -> str:
    response = client.get(f"/api/auth/{provider}/login", follow_redirects=False)
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie
    return parse_qs(urlsplit(response.headers["location"]).query)["state"][0]


def callback(client: TestClient, provider: str, **params: str) -> str:
    response = client.get(f"/api/auth/{provider}/callback", params=params, follow_redirects=False)
    assert response.is_redirect
    return response.headers["location"]


@pytest.mark.parametrize("provider", ["google", "github"])
def test_oauth_login(client: TestClient, provider: str):
    location = callback(client, provider, code="c", state=start(client, provider))
    # nothing secret in the URL
    assert location == "http://localhost:8000/user/login?a=b&oauth=success"

    ticket = client.cookies["oauth_ticket"]
    response = client.post(EXCHANGE_ROUTE)
    assert response.status_code == status.HTTP_200_OK
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    assert client.get("/api/users/me", headers=headers).json()["email"] == EMAIL

    # the ticket works only once
    response = client.post(EXCHANGE_ROUTE, headers={"Cookie": f"oauth_ticket={ticket}"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.parametrize("provider", ["google", "github"])
def test_oauth_rejects_wrong_state(client: TestClient, provider: str):
    error = "http://localhost:8000/user/login?a=b&oauth=error"
    # opened from a prepared link: this browser didn't start the login
    assert callback(client, provider, code="c", state="s") == error
    start(client, provider)
    assert callback(client, provider, code="c", state="s") == error
    start(client, provider)
    assert callback(client, provider, code="c") == error
    # a state can't be used again
    state = start(client, provider)
    assert callback(client, provider, code="c", state=state).endswith("oauth=success")
    assert callback(client, provider, code="c", state=state) == error


def test_oauth_cancelled_or_unverified(client: TestClient):
    assert callback(client, "google", error="access_denied", state=start(client, "google")).endswith("oauth=error")
    assert callback(client, "google", code="unverified", state=start(client, "google")).endswith("oauth=error")
    assert client.post(EXCHANGE_ROUTE).status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.parametrize("env, cookie_secure, expected", [
    ("DEV", None, False), ("PROD", None, True), ("PROD", False, False), ("DEV", True, True),
])
def test_cookie_secure(client: TestClient, monkeypatch: pytest.MonkeyPatch, env, cookie_secure, expected):
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "COOKIE_SECURE", cookie_secure)
    account = TEST_USER_ACCOUNTS[0]
    response = client.post("/api/auth/token", data={"username": account.email, "password": account.password})
    assert ("Secure" in response.headers["set-cookie"]) is expected
    response = client.get("/api/auth/google/login", follow_redirects=False)
    assert ("Secure" in response.headers["set-cookie"]) is expected


def test_endpoints_require_token_in_header_or_cookie(client: TestClient):
    token = login(client, TEST_USER_ACCOUNTS[0])
    client.cookies.clear()
    body = {"drive": "dropbox", "url": "https://www.dropbox.com/s/x"}
    response = client.post("/api/files/resolve-cloud-items", json=body)
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    # a token in the URL is not accepted
    response = client.post("/api/datasets/presign", params={"token": token}, json={"filename": "a.zip"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
