from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic_core import PydanticUndefined
from sqlalchemy.orm import Session

from src.crud.config import create_config as create_config_row
from src.crud.config import delete_config as delete_config_row
from src.crud.config import (get_configs_and_total_with_owner_info,
                             get_owned_configs_and_total, is_config_owned)
from src.crud.config import update_config as update_config_row
from src.database.mysql import AlgorithmType, UserInfo
from src.schemas.common import (BusinessException, BusinessExceptionContent,
                                ErrorMessageId, Filter, Search, SelectControl,
                                Sort, SortOrder)
from src.schemas.config import (ConfigFields, ConfigItem,
                                ConfigItemWithOwnerInfo, ConfigList,
                                ConfigWithOwnerInfoList)
from src.utils.algorithm_registry import algorithm_registry

from ..dependencies import DBDep, PaginationDep
from ..security import AdminDep, UserDep

configs_router = APIRouter(
    prefix="/api/configs",
    tags=["configs"],
)


def _algorithm_id(value: Any) -> str:
    """
    Normalize AlgorithmType / enum / str to plain algorithm id string.
    """
    if hasattr(value, "value"):
        return value.value
    return str(value)
    

def _build_content_dict_from_orm(config_obj: Any) -> dict[str, Any]:
    alg_id = _algorithm_id(config_obj.type)
    model_cls = algorithm_registry.pydantic_models[alg_id]

    content_obj = getattr(config_obj, "content", None)

    content: dict[str, Any] = {"type": alg_id}

    for field_name, field in model_cls.model_fields.items():
        if field_name == "type":
            continue

        value = None

        if content_obj and hasattr(content_obj, field_name):
            value = getattr(content_obj, field_name)
        elif field.default is not PydanticUndefined:
            value = field.default

        # compatibility for old records
        if field_name == "biplane_distance" and value is None:
            value = 0.0

        # (2 to 4 are valid for `two_d_gaussian`)
        if alg_id == AlgorithmType.inspr_biplane and field_name == "subregion_size" and value is not None and value < 5:
            value = 11

        content[field_name] = value

    return content


def _to_config_item(config_obj: Any) -> ConfigItem:
    return ConfigItem(
        id=config_obj.id,
        type=config_obj.type,
        content=_build_content_dict_from_orm(config_obj),
        name=config_obj.name,
        description=config_obj.description,
        created_at=config_obj.created_at,
        updated_at=config_obj.updated_at,
    )


def _to_config_item_with_owner_info(config_obj: Any) -> ConfigItemWithOwnerInfo:
    return ConfigItemWithOwnerInfo(
        id=config_obj.id,
        type=config_obj.type,
        content=_build_content_dict_from_orm(config_obj),
        name=config_obj.name,
        description=config_obj.description,
        created_at=config_obj.created_at,
        updated_at=config_obj.updated_at,
        owner_id=config_obj.owner_id,
        owner_name=config_obj.owner_name,
    )


@configs_router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
    },
    response_model=ConfigItem,
)
async def create_config(
    config_fields: ConfigFields,
    user: UserDep,
    db: DBDep,
):
    config = create_config_row(db, user.id, config_fields)
    return _to_config_item(config)


async def get_select_control_for_configs(
    pagination: PaginationDep,
    # note that in Python, when None is passed as an argument, default argument will not be used
    sort: Annotated[
        Sort | None,
        Depends(Sort.get_parse_dependency({"created_at", "updated_at"})),
    ],
    # type is (sort of) reserved in Python, so avoid using it
    types: Annotated[list[AlgorithmType], Query(alias="type")] = [],
    name: str = "",
) -> SelectControl:
    """
    About using async or sync: in FastAPI tutorial, the example function "common_parameters" uses async.
    Also, according to https://fastapi.tiangolo.com/tutorial/dependencies/#to-async-or-not-to-async,
    it doesn't matter and FastAPI will know what to do.
    """
    return SelectControl(
        pagination=pagination,
        sort=sort or Sort(column="updated_at", order=SortOrder.desc),
        filters=[Filter[AlgorithmType](column="type", options=types)],
        searches=[Search(column="name", text=name)],
    )


@configs_router.get(
    "",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No Configs"},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
    },
    # let Pydantic transform the return value (a dictionary or a database object) into Pydantic model
    response_model=ConfigList,
)
async def get_configs(
    response: Response,
    user: UserDep,
    db: DBDep,
    select_control: Annotated[SelectControl, Depends(get_select_control_for_configs)],
):
    configs, total = get_owned_configs_and_total(db, user.id, select_control)

    if not configs:
        # "For empty sets, such as a response to a filtered request with no items,
        # the status code should still be 204 (No Content), not 200 (OK)."
        response.status_code = status.HTTP_204_NO_CONTENT
        return {"data": [], "total": total}

    items = [_to_config_item(cfg) for cfg in configs]
    return {"data": items, "total": total}


@configs_router.get(
    "/all",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No Configs"},
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
    },
    response_model=ConfigWithOwnerInfoList,
)
async def get_admin_configs(
    response: Response,
    admin: AdminDep,
    db: DBDep,
    select_control: Annotated[SelectControl, Depends(get_select_control_for_configs)],
):
    configs, total = get_configs_and_total_with_owner_info(db, select_control)

    if not configs:
        response.status_code = status.HTTP_204_NO_CONTENT
        return {"data": [], "total": total}

    items = [_to_config_item_with_owner_info(cfg) for cfg in configs]
    return {"data": items, "total": total}


@configs_router.put(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    response_model=ConfigItem,
)
async def update_config(
    id: str,
    config_fields: ConfigFields,
    user: UserDep,
    db: DBDep,
):
    if not is_config_owned(db, id, user.id):
        # MDN documentation for 403: "Unlike 401 Unauthorized, the client's identity is known to the server."
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_config,
        )

    config = update_config_row(db, id, config_fields)
    return _to_config_item(config)


def check_and_delete_config(id: str, user: UserInfo, db: Session):
    if not is_config_owned(db, id, user.id):
        raise BusinessException(
            status_code=status.HTTP_403_FORBIDDEN,
            id=ErrorMessageId.not_own_config,
        )
    delete_config_row(db, id)


@configs_router.delete(
    "/{id}",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_config(
    id: str,
    user: UserDep,
    db: DBDep,
) -> None:
    check_and_delete_config(id, user, db)


@configs_router.delete(
    "",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
        status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
    },
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_configs(
    # the function parameter is named in plural form because it's a list
    ids: Annotated[list[str], Query(alias="id")],
    user: UserDep,
    db: DBDep,
) -> None:
    for id in ids:
        check_and_delete_config(id, user, db)
