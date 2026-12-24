from typing import final
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from pydantic import HttpUrl

from src.api.drives.drive import DriveHandler
from src.api.drives.utils import get_file_name_and_size_via_request
from src.database.mysql import Drive


@final
class SharePointHandler(DriveHandler):
    @staticmethod
    def drive() -> Drive:
        return Drive.sharepoint

    @staticmethod
    def matches(url: HttpUrl) -> bool:
        """
        From Pydantic docs we know that HttpUrl.host is required and always set.
        However, the type hint of HttpUrl.host is `str | None` which is inaccurate.
        See https://github.com/pydantic/pydantic/issues/9523.
        Therefore, we can ignore the related type warnings and treat it as `str`.
        """
        return url.host.endswith("sharepoint.com")  # type: ignore

    @staticmethod
    def get_file_name_and_size(url: HttpUrl) -> tuple[str, int]:
        modified_url = modify_sharepoint_url(str(url))
        return get_file_name_and_size_via_request(modified_url)


def modify_sharepoint_url(url: str):
    """
    Add a query parameter 'download' with value '1' to the URL
    """
    # Parse the URL into its components
    parsed_url = urlparse(url)

    # Parse the query string into a dictionary
    query = parse_qs(parsed_url.query)
    query['download'] = ['1']

    # Encode the query dictionary back into a query string
    # doseq=True ensures that if any parameter has multiple values (like a list),
    # each value gets its own key in the query string.
    # For example, {'color': ['red', 'blue']} becomes 'color=red&color=blue'.
    new_query = urlencode(query, doseq=True)
    new_url = urlunparse(parsed_url._replace(query=new_query))
    return new_url
