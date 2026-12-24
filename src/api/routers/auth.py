from typing import Annotated, Optional, Union
from urllib.parse import quote

from fastapi import (APIRouter, BackgroundTasks, Body, Cookie, Depends,
                     HTTPException, Query, Response, status)
from fastapi.security import OAuth2PasswordRequestForm
from loguru import logger
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from src.api.oauth import (COOKIE_PATH, TICKET_COOKIE, delete_auth_cookie,
                           redeem_ticket, set_auth_cookie)
from src.config.settings import settings
from src.crud.user import get_user_by_email, update_password_by_email
from src.crud.verification_code import set_register_email_verification_code
from src.database.mysql import Role, UserInfo
from src.schemas.auth import Token
from src.schemas.common import (BusinessException, BusinessExceptionContent,
                                ErrorMessageId, SuccessResponse)
from src.schemas.user import ResetPasswordFields
from src.utils.email import render_and_send_email
from src.utils.string import generate_verification_code, verify_password

from ..dependencies import DBDep
from ..security import (UserDep, create_access_token,
                        create_reset_password_token,
                        get_email_by_reset_password_token)

auth_router = APIRouter(
    prefix="/api/auth",
    tags=["auth"]
)


def authenticate_user(db: Session, email: str, password: str) -> UserInfo | None:
    """
    Doesn't distinguish between unregistered email and wrong password.
    This ambiguous response can help protect confidentiality of membership.
    """
    user = get_user_by_email(db, email)
    if not user:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


def available_scopes(role: Role) -> set[str]:
    match role:
        case Role.user: return set()
        case Role.admin: return {"users"}


@auth_router.post("/token",
                  responses={status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent}})
async def login(
    response: Response,
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    db: DBDep
) -> Token:
    email = form_data.username
    password = form_data.password
    requested_scopes = set(form_data.scopes)

    user = authenticate_user(db, email, password)
    if not user:
        raise BusinessException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            id=ErrorMessageId.login_incorrect_credentials
        )

    scopes = requested_scopes & available_scopes(user.role)
    access_token = create_access_token(email=user.email, scopes=list(scopes))

    set_auth_cookie(response, "access_token", access_token, path="/")

    return Token(access_token=access_token, token_type="bearer")


@auth_router.post("/oauth/token",
                  responses={status.HTTP_401_UNAUTHORIZED: {"description": "Invalid or expired login ticket"}})
async def exchange_oauth_ticket(
    response: Response,
    ticket: Annotated[Optional[str], Cookie(alias=TICKET_COOKIE, include_in_schema=False)] = None,
) -> Token:
    """
    Complete a Google or GitHub login: exchange the single-use ticket in the cookie for an access token.
    """
    email = await redeem_ticket(ticket)
    access_token = create_access_token(email=email, scopes=[])

    delete_auth_cookie(response, TICKET_COOKIE, path=COOKIE_PATH)
    set_auth_cookie(response, "access_token", access_token, path="/")

    return Token(access_token=access_token, token_type="bearer")


@auth_router.post('/logout',
                  responses={
                      status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent},
                  })
async def logout(response: Response, user: UserDep) -> SuccessResponse:
    delete_auth_cookie(response, "access_token", path="/")
    return SuccessResponse(message="logout success")


class RegisterEmailVerficationContext(BaseModel):
    """
    Reason for using Pydantic model here is not data validation,
    since the data have already been validated.
    The reason is to provide a readable and neat definition of the context
    and a easy way to generate a dict.
    This method is better than writing a dict, which is prone to typos in strings. 
    """
    user_email: str
    verification_code: str
    expire_minutes: int


class EmailVerificationRequest(BaseModel):
    email: EmailStr


OAUTH_PASSWORD_MARKERS = {"__google_oauth__", "__github_oauth__"}


@auth_router.post("/email-verification")
async def send_email_verification(
    payload: Annotated[Union[EmailVerificationRequest, EmailStr], Body(...)],
    db: DBDep,
    email_q: Optional[EmailStr] = Query(default=None, alias="email"),
) -> SuccessResponse:
    if email_q:
        email = str(email_q)
    elif isinstance(payload, EmailVerificationRequest):
        email = payload.email
    else:
        email = str(payload)

    email = email.strip().lower()

    user = get_user_by_email(db, email)
    if user:
        hp = (getattr(user, "hashed_password", None) or "").strip()

        if hp in OAUTH_PASSWORD_MARKERS:
            provider = "Google" if hp == "__google_oauth__" else "GitHub"
            raise HTTPException(
                status_code=409,
                detail=f"Email already registered via {provider}. Please use {provider} login."
            )

        raise HTTPException(
            status_code=409,
            detail="Account already exists. Please login."
        )

    verification_code = generate_verification_code()

    await set_register_email_verification_code(
        email=email,
        code=verification_code,
        expire_seconds=settings.EMAIL_VERIFICATION_CODE_EXPIRE_MINUTES * 60,
    )

    context = RegisterEmailVerficationContext(
        user_email=email,
        verification_code=verification_code,
        expire_minutes=settings.EMAIL_VERIFICATION_CODE_EXPIRE_MINUTES,
    )

    try:
        render_and_send_email(
            user_email=email,
            subject="BioMedCloud Registration Email Verification",
            template_file_name="register_email_verification.html",
            context=context.model_dump(),
        )
    except Exception as e:
        # the message of the exception may contain the email address, so neither log nor propagate it
        logger.error(f"Failed to send the verification email: {type(e).__name__}")
        raise HTTPException(status_code=500, detail="Failed to send the verification email") from None

    return SuccessResponse(message="email verification sent successfully")


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordEmailContext(BaseModel):
    user_email: EmailStr
    link: str
    expire_hours: int


def send_reset_password_email(email: str):
    token = create_reset_password_token(email)
    link = (
        f"{settings.get_frontend_url()}{settings.FRONTEND_RESET_PWD_PATH}"
        f"?reset_token={quote(token, safe='')}"
    )

    context = ResetPasswordEmailContext(
        user_email=email,
        link=link,
        expire_hours=settings.JWT_RESET_PWD_TOKEN_EXPIRE_HOURS,
    )

    try:
        render_and_send_email(
            email,
            "Reset Password",
            "reset_password.html",
            context.model_dump(),
        )
    except Exception as e:
        # the message of the exception may contain the email address
        logger.error(f"Failed to send the email for resetting password: {type(e).__name__}")


@auth_router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    background_tasks: BackgroundTasks,
    db: DBDep,
) -> SuccessResponse:
    email = payload.email.strip().lower()

    user = get_user_by_email(db, email)

    if user:
        hp = (getattr(user, "hashed_password", None) or "").strip()
        if hp in OAUTH_PASSWORD_MARKERS:
            logger.info("forgot password: oauth account, skip sending")
        else:
            background_tasks.add_task(send_reset_password_email, email)
    else:
        logger.debug("forgot password: email not registered")

    return SuccessResponse(message="email for resetting password sent successfully")


@auth_router.post(
    "/reset-password",
    responses={status.HTTP_401_UNAUTHORIZED: {"model": BusinessExceptionContent}},
)
async def reset_password(reset_password_fields: ResetPasswordFields, db: DBDep) -> SuccessResponse:
    try:
        email = get_email_by_reset_password_token(reset_password_fields.token)
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

    if not email:
        raise HTTPException(status_code=401, detail="Invalid token")

    update_password_by_email(db, email, reset_password_fields.password)
    return SuccessResponse(message="reset password successfully")
