import re
from urllib.parse import unquote

import requests


def extract_filename(content_disposition: str) -> str:
    """
    Extract filename from Content-Disposition header.

    Examples of Content-Disposition header:
    Case 1: Content-Disposition: attachment; filename="filename.jpg"
    Case 2: Content-Disposition: attachment; filename*=UTF-8''filename.jpg
    Case 3: Content-Disposition: attachment; filename="fallback.jpg"; filename*=UTF-8''filename.jpg
    Case 4 (SharePoint): Content-Disposition: attachment; filename*=utf-8''CloudComputationTest%2ezip; filename="CloudComputationTest.zip"
    Case 5 (Dropbox): Content-Disposition: attachment; filename="CloudComputationTest.zip"; filename*=UTF-8''CloudComputationTest.zip

    This function handles these cases by using a single regex pattern that matches both
    'filename=' and 'filename*=' with optional UTF-8 encoding.

    Note: The regex will match the first occurrence of either 'filename=' or 'filename*=' 
    in the Content-Disposition header. Therefore, if both are present, the order of appearance 
    will determine which one is extracted.
    """
    # Use a single regex to match both filename and filename*
    # The regex pattern 'filename\*?=' matches 'filename=' or 'filename*='
    # The non-capturing group (?:UTF-8'')? optionally matches 'UTF-8''
    # The capturing group ([^;]+) matches one or more characters that are not semicolons
    # The re.IGNORECASE flag is used to ignore the case of 'UTF-8', matching 'utf-8' or 'UTF-8'
    match = re.search(r'filename\*?=(?:UTF-8\'\')?([^;]+)', content_disposition, re.IGNORECASE)
    if match:
        # Extract the matched group (filename) and decode any percent-encoded characters
        filename = unquote(match.group(1)).strip('"')
        return filename
    else:
        raise Exception("Sorry, no filename found")


def get_file_name_and_size_via_request(downloading_url: str) -> tuple[str, int]:
    """
    Send a HEAD request to the URL to get headers information.
    allow_redirects=True allows the request to follow redirects, which is necessary
    for handling authentication redirects, canonical URLs, and updated URLs.
    stream=True prevents downloading the entire file while still retrieving the necessary headers.
    """
    response = requests.get(downloading_url, allow_redirects=True, stream=True)
    response.raise_for_status()  # Ensure the request was successful

    # Get the 'Content-Disposition' header to find the file name
    content_disposition = response.headers['Content-Disposition']
    file_name = extract_filename(content_disposition)

    # Get the 'Content-Length' header to find the file size
    file_size = int(response.headers['Content-Length'])

    return file_name, file_size
