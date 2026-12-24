from fastapi import status
from fastapi.testclient import TestClient
from jose import jwt

from src.database.mysql import Role
from tests.api.common import TEST_USER_ACCOUNTS, def_get_functions
from tests.api.test_configs import create_random_config, get_configs_total

from .test_auth import login, login_and_me, login_as_admin

USERS_ROUTE = "/api/users"


def test_non_existent_scopes(client: TestClient):
    access_token = login_as_admin(client, scope="A B C")
    # decoding without verification doesn't need the secret key, just like on jwt.io
    claims = jwt.get_unverified_claims(access_token)
    scopes: list[str] = claims["scopes"]
    assert scopes == []


def get_users_response(cli: TestClient, access_token: str, query_params: str = ""):
    response = cli.get(
        USERS_ROUTE + '?' + query_params,
        headers={"Authorization": "Bearer " + access_token},
    )
    return response


def get_users_and_total(cli: TestClient, access_token: str, query_params: str = "") -> tuple[list, int]:
    response = get_users_response(cli, access_token, query_params)
    assert response.status_code in [status.HTTP_200_OK, status.HTTP_204_NO_CONTENT], response.content
    if response.status_code == status.HTTP_204_NO_CONTENT:
        return [], 0
    json = response.json()
    return json["data"], json["total"]


def test_admin_scopes(client: TestClient):
    # test user, without enough scopes
    user_access_token = login(client)
    response = get_users_response(client, user_access_token)
    assert response.status_code == status.HTTP_403_FORBIDDEN

    # test admin, with enough scopes
    admin_access_token = login_as_admin(client)
    response = get_users_response(client, admin_access_token)
    assert response.status_code == status.HTTP_200_OK

    # test admin, but requesting fewer scopes than available
    admin_access_token = login_as_admin(client, scope="")
    response = get_users_response(client, admin_access_token)
    assert response.status_code == status.HTTP_403_FORBIDDEN


def test_get_users(client: TestClient):
    access_token = login_as_admin(client)
    users, total = get_users_and_total(client, access_token)
    assert len(users) == total
    assert total >= 2


def test_pagination(client: TestClient):
    access_token = login_as_admin(client)
    users, total = get_users_and_total(
        client, access_token, f"current=1&page_size=2")
    assert len(users) == 2
    assert total >= 2


def test_sort_filter_search(client: TestClient):
    access_token = login_as_admin(client)
    # use `.value` to get the value (a string in this case) of the enum
    users, total = get_users_and_total(
        client, access_token, f"sort=updated_at:ascend&name=Admin&email=admin@example.com&role[]={Role.admin.value}")
    assert len(users) == total == 1


ADMIN_CONFIGS_ROUTE = "/api/configs/all"
get_admin_configs_and_total, get_admin_configs_total = def_get_functions(ADMIN_CONFIGS_ROUTE)


def test_get_admin_configs(client: TestClient):
    login_and_me_results = [login_and_me(client, user) for user in TEST_USER_ACCOUNTS]
    USER_NAMES = [user.name for user in TEST_USER_ACCOUNTS]
    USER_ACCESS_TOKENS, USER_IDS = zip(*login_and_me_results)

    # Each user creates some configs.
    NUM_CONFIGS_FOR_EACH_USER = 2
    for access_token in USER_ACCESS_TOKENS:
        for i in range(NUM_CONFIGS_FOR_EACH_USER):
            create_random_config(client, access_token)
            assert get_configs_total(client, access_token) == i + 1

    # An admin gets all configs.
    admin_access_token = login_as_admin(client)
    configs, total = get_admin_configs_and_total(client, admin_access_token)
    assert total == len(TEST_USER_ACCOUNTS) * NUM_CONFIGS_FOR_EACH_USER

    # check owner info
    for config in configs:
        assert config["owner_id"] in USER_IDS
        assert config["owner_name"] in USER_NAMES
