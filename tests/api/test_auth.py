import re

from fastapi import status
from fastapi.testclient import TestClient

from src.schemas.user import TstAccount
from tests.api.common import TEST_ADMIN_ACCOUNT, TEST_USER_ACCOUNT

LOGIN_ROUTE = "/api/auth/token"
ME_ROUTE = "/api/users/me"
LOGOUT_ROUTE = "/api/auth/logout"


def test_login_with_non_existent_email(client: TestClient):
    response = client.post(
        LOGIN_ROUTE,
        data={
            "username": "non-existent@example.com",
            "password": "SomePassword1!"
        }
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED, f"{response.content}"


def test_login_with_wrong_password(client: TestClient):
    response = client.post(
        LOGIN_ROUTE,
        data={
            "username": TEST_USER_ACCOUNT.email,
            "password": "WrongPassword1!"
        }
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED, f"{response.content}"


def test_me_with_wrong_authorization(client: TestClient):
    response = client.get(
        ME_ROUTE,
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

    response = client.get(
        ME_ROUTE,
        headers={"Authorization": "Bearer " + 'wrong.access.token'}
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def login_with(cli: TestClient, data) -> str:
    response = cli.post(
        LOGIN_ROUTE,
        # FastAPI tutorial: "If you need to send Form Data instead of JSON, use the data parameter instead."
        data=data
    )
    assert response.status_code == status.HTTP_200_OK, f"{response.content}"

    json = response.json()
    assert json["token_type"] == "bearer"

    access_token = json["access_token"]
    # a well-formed JWT consists of three concatenated Base64url-encoded strings, separated by dots
    jwt_regex = re.compile(r'(^[\w-]*\.[\w-]*\.[\w-]*$)')
    assert jwt_regex.match(access_token)
    return access_token


def login(cli: TestClient, test_account: TstAccount = TEST_USER_ACCOUNT) -> str:
    return login_with(
        cli,
        {
            "username": test_account.email,
            "password": test_account.password,
            "scope": ""
        }
    )


def login_response(cli: TestClient, data):
    return cli.post(
        LOGIN_ROUTE,
        data=data
    )


def login_as_admin(cli: TestClient, scope: str = "users") -> str:
    return login_with(
        cli,
        {
            "username": TEST_ADMIN_ACCOUNT.email,
            "password": TEST_ADMIN_ACCOUNT.password,
            # note that on the client side, the parameter is called "scope",
            # rather than "scopes" on the server side,
            # and its format should be a string (consisting of words separated by spaces)
            # rather than a list of strings
            "scope": scope
        }
    )


def login_and_me(cli: TestClient, test_account: TstAccount = TEST_USER_ACCOUNT) -> tuple[str, str]:
    access_token = login(cli, test_account)
    response = cli.get(
        ME_ROUTE,
        headers={"Authorization": "Bearer " + access_token}
    )
    assert response.status_code == status.HTTP_200_OK, f"{response.content}"
    json = response.json()
    assert json["name"] == test_account.name
    assert json["email"] == test_account.email
    assert json["role"] == test_account.role
    assert json["id"]
    return access_token, json["id"]


def test_correct_login_and_me(client: TestClient):
    login_and_me(client)


def test_logout(client: TestClient):
    access_token = login(client)
    response = client.post(
        LOGOUT_ROUTE,
        headers={"Authorization": "Bearer " + access_token}
    )
    assert response.status_code == status.HTTP_200_OK
