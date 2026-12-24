"""
Regression tests for file ownership, upload directories, GitHub emails and test accounts.
"""
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import src.api.datasets as datasets
import src.main as main
from src.api.routers.auth_github import _pick_verified_email
from src.config.settings import settings
from src.crud.user import create_user_info, get_user_by_email
from src.database.mysql import Drive, File, Role
from tests.api.common import TEST_USER_ACCOUNTS

from .test_auth import login
from .test_files import FILES_ROUTE


def add_file(db: Session, email: str) -> str:
    owner = get_user_by_email(db, email)
    file = File(owner_id=owner.id, name="a.zip", url="https://example.com/a.zip", drive=Drive.dropbox, size=1)
    db.add(file)
    db.commit()
    return file.id


def file_exists(db: Session, id: str) -> bool:
    return db.query(File).filter(File.id == id).count() == 1


def test_delete_files_checks_ownership(client: TestClient, db_session: Session):
    user, another_user = TEST_USER_ACCOUNTS
    own, own_2 = add_file(db_session, user.email), add_file(db_session, user.email)
    others = add_file(db_session, another_user.email)
    headers = {"Authorization": "Bearer " + login(client, user)}

    response = client.delete(f"{FILES_ROUTE}/{others}", headers=headers)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    # nothing is deleted if any of the files is not owned
    response = client.delete(FILES_ROUTE, params={"id": [own, others]}, headers=headers)
    assert response.status_code == status.HTTP_403_FORBIDDEN
    assert file_exists(db_session, others) and file_exists(db_session, own)

    assert client.delete(f"{FILES_ROUTE}/{own}", headers=headers).status_code == status.HTTP_204_NO_CONTENT
    response = client.delete(FILES_ROUTE, params={"id": [own_2]}, headers=headers)
    assert response.status_code == status.HTTP_204_NO_CONTENT
    assert not file_exists(db_session, own) and not file_exists(db_session, own_2)


def test_users_with_same_name_have_different_upload_dirs(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    users = [create_user_info(db_session, "Same Name", f"same{i}@example.com", "pw", Role.user) for i in range(2)]
    ids = {u.email: u.id for u in users}
    monkeypatch.setattr(datasets, "SessionLocal", lambda: db_session)
    prefixes = {datasets._user_prefix(email) for email in ids}
    base = datasets.PREFIX.rstrip("/")
    assert prefixes == {f"{base}/{id}/" for id in ids.values()}


@pytest.mark.parametrize("profile_email, emails, expected", [
    (None, [{"email": "a@x.com", "primary": True, "verified": False}], None),
    ("a@x.com", [{"email": "a@x.com", "primary": True, "verified": False}], None),
    ("a@x.com", [], None),
    (None, {"message": "error"}, None),
    (None, [{"email": "a@x.com", "primary": False, "verified": False},
            {"email": "b@x.com", "primary": False, "verified": True},
            {"email": "c@x.com", "primary": True, "verified": True}], "c@x.com"),
    ("b@x.com", [{"email": "b@x.com", "primary": False, "verified": True},
                 {"email": "c@x.com", "primary": True, "verified": True}], "b@x.com"),
])
def test_pick_verified_email(profile_email, emails, expected):
    assert _pick_verified_email(profile_email, emails) == expected


@pytest.mark.parametrize("env, password, expected", [
    ("PROD", "SomePassword1!", False),
    ("DEV", None, False),
    ("DEV", "SomePassword1!", True),
])
def test_test_accounts_only_in_development(monkeypatch: pytest.MonkeyPatch, env, password, expected):
    calls = []
    monkeypatch.setattr(settings, "ENV", env)
    monkeypatch.setattr(settings, "TEST_ACCOUNT_PASSWORD", password)
    monkeypatch.setattr(main, "create_test_accounts", lambda db, accounts: calls.append(accounts))
    with TestClient(main.create_app()):
        pass
    assert bool(calls) == expected
