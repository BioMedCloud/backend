import mimetypes
from functools import lru_cache
from typing import final

import dropbox
from dropbox.exceptions import ApiError
from dropbox.files import FileMetadata, FolderMetadata, SharedLink
from dropbox.sharing import FileLinkMetadata, FolderLinkMetadata
from fastapi import status
from pydantic import BaseModel, HttpUrl

from src.api.drives.drive import DriveHandler
from src.config.settings import settings
from src.database.mysql import Drive
from src.schemas.common import BusinessException, ErrorMessageId


class DriveFileItem(BaseModel):
    id: str
    name: str
    size: int | None = None
    mime_type: str | None = None
    web_view_link: str | None = None


class DriveResolveResult(BaseModel):
    type: str
    items: list[DriveFileItem]


@final
class DropboxHandler(DriveHandler):
    @staticmethod
    def drive() -> Drive:
        return Drive.dropbox

    @staticmethod
    def matches(url: HttpUrl) -> bool:
        return (url.host or "").lower().endswith("dropbox.com")

    @staticmethod
    def resolve_items(url: HttpUrl) -> DriveResolveResult:
        dbx = get_client()
        shared_url = str(url)

        try:
            meta = dbx.sharing_get_shared_link_metadata(url=shared_url)
        except ApiError:
            raise BusinessException(
                status_code=status.HTTP_400_BAD_REQUEST,
                id=ErrorMessageId.invalid_file_url,
            )

        # 单文件分享链接
        if isinstance(meta, FileLinkMetadata):
            return DriveResolveResult(
                type="file",
                items=[to_item_from_file_link(meta, modify_url(shared_url))],
            )

        # 文件夹分享链接
        if isinstance(meta, FolderLinkMetadata):
            items = list_zip_files_recursive(shared_url, dbx)
            return DriveResolveResult(
                type="folder",
                items=items,
            )

        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.invalid_file_url,
        )
        

def list_zip_files_recursive(url: str, dbx: dropbox.Dropbox) -> list[DriveFileItem]:
    """
    递归列出 shared folder 里的所有 zip 文件
    Dropbox shared_link 不支持 recursive=True
    必须手动递归
    """
    items: list[DriveFileItem] = []
    stack = [""]  # 从 root 开始

    while stack:
        current_path = stack.pop()

        result = dbx.files_list_folder(
            path=current_path,
            shared_link=SharedLink(url=url),
        )

        while True:
            for entry in result.entries:

                if isinstance(entry, FileMetadata):
                    if entry.name.lower().endswith(".zip"):
                        items.append(to_item(entry))

                elif isinstance(entry, FolderMetadata):
                    stack.append(entry.path_lower)

            if not result.has_more:
                break

            result = dbx.files_list_folder_continue(result.cursor)

    return items


def to_item(meta: FileMetadata, link: str | None = None) -> DriveFileItem:
    mime, _ = mimetypes.guess_type(meta.name)

    return DriveFileItem(
        id=meta.id,
        name=meta.name,
        size=meta.size,
        mime_type=mime,
        web_view_link=link,
    )


def to_item_from_file_link(meta: FileLinkMetadata, link: str | None = None) -> DriveFileItem:
    """
    FileLinkMetadata 不是 FileMetadata，不能直接拿 preview_info。
    这里直接从 link metadata 自身取字段。
    """
    mime, _ = mimetypes.guess_type(meta.name)

    return DriveFileItem(
        id=getattr(meta, "id", "") or meta.url,
        name=meta.name,
        size=getattr(meta, "size", None),
        mime_type=mime,
        web_view_link=link or getattr(meta, "url", None),
    )


def modify_url(url: str) -> str:
    """
    把 Dropbox 文件链接尽量改成可下载链接。
    """
    if "dl=0" in url:
        return url.replace("dl=0", "dl=1")
    if "dl=1" in url:
        return url
    return url + ("&dl=1" if "?" in url else "?dl=1")


@lru_cache(maxsize=1)
def get_client() -> dropbox.Dropbox:
    # 生产环境可切回 refresh token 方案
    # return dropbox.Dropbox(
    #     oauth2_refresh_token=settings.DROPBOX_REFRESH_TOKEN,
    #     app_key=settings.DROPBOX_APP_KEY,
    #     app_secret=settings.DROPBOX_APP_SECRET,
    # )
    return dropbox.Dropbox(settings.DROPBOX_ACCESS_TOKEN)
