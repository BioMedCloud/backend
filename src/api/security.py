"""
Put code about specific scheme and encoding in this file, instead of router files.
"""
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Security, status
from fastapi.security import OAuth2PasswordBearer, SecurityScopes
from jose import JWTError, jwt
from pydantic import BaseModel, EmailStr, ValidationError

from src.config.settings import settings
from src.crud.user import get_user_by_email
from src.database.mysql import UserInfo
from src.schemas.common import BusinessException, ErrorMessageId, ErrorShowType

from .dependencies import DBDep

oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/auth/token",
    scopes={"users": "Manage users."}
)


class TokenData(BaseModel):
    """
    "By validating the data with Pydantic we can make sure that we have,
    for example, exactly a list of str with the scopes and a str with the username."
    That is, the purpose of using a schema here is validation, not encapsulation.
    """
    email: EmailStr
    scopes: list[str]


def encode_jwt(email: str, scopes: list[str], expires_delta: timedelta, secret: str):
    expire = datetime.utcnow() + expires_delta
    to_encode: dict = {
        # "sub" means the "subject" of the token
        "sub": email,
        "scopes": scopes,
        "exp": expire
    }
    encoded_jwt = jwt.encode(to_encode, secret, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt


def decode_jwt(token: str, secret: str) -> TokenData:
    payload = jwt.decode(token, secret, algorithms=[settings.JWT_ALGORITHM])
    # default value can be any invalid EmailStr, so that a ValidationError will be raised if `sub`` is missing
    email = payload.get("sub", "")
    scopes = payload.get("scopes", [])
    return TokenData(email=email, scopes=scopes)


def create_access_token(email: str, scopes: list[str]):
    return encode_jwt(email,
                      scopes,
                      timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES),
                      settings.JWT_ACCESS_TOKEN_SECRET)


async def get_current_user(security_scopes: SecurityScopes, token: Annotated[str, Depends(oauth2_scheme)], db: DBDep):
    if security_scopes.scopes:
        authenticate_value = f'Bearer scope="{security_scopes.scope_str}"'
    else:
        authenticate_value = "Bearer"
    credentials_exception = BusinessException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        id=ErrorMessageId.invalid_token,
        show_type=ErrorShowType.warn,
        headers={"WWW-Authenticate": authenticate_value},
    )
    try:
        token_data = decode_jwt(token, settings.JWT_ACCESS_TOKEN_SECRET)
    except (JWTError, ValidationError):
        raise credentials_exception
    user = get_user_by_email(db, token_data.email)
    if user is None:
        # token is valid but user doesn't exist (deleted), this should be an internal error
        raise credentials_exception
    for scope in security_scopes.scopes:
        if scope not in token_data.scopes:
            raise BusinessException(
                # 403 is more accurate here than 401 because the client's identity is known to the server
                status_code=status.HTTP_403_FORBIDDEN,
                id=ErrorMessageId.not_enough_permissions,
                headers={"WWW-Authenticate": authenticate_value},
            )
    return user


def check_compute_allowed(email: str) -> None:
    if not settings.can_use_compute(email):
        raise BusinessException(status_code=status.HTTP_403_FORBIDDEN, id=ErrorMessageId.compute_not_allowed)


UserDep = Annotated[UserInfo, Depends(get_current_user)]
AdminDep = Annotated[UserInfo, Security(get_current_user, scopes=["users"])]


def create_reset_password_token(email: str):
    return encode_jwt(email,
                      [],
                      timedelta(hours=settings.JWT_RESET_PWD_TOKEN_EXPIRE_HOURS),
                      settings.JWT_RESET_PWD_TOKEN_SECRET)


def get_email_by_reset_password_token(token: str):
    credentials_exception = BusinessException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        id=ErrorMessageId.invalid_token,
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        token_data = decode_jwt(token, settings.JWT_RESET_PWD_TOKEN_SECRET)
    except JWTError:
        raise credentials_exception
    return token_data.email
