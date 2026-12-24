from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from src.database.mysql import Role
from src.schemas.common import PaginationList, TimestampMixin

PASSWORD_PATTERN = "^(?![A-z0-9]+$)(?=.[^%&',;=?$\x22])(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9]).{8,20}$"
# username can only contain Chinese/English characters and digits
USERNAME_PATTERN = r"^[\u4e00-\u9fa5a-zA-Z0-9 _.\-]+$"


class PasswordModel(BaseModel):
    # python-re supports regex features like look-around which is needed here
    model_config = ConfigDict(regex_engine='python-re')
    password: Annotated[str, Field(pattern=PASSWORD_PATTERN)]


class RegisFields(PasswordModel):
    name: Annotated[str, Field(pattern=USERNAME_PATTERN)]
    email: EmailStr
    verification_code: str


class UserInfo(BaseModel):
    name: Annotated[str, Field(pattern=USERNAME_PATTERN)]
    id: str
    email: EmailStr
    role: Role


class ResetPasswordFields(PasswordModel):
    token: str


class ChangePasswordFields(BaseModel):
    model_config = ConfigDict(regex_engine='python-re')
    # no need to check the pattern when verifying password
    old_password: str
    new_password: Annotated[str, Field(pattern=PASSWORD_PATTERN)]


class UserFull(UserInfo, TimestampMixin):
    pass


UserList = PaginationList[UserFull]


class TstAccount(BaseModel):
    """
    Avoid using the prefix "Test" because that Pytest would try to collect it as a test class.
    """
    name: str
    email: str
    password: str
    role: Role = Role.user
