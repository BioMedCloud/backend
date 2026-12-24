from itertools import pairwise

from fastapi import status
from fastapi.testclient import TestClient

from src.api.security import create_reset_password_token

from .test_auth import TEST_USER_ACCOUNT, login, login_response

LOGIN_ROUTE = "/api/auth/token"
FORGOT_PASSWORD_ROUTE = "/api/auth/forgot-password"
RESET_PASSWORD_ROUTE = "/api/auth/reset-password"
CHANGE_PASSWORD_ROUTE = "/api/users/me/password"


def test_forgot_password_with_non_existent_email(client: TestClient):
    response = client.post(
        FORGOT_PASSWORD_ROUTE,
        json={"email": "non-existent@example.com"},
    )
    assert response.status_code == status.HTTP_202_ACCEPTED, f"{response.content}"


def test_reset_password_with_wrong_token(client: TestClient):
    response = client.post(
        RESET_PASSWORD_ROUTE,
        json={
            "password": "SomePassword1!",
            "token": "wrong.reset.token"
        }
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_correct_reset_password(client: TestClient):
    login(client, TEST_USER_ACCOUNT)
    # cheat using internal function
    token = create_reset_password_token(TEST_USER_ACCOUNT.email)
    response = client.post(
        RESET_PASSWORD_ROUTE,
        json={
            "password": "NewPassword1!",
            "token": token
        }
    )
    assert response.status_code == status.HTTP_200_OK

    response = login_response(client, data={
        "username": TEST_USER_ACCOUNT.email,
        "password": TEST_USER_ACCOUNT.password
    })
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

    response = login_response(client, data={
        "username": TEST_USER_ACCOUNT.email,
        "password": "NewPassword1!"
    })
    assert response.status_code == status.HTTP_200_OK


def test_wrong_change_password(client: TestClient):
    access_token = login(client)
    response = client.put(
        CHANGE_PASSWORD_ROUTE,
        # missing authorization header
        json={
            "old_password": "SomePassword1!",
            "new_password": "NewPassword1!",
        }
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED

    response = client.put(
        CHANGE_PASSWORD_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        json={
            "old_password": "WrongOldPassword1!",
            "new_password": "NewPassword1!",
        }
    )
    assert response.status_code == status.HTTP_401_UNAUTHORIZED


def test_change_password(client: TestClient):
    # access token remains valid even after a password change
    access_token = login(client, TEST_USER_ACCOUNT)
    PASSWORDS = [TEST_USER_ACCOUNT.password, "NewPassword1!", "NewPassword2!"]
    # change password multiple times
    for old_password, new_passord in pairwise(PASSWORDS):
        response = client.put(
            CHANGE_PASSWORD_ROUTE,
            headers={"Authorization": "Bearer " + access_token},
            json={
                "old_password": old_password,
                "new_password": new_passord,
            }
        )
        assert response.status_code == status.HTTP_200_OK

        response = login_response(client, data={
            "username": TEST_USER_ACCOUNT.email,
            "password": old_password
        })
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

        response = login_response(client, data={
            "username": TEST_USER_ACCOUNT.email,
            "password": new_passord
        })
        assert response.status_code == status.HTTP_200_OK
