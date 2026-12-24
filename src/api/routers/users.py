from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from loguru import logger
from sqlalchemy.orm import Session

from src.crud.user import (create_user_info, get_user_by_email,
                           get_users_and_total, update_password)
from src.crud.verification_code import (delete_register_email_verfication_code,
                                        get_register_email_verification_code)
from src.database.mysql import Role
from src.schemas.common import (BusinessException, BusinessExceptionContent,
                                ErrorMessageId, Filter, Search, SelectControl,
                                Sort, SortOrder, SuccessResponse)
from src.schemas.user import ChangePasswordFields, RegisFields
from src.schemas.user import UserInfo as UserInfoSchema
from src.schemas.user import UserList
from src.utils.string import verify_password

from ..dependencies import DBDep, PaginationDep
from ..security import AdminDep, UserDep

users_router = APIRouter(
    prefix="/api/users",
    tags=["users"]
)


async def create_user(db: Session, name: str, email: str, password: str):
    """
    Create a new user.
    """
    user_info = create_user_info(db, name, email, password, Role.user)
    await delete_register_email_verfication_code(email)
    logger.success(f"Created new user with id: {user_info.id}")


@users_router.post("",
                   responses={
                       status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
                       status.HTTP_409_CONFLICT: {"model": BusinessExceptionContent},
                   })
async def register(regis_fields: RegisFields, db: DBDep) -> SuccessResponse:
    # check verification code
    verification_code = await get_register_email_verification_code(email=regis_fields.email)
    if not verification_code:
        raise BusinessException(status_code=status.HTTP_401_UNAUTHORIZED,
                                id=ErrorMessageId.expired_verification_code)

    if verification_code != regis_fields.verification_code:
        raise BusinessException(status_code=status.HTTP_401_UNAUTHORIZED,
                                id=ErrorMessageId.invalid_verification_code)

    # check whether user already exists
    user = get_user_by_email(db, regis_fields.email)
    # it's preferred that a user with a registered email shouldn't proceed so far,
    # they shouldn't possess a valid verification code in the first place
    if user:
        raise BusinessException(status_code=status.HTTP_409_CONFLICT,
                                id=ErrorMessageId.email_already_registered)

    # create a new user
    await create_user(db=db,
                      name=regis_fields.name,
                      email=regis_fields.email,
                      password=regis_fields.password)
    return SuccessResponse(message="user registered successfully, please login")


@users_router.get('/me',
                  responses={
                      status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
                  },
                  # this is a case of "Data Filtering": the Pydantic schema includes fewer fields than the SQLAlchemy model
                  response_model=UserInfoSchema
                  )
async def me(user: UserDep):
    return user


@users_router.put('/me/password',
                  responses={
                      status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
                  })
async def change_password(fields: ChangePasswordFields, user: UserDep, db: DBDep) -> SuccessResponse:
    if not verify_password(fields.old_password, user.hashed_password):
        raise BusinessException(status_code=status.HTTP_401_UNAUTHORIZED, id=ErrorMessageId.incorrect_password)
    update_password(db, user, fields.new_password)
    return SuccessResponse(message="Password changed successfully")


async def get_select_control_for_users(
        pagination: PaginationDep,
        sort: Annotated[Sort | None, Depends(Sort.get_parse_dependency({"created_at", "updated_at"}))],
        roles: Annotated[list[Role], Query(alias="role")] = [],
        name: str = "",
        email: str = ""
) -> SelectControl:
    return SelectControl(pagination=pagination,
                         sort=sort or Sort(column="updated_at", order=SortOrder.desc),
                         filters=[Filter[Role](column="role", options=roles)],
                         searches=[Search(column="name", text=name), Search(column="email", text=email)])


@users_router.get("",
                  responses={
                      status.HTTP_204_NO_CONTENT: {"description": "No Users"},
                      status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
                      status.HTTP_403_FORBIDDEN: {"model": BusinessExceptionContent},
                  },
                  response_model=UserList
                  )
async def get_users(
        response: Response,
        admin: AdminDep,
        db: DBDep,
        select_control: Annotated[SelectControl, Depends(get_select_control_for_users)]
):
    users, total = get_users_and_total(db, select_control)
    if not users:
        response.status_code = status.HTTP_204_NO_CONTENT

    return {"data": users, "total": total}
