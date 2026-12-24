from typing import final

from pydantic import HttpUrl

from src.api.drives.drive import DriveHandler
from src.api.drives.onedrive import DriveResolveResult, OneDriveHandler
from src.database.mysql import Drive


@final
class SharePointHandler(DriveHandler):
    """
    Links of SharePoint and OneDrive are resolved in the same way.
    """
    @staticmethod
    def drive() -> Drive:
        return Drive.sharepoint

    @staticmethod
    def matches(url: HttpUrl) -> bool:
        host = (url.host or "").lower()
        return host.endswith((".sharepoint.com", ".sharepoint.us")) and not OneDriveHandler.matches(url)

    @staticmethod
    def resolve_items(url: HttpUrl) -> DriveResolveResult:
        return OneDriveHandler.resolve_items(url)
