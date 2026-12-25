import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import src.api.datasets as datasets
from src.config.settings import settings
from src.crud.user import get_user_by_email
from src.main import create_app
from tests.api.common import TEST_USER_ACCOUNT

from .test_auth import login


@pytest.mark.parametrize("allowed, expected", [
    ("", True),
    ("a@example.org, User@Example.com", True),
    ("@example.com", True),
    ("a@example.org", False),
    ("@ample.com", False),
])
def test_compute_allowed_emails(monkeypatch: pytest.MonkeyPatch, allowed, expected):
    monkeypatch.setattr(settings, "COMPUTE_ALLOWED_EMAILS", allowed)
    assert settings.can_use_compute("user@example.com") is expected


def test_users_not_allowed_cannot_upload(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "COMPUTE_ALLOWED_EMAILS", "a@example.org")
    monkeypatch.setattr(datasets, "s3", None)
    headers = {"Authorization": "Bearer " + login(client)}
    for route in "multipart/init", "presign":
        response = client.post(f"/api/datasets/{route}", json={"filename": "a.zip"}, headers=headers)
        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert response.json()["id"] == "compute_not_allowed"


@pytest.mark.parametrize("scheme, port, expected", [
    ("https", 443, "https://example.org"),
    ("http", 8000, "http://example.org:8000"),
])
def test_frontend_url(monkeypatch: pytest.MonkeyPatch, scheme, port, expected):
    for key, value in ("SCHEME", scheme), ("HOST", "example.org"), ("PORT", port):
        monkeypatch.setattr(settings, f"FRONTEND_{key}", value)
    assert settings.get_frontend_url() == expected


def test_only_the_frontend_may_call_the_api_in_production(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "ENV", "PROD")
    client = TestClient(create_app())
    for origin, allowed in (settings.get_frontend_url(), True), ("https://example.net", False):
        response = client.get("/openapi.json", headers={"Origin": origin})
        assert ("access-control-allow-origin" in response.headers) is allowed


def test_password_login_of_oauth_account_is_rejected(client: TestClient, db_session: Session):
    user = get_user_by_email(db_session, TEST_USER_ACCOUNT.email)
    user.hashed_password = "__google_oauth__"
    db_session.commit()
    response = client.post("/api/auth/token", data={"username": user.email, "password": "x"})
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
