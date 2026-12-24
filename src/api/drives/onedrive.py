from __future__ import annotations

import re
from typing import final
from urllib.parse import parse_qs, unquote, urlparse

import requests
from fastapi import status
from loguru import logger
from pydantic import BaseModel, HttpUrl

from src.api.drives.drive import DriveHandler
from src.database.mysql import Drive
from src.schemas.common import BusinessException, ErrorMessageId


REQUEST_TIMEOUT = 20
USER_AGENT = "Mozilla/5.0 (compatible; NanoResCloud/1.0)"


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
class OneDriveHandler(DriveHandler):
    @staticmethod
    def drive() -> Drive:
        return Drive.onedrive

    @staticmethod
    def matches(url: HttpUrl) -> bool:
        host = (url.host or "").lower()
        matched = (
            host == "1drv.ms"
            or host == "onedrive.live.com"
            # OneDrive for work or school, other SharePoint hosts are handled by `SharePointHandler`
            or host.endswith("-my.sharepoint.com")
            or host.endswith("-my.sharepoint.us")
        )
        logger.debug(f"[OneDrive] matches host {host}: {matched}")
        return matched

    @staticmethod
    def get_file_name_and_size(url: HttpUrl) -> tuple[str, int]:
        shared_url = str(url)

        resolved_url = resolve_public_download_url(shared_url)

        filename, size = _probe_via_head(resolved_url)
        if filename:
            logger.debug(f"[OneDrive] HEAD success, size={size}")
            return filename, size

        filename, size = _probe_via_get(resolved_url)
        if filename:
            logger.debug(f"[OneDrive] GET success, size={size}")
            return filename, size

        logger.error("[OneDrive] failed to resolve file metadata")
        raise BusinessException(
            status_code=status.HTTP_404_NOT_FOUND,
            id=ErrorMessageId.file_not_found,
        )

    @staticmethod
    def resolve_items(url: HttpUrl) -> DriveResolveResult:
        shared_url = str(url)
        file_name, file_size = OneDriveHandler.get_file_name_and_size(url)
        resolved_url = resolve_public_download_url(shared_url)

        return DriveResolveResult(
            type="file",
            items=[
                DriveFileItem(
                    id=resolved_url,
                    name=file_name,
                    size=file_size,
                    mime_type=None,
                    web_view_link=shared_url,
                )
            ],
        )


def resolve_public_download_url(shared_url: str) -> str:
    """
    只处理公开可访问的 OneDrive / SharePoint 文件链接。
    如果链接会跳到 login.live.com，说明不是公开分享链接，直接报错。
    """
    parsed_input = urlparse(shared_url)
    host = (parsed_input.hostname or "").lower()
    qs_input = parse_qs(parsed_input.query)

    # 对 onedrive.live.com 链接先做快速校验：
    # 仅有 viewid + id + parent 这种通常不是 public share link
    if host == "onedrive.live.com":
        has_authkey = "authkey" in qs_input
        has_resid = "resid" in qs_input
        is_short_share_style = False

        if not has_authkey and not has_resid and not is_short_share_style:
            logger.debug("[OneDrive] onedrive.live.com link missing authkey/resid")
            raise BusinessException(
                status_code=status.HTTP_400_BAD_REQUEST,
                id=ErrorMessageId.file_not_found,
            )

    resp = requests.get(
        shared_url,
        allow_redirects=True,
        timeout=REQUEST_TIMEOUT,
        headers={"User-Agent": USER_AGENT},
        stream=True,
    )
    resp.raise_for_status()

    final_url = resp.url or shared_url

    final_parsed = urlparse(final_url)
    final_host = (final_parsed.hostname or "").lower()
    final_qs = parse_qs(final_parsed.query)

    # 关键修复：如果被重定向到微软登录页面，说明该链接不是公开可下载文件
    if final_host == "login.live.com" or final_host.endswith(".login.live.com"):
        logger.debug("[OneDrive] redirected to login.live.com, not a public share link")
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.file_not_found,
        )

    # 已经是直接下载链接
    if "download" in final_url.lower():
        return final_url

    # OneDrive live 常见公开下载构造
    resid = (final_qs.get("resid") or [None])[0]
    authkey = (final_qs.get("authkey") or [None])[0]

    if resid and authkey:
        download_url = f"https://onedrive.live.com/download?resid={resid}&authkey={authkey}"
        return download_url

    # SharePoint 常见公开下载构造
    # 某些 sharepoint 链接带 download=1 后可直接作为下载链接
    if ".sharepoint." in final_host:
        if "download=1" in final_parsed.query:
            return final_url

        if final_parsed.query:
            sharepoint_download_url = f"{final_url}&download=1"
        else:
            sharepoint_download_url = f"{final_url}?download=1"

        return sharepoint_download_url

    # 1drv.ms 有时已直接落到文件真实地址
    return final_url


