from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import AnyUrl, BaseModel, TypeAdapter
from sqlalchemy import update
from sqlalchemy.orm import Session

from src.api.dependencies import DBDep, PaginationDep
from src.api.drives.drive import get_drive_handler, get_file_drive_fields
from src.api.security import UserDep
from src.crud.file import create_file as create_file_row
from src.crud.file import delete_file as delete_file_row
from src.crud.file import get_owned_files_and_total, is_file_owned
from src.crud.file import update_file as update_file_row
from src.database.mysql import Task, UserInfo
from src.schemas.common import (BusinessException, BusinessExceptionContent,
                                ErrorMessageId, Search, SelectControl, Sort,
                                SortOrder)
from src.schemas.file import (FileCombinedFields, FileCreateFields,
                              FileInputFields, FileItem, FileList,
                              FileUpdateFields, resolve_storage_url)

files_router = APIRouter(
    prefix="/api/files",
    tags=["files"]
)


@files_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
        status.HTTP_404_NOT_FOUND: {"model": BusinessExceptionContent},
    },
    response_model=FileItem,
)
async def create_file(input_fields: FileInputFields, user: UserDep, db: DBDep):
    raw_url = resolve_storage_url(input_fields)

    if raw_url.startswith(("http://", "https://")):
        parsed_url = TypeAdapter(AnyUrl).validate_python(raw_url)
        drive_fields = get_file_drive_fields(parsed_url)
    else:
        drive_fields = get_file_drive_fields(raw_url)

    combined_fields = FileCombinedFields(
        name=drive_fields.name,
        drive=drive_fields.drive,
        size=drive_fields.size,
        description=input_fields.description,
        uri=None,
        url=raw_url,
    )

    return create_file_row(db, user.id, combined_fields)


async def get_select_control_for_files(
    pagination: PaginationDep,
    sort: Annotated[Sort | None, Depends(Sort.get_parse_dependency({"created_at"}))],
    name: str = ""
) -> SelectControl:
    return SelectControl(
        pagination=pagination,
        sort=sort or Sort(column="created_at", order=SortOrder.desc),
        filters=[],
        searches=[Search(column="name", text=name)]
    )


@files_router.get(
    "",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No Files"},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
    },
    response_model=FileList
)
async def get_files(
    response: Response,
    user: UserDep,
    db: DBDep,
    select_control: Annotated[SelectControl, Depends(get_select_control_for_files)]
):
    files, total = get_owned_files_and_total(db, user.id, select_control)
    if not files:
        response.status_code = status.HTTP_204_NO_CONTENT

    items = []
    for item in files:
        item_dict = item.__dict__

        official_tags = []

        url = item_dict.get("url") or ""
        if isinstance(url, str) and url.startswith(("http://", "https://")):
            official_tags.append("origin.url")

        drv = item_dict.get("drive")
        sp = item_dict.get("storage_provider")

        drive_key = None

        if drv:
            drv_str = str(drv)
            if "." in drv_str:
                drv_str = drv_str.split(".")[-1]
            drv_str = drv_str.strip()

            mapping = {
                "google_drive": "GOOGLE_DRIVE",
                "dropbox": "DROPBOX",
                "onedrive": "ONEDRIVE",
                "sharepoint": "SHAREPOINT",
                "s3": "S3",
            }
            drive_key = mapping.get(drv_str.lower(), drv_str.upper())

        elif sp:
            sp_str = str(sp)
            if "." in sp_str:
                sp_str = sp_str.split(".")[-1]
            sp_str = sp_str.strip().lower()

            if sp_str == "s3":
                drive_key = "S3"

        if drive_key:
            official_tags.append("drive." + drive_key)

        item_dict["official_tags"] = official_tags
        items.append(item_dict)

    return {"data": items, "total": total}


@files_router.put(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    response_model=FileItem
)
async def update_file(id: str, update_fields: FileUpdateFields, user: UserDep, db: DBDep):
    if not is_file_owned(db, id, user.id):
        raise BusinessException(status_code=status.HTTP_403_FORBIDDEN, id=ErrorMessageId.not_own_file)
    return update_file_row(db, id, update_fields)


def check_files_owned(ids: list[str], user: UserInfo, db: Session):
    for id in ids:
        if not is_file_owned(db, id, user.id):
            raise BusinessException(status_code=status.HTTP_403_FORBIDDEN, id=ErrorMessageId.not_own_file)


def delete_file_and_references(id: str, db: Session):
    db.execute(
        update(Task)
        .where(Task.input_file_id == id)
        .values(input_file_id=None)
    )

    delete_file_row(db, id)
    db.commit()


@files_router.delete(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    status_code=status.HTTP_204_NO_CONTENT
)
async def delete_file(id: str, user: UserDep, db: DBDep) -> None:
    check_files_owned([id], user, db)
    delete_file_and_references(id, db)


