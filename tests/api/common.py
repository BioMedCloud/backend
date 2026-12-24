import secrets

from fastapi import status
from fastapi.testclient import TestClient

from src.config.settings import settings
from src.database.mysql import AlgorithmType, Role
from src.schemas.user import TstAccount


def def_assert_get_items_empty(route: str):
    def assert_get_items_empty(cli: TestClient, access_token: str):
        response = cli.get(
            route,
            headers={"Authorization": "Bearer " + access_token},
        )
        assert response.status_code == status.HTTP_204_NO_CONTENT
        # response body will be empty, so don't call `response.json()`
    return assert_get_items_empty


def def_get_functions(route: str):
    def get_items_and_total(cli: TestClient, access_token: str, query_params: str = "") -> tuple[list, int]:
        response = cli.get(
            route + "?" + query_params,
            headers={"Authorization": "Bearer " + access_token},
        )
        if response.status_code == status.HTTP_204_NO_CONTENT:
            # just a convenient extrapolation to make diff easy, note that an actual 204 response has no body
            return [], 0
        assert response.status_code == status.HTTP_200_OK
        json = response.json()
        return json["data"], json["total"]

    def get_items_total(cli: TestClient, access_token: str, query_params: str = "") -> int:
        return get_items_and_total(cli, access_token, query_params)[1]
    return get_items_and_total, get_items_total


# use a random password if it's not specified, so that no usable password is stored in the code
TEST_PASSWORD = settings.TEST_ACCOUNT_PASSWORD or secrets.token_urlsafe(16)
TEST_ADMIN_ACCOUNT = TstAccount(name="Admin", email="admin@example.com", password=TEST_PASSWORD, role=Role.admin)
TEST_USER_ACCOUNT = TstAccount(name="User", email="user@example.com", password=TEST_PASSWORD)
TEST_USER_ACCOUNTS = [TEST_USER_ACCOUNT,
                      TstAccount(name="AnotherUser", email="another_user@example.com", password=TEST_PASSWORD)]
TEST_ACCOUNTS = [*TEST_USER_ACCOUNTS, TEST_ADMIN_ACCOUNT]
ALGORITHM_TYPES = [e.value for e in AlgorithmType]
