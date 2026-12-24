import time

import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.crud.user import get_user_by_email
from src.database.mysql import Drive, File
from src.utils.lambda_client import LambdaClient
from tests.api.common import (ALGORITHM_TYPES, TEST_USER_ACCOUNT,
                              def_assert_get_items_empty, def_get_functions)

from .test_auth import login
from .test_configs import (assert_equal_with_float_tolerance,
                           create_random_config)
from .test_files import create_file_with_correct_url

TASKS_ROUTE = "/api/tasks"


def add_file(db: Session) -> str:
    """Add a file of the test user directly to the database, so that no cloud drive is needed."""
    owner = get_user_by_email(db, TEST_USER_ACCOUNT.email)
    file = File(owner_id=owner.id, name="a.zip", url="https://example.com/a.zip", drive=Drive.dropbox, size=1)
    db.add(file)
    db.commit()
    return file.id


def create_task_response(cli: TestClient, access_token: str, task_fields):
    return cli.post(
        TASKS_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        json=task_fields
    )


def create_task(cli: TestClient, access_token: str, task_fields) -> dict:
    response = create_task_response(cli, access_token, task_fields)
    assert response.status_code == status.HTTP_201_CREATED, f"{response.content}"
    returned_task = response.json()
    assert_equal_with_float_tolerance(task_fields, returned_task)
    return returned_task


