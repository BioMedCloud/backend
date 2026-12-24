from abc import ABC, abstractmethod

from fastapi import status
from loguru import logger
from pydantic import HttpUrl

from src.database.mysql import Drive
from src.schemas.common import BusinessException, ErrorMessageId
from src.schemas.file import FileDriveFields


class DriveHandler(ABC):
    @staticmethod
    @abstractmethod
    def drive() -> Drive:
        pass

    @staticmethod
    @abstractmethod
    def matches(url: HttpUrl) -> bool:
        pass

    @staticmethod
    @abstractmethod
    def resolve_items(url: HttpUrl):
        pass

    @classmethod
    def get_file_name_and_size(cls, url: HttpUrl) -> tuple[str, int]:
        result = cls.resolve_items(url)
        if result.type != "file":
            raise BusinessException(
                status_code=status.HTTP_400_BAD_REQUEST,
                id=ErrorMessageId.invalid_file_url,
            )
        item = result.items[0]
        return item.name, item.size or 0

    @classmethod
    def get_file_drive_fields(cls, url: HttpUrl) -> FileDriveFields:
        try:
            file_name, file_size = cls.get_file_name_and_size(url)
            return FileDriveFields(
                drive=cls.drive(),
                name=file_name,
                size=file_size,
            )
        except BusinessException:
            raise
        except Exception as e:
            logger.debug(f"Exception when getting file fields for {cls.drive()}: {type(e).__name__}")
            raise BusinessException(
                status_code=status.HTTP_404_NOT_FOUND,
                id=ErrorMessageId.file_not_found,
            )


def get_drive_handler(url: HttpUrl) -> type[DriveHandler]:
    """
    The subclasses need to be imported for them to be known.
    Otherwise, `.__subclasses__()` would return an empty list.
    Putting imports inside this function to avoid circular imports.
    """
    from src.api.drives.dropbox import DropboxHandler
    from src.api.drives.google_drive import GoogleDriveHandler
    from src.api.drives.onedrive import OneDriveHandler
    from src.api.drives.sharepoint import SharePointHandler

    for drive_handler in DriveHandler.__subclasses__():
        if drive_handler.matches(url):
            return drive_handler

    raise BusinessException(
        status_code=status.HTTP_400_BAD_REQUEST,
        id=ErrorMessageId.invalid_file_url,
    )


def get_file_drive_fields(url: HttpUrl) -> FileDriveFields:
    drive_handler = get_drive_handler(url)
    return drive_handler.get_file_drive_fields(url)