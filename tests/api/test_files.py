from types import SimpleNamespace

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from src.api.drives.dropbox import DropboxHandler
from src.api.drives.google_drive import GoogleDriveHandler
from src.api.drives.onedrive import OneDriveHandler
from src.config.settings import settings
from src.database.mysql import Drive

from .test_auth import login
from .test_configs import assert_equal_with_float_tolerance

FILES_ROUTE = "/api/files"


def create_file_response(cli: TestClient, access_token: str, url: str):
    return cli.post(
        FILES_ROUTE,
        headers={"Authorization": "Bearer " + access_token},
        json={"url": url, "description": "some description"}
    )


def create_file_with_correct_url(cli: TestClient, access_token: str,
                                 url: str = str(settings.DROPBOX_TEST_FILE_URL),
                                 drive: Drive = Drive.dropbox):
    response = create_file_response(cli, access_token, url)
    assert response.status_code == status.HTTP_201_CREATED, f"{response.content}"
    file = response.json()
    assert_equal_with_float_tolerance({"url": url, "description": "some description"}, file)
    assert file["drive"] == drive
    assert int(file["size"]) >= 0
    return file


@pytest.fixture
def fake_drives(monkeypatch: pytest.MonkeyPatch):
    """Every link leads to a single file, or to a folder if it contains "folder"."""
    def resolve_items(url):
        items = [SimpleNamespace(name="a.zip", size=123)]
        return SimpleNamespace(type="folder" if "folder" in str(url) else "file", items=items)

    for handler in GoogleDriveHandler, DropboxHandler, OneDriveHandler:
        monkeypatch.setattr(handler, "resolve_items", staticmethod(resolve_items))
    monkeypatch.setattr(OneDriveHandler, "get_file_name_and_size", staticmethod(lambda url: ("a.zip", 123)))


def test_create_file_with_wrong_url(client: TestClient):
    access_token = login(client)
    for url, expected_status_code in [("not a url", status.HTTP_422_UNPROCESSABLE_ENTITY),
                                      ("http://unknown.drive", status.HTTP_400_BAD_REQUEST),
                                      ("https://evilsharepoint.com/a", status.HTTP_400_BAD_REQUEST)]:
        response = create_file_response(client, access_token, url)
        assert response.status_code == expected_status_code


@pytest.mark.parametrize("url, drive", [
    ("https://drive.google.com/file/d/id/view", Drive.google_drive),
    ("https://www.dropbox.com/s/id/a.zip?dl=0", Drive.dropbox),
    ("https://1drv.ms/u/id", Drive.onedrive),
    ("https://contoso-my.sharepoint.com/:u:/g/personal/id", Drive.onedrive),
    ("https://contoso.sharepoint.com/:u:/s/team/id", Drive.sharepoint),
])
def test_create_and_get_file(client: TestClient, fake_drives, url: str, drive: Drive):
    access_token = login(client)
    file = create_file_with_correct_url(client, access_token, url, drive)
    assert (file["name"], file["size"]) == ("a.zip", 123)

    response = client.get(FILES_ROUTE, headers={"Authorization": "Bearer " + access_token})
    assert response.status_code == status.HTTP_200_OK
    json = response.json()
    assert len(json["data"]) == json["total"] == 1
    assert json["data"][0]["drive"] == drive


def test_create_file_with_folder_url(client: TestClient, fake_drives):
    response = create_file_response(client, login(client), "https://drive.google.com/drive/folders/id")
    assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.external
def test_create_file_with_non_existent_google_drive_url(client: TestClient):
    url = "https://drive.google.com/file/d/non-existent-file-id/view?usp=drive_link"
    response = create_file_response(client, login(client), url)
    assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.external
def test_correct_create_file(client: TestClient):
    access_token = login(client)
    create_file_with_correct_url(client, access_token)


@pytest.mark.external
def test_correct_create_file_for_various_drives(client: TestClient):
    access_token = login(client)
    for url, drive in [(str(settings.ONEDRIVE_TEST_FILE_URL), Drive.onedrive),
                       (str(settings.SHAREPOINT_TEST_FILE_URL), Drive.sharepoint),
                       (str(settings.DROPBOX_TEST_FILE_URL), Drive.dropbox)]:
        create_file_with_correct_url(client, access_token, url, drive)


@pytest.mark.external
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
