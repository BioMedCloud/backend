import pytest
from fastapi import status
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from src.crud.user import get_user_by_email
from src.database.mysql import Drive, File
from src.utils.lambda_client import LambdaClient
from src.utils.s3_client import s3_client
from tests.api.common import TEST_USER_ACCOUNT

from .test_auth import login
from .test_configs import create_random_config
from .test_tasks import TASKS_ROUTE, create_task


def test_start_task_sends_size_read_from_s3(
    client: TestClient, db_session: Session, monkeypatch: pytest.MonkeyPatch
):
    owner = get_user_by_email(db_session, TEST_USER_ACCOUNT.email)
    file = File(owner_id=owner.id, name="a.zip", url="s3://bucket/a.zip", drive=Drive.s3, size=1)
    db_session.add(file)
    db_session.commit()

    access_token = login(client)
    _, config = create_random_config(client, access_token, type="two_d_gaussian")
    task = create_task(client, access_token, {
        "name": "task", "description": "", "type": "two_d_gaussian",
        "config_id": config["id"], "input_file_id": file.id,
    })

    payloads = []
    monkeypatch.setattr(s3_client.client, "head_object", lambda **_: {"ContentLength": 5 * 1024 ** 3})
    monkeypatch.setattr(LambdaClient, "invoke",
                        lambda self, name, request_payload: payloads.append(request_payload) or {"jobId": "j"})
    response = client.put(
        f"{TASKS_ROUTE}/{task['id']}", params={"action": "start"}, json="start",
        headers={"Authorization": "Bearer " + access_token},
    )
    assert response.status_code == status.HTTP_200_OK, f"{response.content}"
    assert payloads[0]["input_file_size_bytes"] == 5 * 1024 ** 3
