
from typing import Any

from fastapi import status
from fastapi.testclient import TestClient
from polyfactory.factories.pydantic_factory import ModelFactory

from src.config.settings import settings
from src.database.mysql import Drive
from src.schemas.file import FileInputFields

from .test_auth import login
from .test_configs import assert_equal_with_float_tolerance

FILES_ROUTE = "/api/files"


class FileFieldsFactory(ModelFactory[FileInputFields]):
    ...


def get_random_file_fields_dict(**kwargs: Any):
    file_fields = FileFieldsFactory.build(**kwargs)
    # use `mode='json'` to solve "Url is not JSON serializable"
    return file_fields.model_dump(mode='json')


def create_file_response(cli: TestClient, access_token: str, file_fields):
    return cli.post(
        FILES_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        json=file_fields
    )


def create_file(cli: TestClient, access_token: str, file_fields) -> dict:
    response = create_file_response(cli, access_token, file_fields)
    assert response.status_code == status.HTTP_201_CREATED, f"{response.content}"
    returned_file = response.json()
    assert_equal_with_float_tolerance(file_fields, returned_file)
    return returned_file


def create_random_file(cli: TestClient, access_token: str, **kwargs: Any):
    random_file = get_random_file_fields_dict(**kwargs)
    return create_file(cli, access_token, random_file)


def create_file_with_correct_url(cli: TestClient, access_token: str,
                                 url: str = str(settings.DROPBOX_TEST_FILE_URL),
                                 drive: Drive = Drive.dropbox):
    file = create_random_file(cli, access_token, url=url)
    assert file["drive"] == drive
    assert int(file["size"]) >= 0
    return file


def test_create_file_with_wrong_url(client: TestClient):
    access_token = login(client)
    random_file = get_random_file_fields_dict()
    for url, expected_status_code in [("not a url",
                                       status.HTTP_422_UNPROCESSABLE_ENTITY),
                                      ("http://unknown.drive",
                                       status.HTTP_400_BAD_REQUEST),
                                      ("https://drive.google.com/file/d/non-existent-file-id/view?usp=drive_link",
                                       status.HTTP_404_NOT_FOUND)]:
        random_file["url"] = url
        response = create_file_response(client, access_token, random_file)
        assert response.status_code == expected_status_code


def test_correct_create_file(client: TestClient):
    access_token = login(client)
    create_file_with_correct_url(client, access_token)


def test_correct_create_file_for_various_drives(client: TestClient):
    access_token = login(client)
    for url, drive in [(str(settings.ONEDRIVE_TEST_FILE_URL), Drive.onedrive),
                       (str(settings.SHAREPOINT_TEST_FILE_URL), Drive.sharepoint),
                       (str(settings.DROPBOX_TEST_FILE_URL), Drive.dropbox)]:
        create_file_with_correct_url(client, access_token, url, drive)


def test_correct_get_files(client: TestClient):
    access_token = login(client)
    create_file_with_correct_url(client, access_token)

    response = client.get(
        FILES_ROUTE + "?current=1&page_size=10",
        headers={"Authorization": "Bearer " + access_token},
    )
    assert response.status_code == status.HTTP_200_OK
    json = response.json()
    assert len(json["data"]) == json["total"] == 1
