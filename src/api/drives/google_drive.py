import re
from enum import Enum
from functools import lru_cache
from typing import final

from fastapi import status
from google.oauth2 import service_account
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError
from pydantic import BaseModel, HttpUrl

from src.api.drives.drive import DriveHandler
from src.config.settings import settings
from src.database.mysql import Drive
from src.schemas.common import BusinessException, ErrorMessageId


class GoogleDriveUrlType(str, Enum):
    FILE = "file"
    FOLDER = "folder"


class DriveFileItem(BaseModel):
    id: str
    name: str
    size: int | None = None
    mime_type: str | None = None
    web_view_link: str | None = None


class DriveResolveResult(BaseModel):
    type: str  # "file" | "folder"
    items: list[DriveFileItem]


@final
class GoogleDriveHandler(DriveHandler):
    @staticmethod
    def drive() -> Drive:
        return Drive.google_drive

    @staticmethod
    def matches(url: HttpUrl) -> bool:
        host = (url.host or "").lower()
        return host == "drive.google.com"

    @staticmethod
    def resolve_items(url: HttpUrl) -> DriveResolveResult:
        target_type, target_id = extract_drive_target(url)
        service = get_service()

        try:
            if target_type == GoogleDriveUrlType.FILE:
                file_data = service.files().get(
                    fileId=target_id,
                    fields="id,name,size,mimeType,webViewLink",
                    supportsAllDrives=True,
                ).execute()

                return DriveResolveResult(
                    type="file",
                    items=[to_drive_file_item(file_data)],
                )

            return DriveResolveResult(
                type="folder",
                items=list_zip_files_in_folder(target_id, service),
            )

        except HttpError as e:
            if e.resp.status == status.HTTP_404_NOT_FOUND:
                raise BusinessException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    id=ErrorMessageId.file_not_found,
                )
            raise BusinessException(
                status_code=status.HTTP_400_BAD_REQUEST,
                id=ErrorMessageId.invalid_file_url,
            )


def extract_drive_target(url: HttpUrl) -> tuple[GoogleDriveUrlType, str]:
    path = url.path or ""
    query = url.query or ""

    if m := re.search(r"/file/d/([^/]+)", path):
        return GoogleDriveUrlType.FILE, m.group(1)

    if m := re.search(r"/drive/folders/([^/]+)", path):
        return GoogleDriveUrlType.FOLDER, m.group(1)

    if m := re.search(r"(?:^|&)id=([^&]+)", query):
        return GoogleDriveUrlType.FILE, m.group(1)

    raise BusinessException(
        status_code=status.HTTP_400_BAD_REQUEST,
        id=ErrorMessageId.invalid_file_url,
    )


def to_drive_file_item(data: dict) -> DriveFileItem:
    return DriveFileItem(
        id=data["id"],
        name=data["name"],
        size=int(data["size"]) if "size" in data else None,
        mime_type=data.get("mimeType"),
        web_view_link=data.get("webViewLink"),
    )


def list_zip_files_in_folder(folder_id: str, service: Resource) -> list[DriveFileItem]:
    items: list[DriveFileItem] = []
    page_token = None

    while True:
        resp = service.files().list(
            q=f"'{folder_id}' in parents and trashed=false",
            fields="nextPageToken,files(id,name,size,mimeType,webViewLink)",
            pageToken=page_token,
            supportsAllDrives=True,
            includeItemsFromAllDrives=True,
        ).execute()

        for file_data in resp.get("files", []):
            name = file_data.get("name", "")
            mime_type = file_data.get("mimeType", "")

            if mime_type == "application/zip" or name.lower().endswith(".zip"):
                items.append(to_drive_file_item(file_data))

        page_token = resp.get("nextPageToken")
        if not page_token:
            break

    return items


@lru_cache(maxsize=1)
def get_service() -> Resource:
    credentials = service_account.Credentials.from_service_account_info(
        settings.GOOGLE_DRIVE_SERVICE_ACCOUNT_INFO.model_dump(),
        scopes=["https://www.googleapis.com/auth/drive.readonly"],
    )

    return build(
        "drive",
        "v3",
        credentials=credentials,
        cache_discovery=False,
    )
