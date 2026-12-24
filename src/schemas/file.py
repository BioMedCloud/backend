from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.database.mysql import Drive

from .common import PaginationList


class Description(BaseModel):
    description: Annotated[str | None, Field(max_length=255)] = ""


class Name(BaseModel):
    name: Annotated[str, Field(max_length=255)]


class FileInputFields(BaseModel):
    uri: Annotated[str | None, Field(default=None, min_length=1)] = None
    url: Annotated[str | None, Field(default=None, min_length=1)] = None
    description: str | None = None

    model_config = ConfigDict(populate_by_name=True)

    @model_validator(mode="after")
    def validate_location_fields(self):
        if not self.uri and not self.url:
            raise ValueError("Either 'url' or 'uri' is required")
        return self

    @field_validator("uri")
    @classmethod
    def validate_uri(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        if v.startswith(("s3://", "http://", "https://")):
            return v
        raise ValueError("uri must start with s3://, http://, or https://")

    @field_validator("url")
    @classmethod
    def validate_url(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            return None
        if v.startswith(("s3://", "http://", "https://")):
            return v
        raise ValueError("url must start with s3://, http://, or https://")


def resolve_storage_url(input_fields: FileInputFields) -> str:
    if input_fields.url:
        return input_fields.url.strip()
    if input_fields.uri:
        return input_fields.uri.strip()
    raise ValueError("Either 'url' or 'uri' is required")


class FileDriveFields(Name):
    drive: Drive
    size: int


class FileCreateFields(FileDriveFields, Description):
    url: Annotated[str, Field(min_length=1)]


class FileUpdateFields(Description, Name):
    ...


class FileCombinedFields(FileInputFields, FileDriveFields):
    ...


class FileItem(FileCombinedFields):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: str
    created_at: datetime
    official_tags: list[str] = Field(default_factory=list)


FileList = PaginationList[FileItem]