def _probe_via_head(url: str) -> tuple[str, int]:
    try:
        resp = requests.head(
            url,
            allow_redirects=True,
            timeout=REQUEST_TIMEOUT,
            headers={"User-Agent": USER_AGENT},
        )

        logger.debug(f"[OneDrive] HEAD status={resp.status_code}")

        resp.raise_for_status()

        if _is_login_page_response(resp):
            logger.debug("[OneDrive] HEAD ended on login page")
            return "", 0

        filename = _extract_filename(resp)
        size = _extract_size(resp)

        if not _looks_like_real_file(filename, resp):
            logger.debug("[OneDrive] HEAD filename not valid")
            return "", 0

        return filename, size

    except Exception as e:
        logger.debug(f"[OneDrive] HEAD probe failed: {type(e).__name__}")
        return "", 0


def _probe_via_get(url: str) -> tuple[str, int]:
    try:
        resp = requests.get(
            url,
            allow_redirects=True,
            timeout=REQUEST_TIMEOUT,
            stream=True,
            headers={"User-Agent": USER_AGENT},
        )

        logger.debug(f"[OneDrive] GET status={resp.status_code}")

        resp.raise_for_status()

        if _is_login_page_response(resp):
            logger.debug("[OneDrive] GET ended on login page")
            return "", 0

        filename = _extract_filename(resp)
        size = _extract_size(resp)

        if not _looks_like_real_file(filename, resp):
            logger.debug("[OneDrive] GET filename not valid")
            return "", 0

        return filename, size

    except Exception as e:
        logger.debug(f"[OneDrive] GET probe failed: {type(e).__name__}")
        return "", 0


def _is_login_page_response(resp: requests.Response) -> bool:
    final_url = resp.url or ""
    host = (urlparse(final_url).hostname or "").lower()
    content_type = (resp.headers.get("Content-Type") or "").lower()

    if host == "login.live.com" or host.endswith(".login.live.com"):
        return True

    if "text/html" in content_type and "/login.srf" in final_url.lower():
        return True

    return False


def _extract_filename(resp: requests.Response) -> str:
    cd = (
        resp.headers.get("Content-Disposition")
        or resp.headers.get("content-disposition")
        or ""
    )

    filename = _filename_from_content_disposition(cd)
    if filename:
        return filename

    final_url = resp.url or ""
    filename = _filename_from_url(final_url)
    if filename:
        return filename

    return ""


def _extract_size(resp: requests.Response) -> int:
    raw = (
        resp.headers.get("Content-Length")
        or resp.headers.get("content-length")
        or "0"
    )
    try:
        return int(raw or "0")
    except Exception:
        return 0


def _looks_like_real_file(filename: str, resp: requests.Response) -> bool:
    if not filename:
        return False

    lowered = filename.lower().strip()
    content_type = (resp.headers.get("Content-Type") or "").lower()

    bad_names = {
        "login.srf",
        "download",
        "redir",
        "view",
        "edit",
        "embed",
        "default.aspx",
    }
    if lowered in bad_names:
        return False

    # html 页面大概率不是实际文件
    if "text/html" in content_type and "." not in lowered:
        return False

    if "text/html" in content_type and lowered.endswith((".srf", ".aspx")):
        return False

    return True


def _filename_from_content_disposition(cd: str) -> str:
    if not cd:
        return ""

    m = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", cd, flags=re.IGNORECASE)
    if m:
        return unquote(m.group(1)).strip().strip('"')

    m = re.search(r'filename\s*=\s*"([^"]+)"', cd, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip()

    m = re.search(r"filename\s*=\s*([^;]+)", cd, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip().strip('"')

    return ""


def _filename_from_url(url: str) -> str:
    if not url:
        return ""

    parsed = urlparse(url)
    path = parsed.path or ""
    name = path.split("/")[-1].strip()

    if not name:
        return ""

    return unquote(name)