def test_wrong_create_task(client: TestClient, db_session: Session):
    algorithm_type = ALGORITHM_TYPES[1]
    access_token = login(client)

    _, config = create_random_config(client, access_token, type=algorithm_type)
    created_config_id = config["id"]
    created_file_id = add_file(db_session)

    # non-existent config or file
    for config_id, input_file_id in [(created_config_id, "non-existent"),
                                     ("non-existent", created_file_id),
                                     ("non-existent", "non-existent")]:
        response = create_task_response(
            client, access_token, {
                "name": "some task",
                "description": "some description",
                "type": algorithm_type,
                "config_id": config_id,
                "input_file_id": input_file_id,
            }
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN, f"{response.content}"

    # config and task incompatible in type
    for task_type in set(ALGORITHM_TYPES) - {algorithm_type}:
        response = create_task_response(
            client, access_token, {
                "name": "some task",
                "description": "some description",
                "type": task_type,
                "config_id": created_config_id,
                "input_file_id": created_file_id,
            }
        )
        assert response.status_code == status.HTTP_400_BAD_REQUEST, f"{response.content}"


get_tasks_and_total, get_tasks_total = def_get_functions(TASKS_ROUTE)


def create_config_file_task(cli: TestClient, access_token: str, file_id: str):
    algorithm_type = "mock"
    _, config = create_random_config(cli, access_token, type=algorithm_type)
    created_config_id = config["id"]
    return create_task(cli, access_token,
                       {
                           "name": "some task",
                           "description": "some description",
                           "type": algorithm_type,
                           "config_id": created_config_id,
                           "input_file_id": file_id,
                       })


def test_create_and_get_tasks(client: TestClient, db_session: Session):
    access_token = login(client)
    file_id = add_file(db_session)

    NUM_TASKS = 5
    for i in range(NUM_TASKS):
        create_config_file_task(client, access_token, file_id)
        assert get_tasks_total(client, access_token) == i + 1


assert_get_tasks_empty = def_assert_get_items_empty(TASKS_ROUTE)


def test_get_tasks_empty(client: TestClient):
    access_token = login(client)
    assert_get_tasks_empty(client, access_token)


def start_task_response(cli: TestClient, access_token: str, id: str):
    return cli.put(
        TASKS_ROUTE + f'/{id}' + '?action=start',
        headers={"Authorization": "Bearer " + access_token}
    )


def terminate_task_response(cli: TestClient, access_token: str, id: str):
    return cli.put(
        TASKS_ROUTE + f'/{id}' + '?action=terminate',
        headers={"Authorization": "Bearer " + access_token}
    )


def delete_task_response(cli: TestClient, access_token: str, id: str):
    return cli.delete(TASKS_ROUTE + f'/{id}', headers={"Authorization": "Bearer " + access_token})


def start_task(cli: TestClient, access_token: str, id: str):
    response = start_task_response(cli, access_token, id)
    assert response.status_code == status.HTTP_200_OK


def terminate_task(cli: TestClient, access_token: str, id: str):
    response = terminate_task_response(cli, access_token, id)
    assert response.status_code == status.HTTP_200_OK


def test_terminate_before_starting_task(client: TestClient, db_session: Session):
    access_token = login(client)
    task = create_config_file_task(client, access_token, add_file(db_session))
    response = terminate_task_response(client, access_token, task["id"])
    assert response.status_code == status.HTTP_409_CONFLICT


def test_task_lifecycle_with_fake_batch(client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch):
    job = {"jobId": "job", "status": "RUNNABLE"}
    terminated = []

    def invoke(self, name: str, request_payload):
        if isinstance(request_payload, dict):
            return {"jobId": "job"}
        if isinstance(request_payload, list):
            return {"jobs": [job]}
        terminated.append(request_payload)
        job["status"] = "FAILED"
        return {}

    monkeypatch.setattr(LambdaClient, "invoke", invoke)
    monkeypatch.setattr("src.api.routers.tasks.get_task_progress", lambda task_id: 10)
    access_token = login(client)
    task_id = create_config_file_task(client, access_token, add_file(db_session))["id"]

    start_task(client, access_token, task_id)
    assert start_task_response(client, access_token, task_id).status_code == status.HTTP_409_CONFLICT
    tasks, _ = get_tasks_and_total(client, access_token)
    assert tasks[0]["state"] == "RUNNABLE"

    # a task can't be deleted while its job is active
    response = delete_task_response(client, access_token, task_id)
    assert response.status_code == status.HTTP_409_CONFLICT
    assert response.json()["id"] == "task_not_deletable"

    terminate_task(client, access_token, task_id)
    assert terminated == ["job"]
    tasks, _ = get_tasks_and_total(client, access_token)
    assert (tasks[0]["state"], tasks[0]["progress"]) == ("FAILED", 10)

    assert delete_task_response(client, access_token, task_id).status_code == status.HTTP_200_OK
    assert_get_tasks_empty(client, access_token)


@pytest.mark.external
def test_start_and_terminate_task(client: TestClient):
    access_token = login(client)
    file_id = create_file_with_correct_url(client, access_token)["id"]
    task = create_config_file_task(client, access_token, file_id)
    start_task(client, access_token, task["id"])
    terminate_task(client, access_token, task["id"])

    WAITING_FOR_TERMINATION_SECONDS = 10
    time.sleep(WAITING_FOR_TERMINATION_SECONDS)

    tasks, total = get_tasks_and_total(client, access_token)
    assert total == 1
    assert tasks[0]["state"] == "FAILED"


@pytest.mark.external
@pytest.mark.timeout(5*60)
def test_start_and_complete_task(client: TestClient):
    access_token = login(client)
    file_id = create_file_with_correct_url(client, access_token)["id"]
    task = create_config_file_task(client, access_token, file_id)
    start_task(client, access_token, task["id"])
    tasks, total = get_tasks_and_total(client, access_token)
    assert total == 1
    # AWS Batch job can't be running immediately, so progress must be None
    assert tasks[0]["progress"] == None

    # test duplicated start
    response = start_task_response(client, access_token, task["id"])
    assert response.status_code == status.HTTP_409_CONFLICT

    POLLING_INTERVAL_SECONDS = 5
    # watch the task until it succeeds
    while tasks[0]["state"] != 'SUCCEEDED':
        assert tasks[0]["state"] != 'FAILED'
        time.sleep(POLLING_INTERVAL_SECONDS)
        tasks, total = get_tasks_and_total(client, access_token)
        assert total == 1

    assert tasks[0]["progress"] == 100
