from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum, auto
from typing import Annotated, Generic, TypeVar

from fastapi import Query
from pydantic import BaseModel, Field


class ErrorMessageId(StrEnum):
    login_incorrect_credentials = auto()
    not_own_config = auto()
    not_own_file = auto()
    not_own_task = auto()
    incorrect_password = auto()
    invalid_token = auto()
    not_enough_permissions = auto()
    expired_verification_code = auto()
    invalid_verification_code = auto()
    email_already_registered = auto()
    invalid_file_url = auto()
    file_not_found = auto()
    config_task_incompatible = auto()
    invalid_task_type = auto()
    task_already_started = auto()
    task_not_started = auto()
    task_not_deletable = auto()
    compute_not_allowed = auto()


class ErrorShowType(StrEnum):
    # from antd
    silent = auto()
    warn = auto()
    error = auto()
    notification = auto()
    redirect = auto()


class BusinessExceptionContent(BaseModel):
    id: ErrorMessageId
    showType: ErrorShowType


class BusinessException(Exception):
    def __init__(self, status_code: int,
                 id: ErrorMessageId, show_type: ErrorShowType = ErrorShowType.error,
                 headers: dict[str, str] | None = None):
        self.status_code = status_code
        self.content = BusinessExceptionContent(id=id, showType=show_type)
        self.headers = headers


class SuccessResponse(BaseModel):
    """
    Simple success response
    """
    message: str


@dataclass
class TimestampMixin:
    created_at: datetime
    updated_at: datetime


@dataclass
class MetadataMixin:
    name: Annotated[str, Field(max_length=255)]
    # see Pydantic pr #7184 and issue #6984,
    # without `@dataclass`, there would be 'UserWarning: Field name "description" shadows an attribute in parent' during pytest
    description: Annotated[str, Field(max_length=255)] = ''


class SortOrder(StrEnum):
    """
    Values conform to type `SortOrder` from antd table.
    """
    asc = "ascend"
    desc = "descend"


class Sort(BaseModel):
    column: str
    order: SortOrder

    @staticmethod
    def pattern(columns: set[str]) -> str:
        # Allow empty string.
        return f'^$|({"|".join(columns)}):({SortOrder.asc}|{SortOrder.desc})'

    @staticmethod
    def parse(value: str) -> "Sort":
        vals = value.split(":", maxsplit=1)
        return Sort(column=vals[0], order=SortOrder(vals[1]))

    @staticmethod
    def get_parse_dependency(columns: set[str]):
        # `set[str]` is more accurate than `list[str]`
        # Use empty string instead of None as default value, to generate a cleaner-looking type in OpenAPI docs.
        # It seems that now FastAPI does check the default value against the pattern,
        # so we need to allow empty string in the pattern.
        def parse_dependency(sort: Annotated[str, Query(pattern=Sort.pattern(columns))] = ""):
            """
            Differences between Sort and Pagination: obviously, pagination is more uniform across different tables,
            and its default value can be applied to all tables; sorting is more specific, different tables can have
            different default order of sorting, e.g. by time, by alphabetical order.
            """
            # empty string is falsy
            if sort:
                return Sort.parse(sort)

        return parse_dependency


class Pagination(BaseModel):
    current: int
    page_size: int

    @staticmethod
    def dependency(current: int = 1, page_size: int = 10):
        """
        pagination parameters should be optional according to antd pro ProTable, so need to specify default values.
        """
        return Pagination(current=current, page_size=page_size)


ItemT = TypeVar("ItemT")


class PaginationList(BaseModel, Generic[ItemT]):
    """
    This special format is required by pagination in antd pro ProTable:
    `data` is the items in one certain page, `total` is the total number of items in all pages.
    """
    data: list[ItemT]
    total: Annotated[int, Field(ge=0)]


class Search(BaseModel):
    column: str
    text: str


EnumT = TypeVar("EnumT")


class Filter(BaseModel, Generic[EnumT]):
    column: str
    options: list[EnumT]


class SelectControl(BaseModel):
    pagination: Pagination
    sort: Sort
    filters: list[Filter]
    searches: list[Search]