@files_router.delete(
    "",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    status_code=status.HTTP_204_NO_CONTENT
)
async def delete_files(
    ids: Annotated[list[str], Query(alias="id")],
    user: UserDep,
    db: DBDep
) -> None:
    # check all the files first, so that nothing is deleted if any of them is not owned
    check_files_owned(ids, user, db)
    for id in ids:
        delete_file_and_references(id, db)


class ResolvedCloudItem(BaseModel):
    id: str
    name: str
    size: int | None = None
    mime_type: str | None = None
    web_view_link: str | None = None


class ResolveCloudResult(BaseModel):
    type: str
    items: list[ResolvedCloudItem]


class ResolveCloudInput(BaseModel):
    drive: str
    url: str


class ImportCloudInput(BaseModel):
    drive: str
    url: str
    description: str | None = None
    selected_ids: list[str]


def _parse_cloud_url(raw_url: str) -> AnyUrl:
    if not raw_url.startswith(("http://", "https://")):
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.invalid_file_url,
        )
    return TypeAdapter(AnyUrl).validate_python(raw_url)


def _normalize_drive_name(value) -> str:
    s = str(value)
    if "." in s:
        s = s.split(".")[-1]
    return s.strip().upper()


def _validate_drive_match(input_drive: str, handler) -> None:
    expected = _normalize_drive_name(input_drive)
    actual = _normalize_drive_name(handler.drive())
    if expected != actual:
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.invalid_file_url,
        )


def _build_cloud_file_payload(
    *,
    item: ResolvedCloudItem,
    source_url: str,
    description: str | None,
    handler,
) -> dict:
    return {
        "name": item.name,
        "url": item.web_view_link or source_url,
        "drive": handler.drive(),
        "size": item.size if item.size is not None else 0,
        "description": description or "",
    }


def _normalize_single_cloud_item(item, fallback_url: str) -> ResolvedCloudItem:
    return ResolvedCloudItem(
        id=str(
            getattr(item, "id", None)
            or getattr(item, "web_view_link", None)
            or getattr(item, "url", None)
            or fallback_url
        ),
        name=getattr(item, "name", "unknown"),
        size=getattr(item, "size", None),
        mime_type=getattr(item, "mime_type", None),
        web_view_link=getattr(item, "web_view_link", None)
        or getattr(item, "url", None)
        or fallback_url,
    )


def _normalize_resolve_result(result, fallback_url: str) -> tuple[str, list[ResolvedCloudItem]]:
    if result is None:
        raise BusinessException(
            status_code=status.HTTP_400_BAD_REQUEST,
            id=ErrorMessageId.invalid_file_url,
        )

    result_type = getattr(result, "type", None)

    if hasattr(result, "items"):
        raw_items = getattr(result, "items", None) or []
        items = [_normalize_single_cloud_item(item, fallback_url) for item in raw_items]
        return result_type or "folder", items

    return result_type or "file", [_normalize_single_cloud_item(result, fallback_url)]


@files_router.post(
    "/resolve-cloud-items",
    response_model=ResolveCloudResult,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
        status.HTTP_404_NOT_FOUND: {"model": BusinessExceptionContent},
    },
)
async def resolve_cloud_items(input_fields: ResolveCloudInput, user: UserDep):
    parsed_url = _parse_cloud_url(input_fields.url)
    handler = get_drive_handler(parsed_url)
    _validate_drive_match(input_fields.drive, handler)

    result = handler.resolve_items(parsed_url)
    result_type, items = _normalize_resolve_result(result, input_fields.url)

    return ResolveCloudResult(
        type=result_type,
        items=items,
    )


@files_router.post(
    "/import-cloud-items",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_400_BAD_REQUEST: {"model": BusinessExceptionContent},
        status.HTTP_404_NOT_FOUND: {"model": BusinessExceptionContent},
    },
)
async def import_cloud_items(input_fields: ImportCloudInput, user: UserDep, db: DBDep):
    parsed_url = _parse_cloud_url(input_fields.url)
    handler = get_drive_handler(parsed_url)
    _validate_drive_match(input_fields.drive, handler)

    result = handler.resolve_items(parsed_url)
    _, items = _normalize_resolve_result(result, input_fields.url)
    selected_ids = set(input_fields.selected_ids)

    created_items = []

    for item in items:
        if item.id not in selected_ids:
            continue

        payload = _build_cloud_file_payload(
            item=item,
            source_url=input_fields.url,
            description=input_fields.description,
            handler=handler,
        )

        file_fields = FileInputFields(
            url=payload.get("url"),
            uri=payload.get("uri"),
            description=payload.get("description"),
        )

        db_url = resolve_storage_url(file_fields)

        create_fields = FileCreateFields(
            name=payload["name"],
            drive=payload["drive"],
            size=payload["size"],
            description=file_fields.description,
            url=db_url,
        )

        created_items.append(
            create_file_row(db, user.id, create_fields)
        )

    return {
        "created": len(created_items),
        "items": created_items,
    }
