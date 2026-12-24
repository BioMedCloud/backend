"""
To add a new algorithm, create a new JSON file in `src/algorithms/`.
For each JSON file, this tool creates a Pydantic schema and a SQLAlchemy table.
"""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import (BaseModel, ConfigDict, Field, create_model,
                      model_validator)
from sqlalchemy import Float, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from src.database.mysql.base import AlgorithmType, ConfigContent

ALGS_DIR = Path("src/algorithms/")


class ParamType(StrEnum):
    float = "float"
    int = "int"


PYTHON_TYPES: dict[ParamType, type] = {
    ParamType.float: float,
    ParamType.int: int,
}


SQLA_TYPES: dict[ParamType, Any] = {
    ParamType.float: Float,
    ParamType.int: Integer,
}


class ParamDefinition(BaseModel):
    """
    Don't use `ConfigDict(strict=True)`,
    because input to `type` is a str that needs to be transformed to Enum.
    """
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
    required: bool
    type: ParamType
    default: int | float | None = None
    # Currently every parameter has min and max.
    min: int | float
    max: int | float

    @model_validator(mode="after")
    def check_default_and_bounds(self) -> "ParamDefinition":
        if self.min >= self.max:
            raise ValueError(f"Min {self.min} must be less than max {self.max}")
        if self.required and self.default is not None:
            raise ValueError("Required param must not have a default")
        if self.default is not None and not (self.min <= self.default <= self.max):
            raise ValueError(
                f"Default {self.default} is not between min {self.min} and max {self.max}"
            )
        return self


class Algorithm(BaseModel):
    id: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
    params: Annotated[list[ParamDefinition], Field(min_length=1)]


def _pydantic_field(param: ParamDefinition) -> Any:
    """Return annotated type and optionally default value."""
    python_type = PYTHON_TYPES[param.type]
    constraints: dict[str, Any] = {}

    constraints["ge"] = param.min
    constraints["le"] = param.max

    annotated_type = Annotated[python_type, Field(**constraints)] if constraints else python_type

    if param.required:
        return annotated_type
    if param.default is not None:
        return (annotated_type, param.default)
    return (Optional[annotated_type], None)


def _build_pydantic_models(alg: Algorithm) -> type[BaseModel]:
    """
    Use Pydantic's dynamic model creation.
    """
    fields: dict[str, Any] = {
        "type": Literal[alg.id],
    }
    for param in alg.params:
        fields[param.id] = _pydantic_field(param)

    model_name = _snake_to_pascal_case(alg.id) + "ConfigContent"
    return create_model(
        model_name,
        __config__=ConfigDict(from_attributes=True),
        **fields,
    )


def _build_sqla_models(alg: Algorithm) -> type[ConfigContent]:
    class_name = _snake_to_pascal_case(alg.id) + "ConfigContent"
    table_name = f"{alg.id}_config_content"

    attrs: dict[str, Any] = {
        "__tablename__": table_name,
        "__mapper_args__": {"polymorphic_identity": AlgorithmType(alg.id)},
        "__module__": __name__,
        "id": mapped_column(ForeignKey("config_content.id"), primary_key=True),
    }

    annotations: dict[str, Any] = {
        "id": Mapped[str],
    }

    for param in alg.params:
        python_type = PYTHON_TYPES[param.type]
        sqla_type = SQLA_TYPES[param.type]

        nullable = (not param.required and param.default is None)

        if nullable:
            annotations[param.id] = Mapped[Optional[python_type]]
            attrs[param.id] = mapped_column(
                sqla_type,
                nullable=True,
            )
        elif param.default is not None:
            annotations[param.id] = Mapped[python_type]
            attrs[param.id] = mapped_column(
                sqla_type,
                nullable=False,
                default=param.default,
            )
        else:
            annotations[param.id] = Mapped[python_type]
            attrs[param.id] = mapped_column(
                sqla_type,
                nullable=False,
            )

    attrs["__annotations__"] = annotations

    return type(class_name, (ConfigContent,), attrs)


def _snake_to_pascal_case(algo_id: str) -> str:
    """
    Example: 'two_d_gaussian' to 'TwoDGaussian'.
    """
    return "".join(word.capitalize() for word in algo_id.split("_"))


class AlgorithmRegistry:
    def __init__(self):
        self.pydantic_models: dict[str, type[BaseModel]] = {}
        self._sqla_models: dict[str, type[ConfigContent]] = {}
        self._build_models()

    def _build_models(self) -> None:
        for file_path in sorted(ALGS_DIR.glob("*.json")):
            raw = json.loads(file_path.read_text())
            alg = Algorithm.model_validate(raw)

            self.pydantic_models[alg.id] = _build_pydantic_models(alg)
            self._sqla_models[alg.id] = _build_sqla_models(alg)

    def config_content_pydantic_union(self) -> Any:
        """
        Return a Pydantic discriminated union type.
        It's the union of all the config contents.
        """
        members = list(self.pydantic_models.values())
        if len(members) == 1:
            return members[0]
        union = Union[tuple(members)]
        return Annotated[union, Field(discriminator="type")]


# Singleton
algorithm_registry = AlgorithmRegistry()
