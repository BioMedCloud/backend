import re
from datetime import datetime
from enum import StrEnum
from typing import Any, List, Optional, Self

from sqlalchemy import BigInteger, ForeignKey, String, Text, create_engine
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    RelationshipProperty,
    declared_attr,
    mapped_column,
    relationship,
    sessionmaker,
)
from sqlalchemy.types import Enum as SAEnum
from sqlalchemy_utc import UtcDateTime, utcnow

from src.config.settings import settings
from src.utils.string import get_uuid

"""
The tables are defined using "Annotated Declarative Table" configuration.
"""

MYSQL_DATABASE_URL = (
    f"mysql+pymysql://{settings.MYSQL_USERNAME}:{settings.MYSQL_PASSWORD}"
    f"@{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/{settings.MYSQL_DATABASE}"
)

engine = create_engine(
    MYSQL_DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=1800,
    pool_size=10,
    max_overflow=20,
    pool_timeout=30,
    connect_args={
        "connect_timeout": 10,
        "read_timeout": 30,
        "write_timeout": 30,
    },
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
)


def camel_to_snake(name: str) -> str:
    """
    CamelCase to snake_case.
    """
    name = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()


class Base(DeclarativeBase):
    """
    Augmenting the base.
    """

    @declared_attr.directive
    def __tablename__(cls) -> str:
        """
        Set table's name automatically.
        """
        return camel_to_snake(cls.__name__)

    @classmethod
    def from_dto(cls: type[Self], dto: dict[str, Any]) -> Self:
        """
        Create an instance from a DTO (dictionary).
        Supports SQLAlchemy polymorphic models and nested relationship dicts.
        """
        mapper_args = getattr(cls, "__mapper_args__", {}) or {}

        if "polymorphic_on" in mapper_args:
            polymorphic_on = mapper_args["polymorphic_on"]

            polymorphic_key = None

            if isinstance(polymorphic_on, str):
                polymorphic_key = polymorphic_on
            else:
                polymorphic_key = getattr(polymorphic_on, "key", None)

                if polymorphic_key is None:
                    prop = getattr(polymorphic_on, "property", None)
                    polymorphic_key = getattr(prop, "key", None)

                if polymorphic_key is None:
                    columns = getattr(polymorphic_on, "columns", None)
                    if columns:
                        polymorphic_key = getattr(columns[0], "key", None)

                if polymorphic_key is None:
                    column = getattr(polymorphic_on, "column", None)
                    if column is not None:
                        polymorphic_key = getattr(column, "key", None) or getattr(column, "name", None)

            if polymorphic_key is None and hasattr(cls, "__table__"):
                for candidate in ("type", "kind", "algorithm_type"):
                    if candidate in cls.__table__.columns.keys():
                        polymorphic_key = candidate
                        break

            if polymorphic_key is None:
                raise ValueError(
                    f"Cannot resolve polymorphic field name for model {cls.__name__}"
                )

            polymorphic_identity = dto.get(polymorphic_key)
            if polymorphic_identity is None:
                raise ValueError(
                    f"Field '{polymorphic_key}' is required for polymorphic model {cls.__name__}"
                )

            polymorphic_map = cls.__mapper__.polymorphic_map

            subclass_mapper = polymorphic_map.get(polymorphic_identity)

            if subclass_mapper is None:
                for identity, mapper in polymorphic_map.items():
                    identity_value = getattr(identity, "value", identity)
                    dto_value = getattr(polymorphic_identity, "value", polymorphic_identity)
                    if identity_value == dto_value:
                        subclass_mapper = mapper
                        break

            if subclass_mapper is None:
                valid_identities = [str(k) for k in polymorphic_map.keys()]
                raise ValueError(
                    f"Unknown polymorphic identity '{polymorphic_identity}' for model "
                    f"{cls.__name__}. Valid values: {valid_identities}"
                )

            subclass = subclass_mapper.class_
            if subclass is not cls:
                return subclass.from_dto(dto)

        obj = cls()

        for key, value in dto.items():
            if isinstance(value, dict):
                relationship_attr = getattr(cls, key, None)
                if relationship_attr is None:
                    raise AttributeError(f"{cls.__name__} has no relationship attribute '{key}'")

                relationship_property: RelationshipProperty[Any] = relationship_attr.property
                relationship_class: type[Base] = relationship_property.mapper.class_
                relationship_obj: Base = relationship_class.from_dto(value)
                setattr(obj, key, relationship_obj)
            else:
                setattr(obj, key, value)

        return obj

    def update_from_dto(self, dto: dict[str, Any]) -> None:
        for key, value in dto.items():
            if isinstance(value, dict):
                relationship_obj = getattr(self, key, None)
                if relationship_obj is None:
                    relationship_property: RelationshipProperty[Any] = getattr(type(self), key).property
                    relationship_class: type[Base] = relationship_property.mapper.class_
                    setattr(self, key, relationship_class.from_dto(value))
                else:
                    relationship_obj.update_from_dto(value)
            else:
                if getattr(self, key, None) != value:
                    setattr(self, key, value)


class TimestampMixin:
    """
    `utcnow()` is a SQL expression, so the value is determined by the database.
    """

    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow())
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow(), onupdate=utcnow()
    )


class UUIDMixin:
    """
    Use a Python-executed function to generate UUID-like IDs.
    """

    id: Mapped[str] = mapped_column(String(255), primary_key=True, default=get_uuid)


class MetadataMixin:
    name: Mapped[str] = mapped_column(String(255))
    description: Mapped[Optional[str]] = mapped_column(String(255))


class Role(StrEnum):
    user = "USER"
    admin = "ADMIN"


class AlgorithmType(StrEnum):
    mock = "mock"
    two_d_gaussian = "two_d_gaussian"
    inspr_biplane = "inspr_biplane"
    resnet50 = "resnet50"
    spleen_seg = "spleen_seg"


class UserInfo(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "user_info"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[Role] = mapped_column(
        SAEnum(Role, name="role_enum", native_enum=False),
        default=Role.user,
        nullable=False,
    )

    configs: Mapped[list["SMLMConfig"]] = relationship(back_populates="owner")
    files: Mapped[list["File"]] = relationship(back_populates="owner")
    tasks: Mapped[list["Task"]] = relationship(back_populates="owner")


class SMLMConfig(UUIDMixin, MetadataMixin, TimestampMixin, Base):
    __tablename__ = "smlm_config"

    owner_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("user_info.id"),
        index=True,
        nullable=False,
    )
    owner: Mapped["UserInfo"] = relationship(back_populates="configs")

    type: Mapped[AlgorithmType] = mapped_column(
        SAEnum(AlgorithmType, name="smlm_config_type_enum", native_enum=False),
        nullable=False,
    )

    tasks: Mapped[list["Task"]] = relationship(back_populates="config")

    content: Mapped["ConfigContent"] = relationship(
        back_populates="config",
        uselist=False,
        cascade="all, delete-orphan",
        single_parent=True,
    )


class ConfigContent(UUIDMixin, Base):
    __tablename__ = "config_content"

    type: Mapped[AlgorithmType] = mapped_column(
        SAEnum(AlgorithmType, name="config_content_type_enum", native_enum=False),
        nullable=False,
    )

    config_id: Mapped[str] = mapped_column(
        ForeignKey("smlm_config.id"),
        nullable=False,
        unique=True,
    )

    config: Mapped["SMLMConfig"] = relationship(back_populates="content")

    __mapper_args__ = {
        "polymorphic_on": type,
        "polymorphic_identity": None,
    }


class Drive(StrEnum):
    google_drive = "GOOGLE_DRIVE"
    onedrive = "ONEDRIVE"
    sharepoint = "SHAREPOINT"
    dropbox = "DROPBOX"
    s3 = "S3"


class JobStatus(StrEnum):
    pending = "PENDING"
    queued = "QUEUED"
    running = "RUNNING"
    succeeded = "SUCCEEDED"
    failed = "FAILED"
    canceled = "CANCELED"


class File(UUIDMixin, MetadataMixin, TimestampMixin, Base):
    __tablename__ = "file"

    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_info.id"), index=True, nullable=False
    )
    owner: Mapped["UserInfo"] = relationship(back_populates="files")

    url: Mapped[str] = mapped_column("uri", Text, nullable=False)
    drive: Mapped[Drive] = mapped_column(
        "storage_provider",
        SAEnum(Drive, name="drive_enum", native_enum=False),
        default=Drive.google_drive,
        nullable=False,
    )
    format: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    size: Mapped[int] = mapped_column("size_bytes", BigInteger, default=0, nullable=False)

    jobs_as_input: Mapped[List["Task"]] = relationship(
        back_populates="input_file",
        foreign_keys=lambda: [Task.input_file_id],
    )
    jobs_as_output: Mapped[List["Task"]] = relationship(
        back_populates="output_file",
        foreign_keys=lambda: [Task.output_file_id],
    )


class Task(UUIDMixin, MetadataMixin, TimestampMixin, Base):
    __tablename__ = "task"

    owner_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("user_info.id"), index=True, nullable=False
    )
    owner: Mapped["UserInfo"] = relationship(back_populates="tasks")

    type: Mapped[Optional[AlgorithmType]] = mapped_column(
        SAEnum(AlgorithmType, name="task_type_enum", native_enum=False),
        nullable=True,
    )

    config_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("smlm_config.id"), nullable=True
    )
    config: Mapped[Optional["SMLMConfig"]] = relationship(back_populates="tasks")

    input_file_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("file.id"), nullable=True
    )
    input_file: Mapped[Optional["File"]] = relationship(
        back_populates="jobs_as_input",
        foreign_keys=[input_file_id],
    )

    output_file_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("file.id"), nullable=True
    )
    output_file: Mapped[Optional["File"]] = relationship(
        back_populates="jobs_as_output",
        foreign_keys=[output_file_id],
    )

    status: Mapped[Optional[str]] = mapped_column(
        String(32),
        default=JobStatus.pending.value,
        nullable=True,
    )
    priority: Mapped[int] = mapped_column(nullable=False, default=0)

    submitted_time: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)
    started_time: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)
    finished_time: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)

    job_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
