"""
Steps shared by the Google and GitHub logins:

1. `/api/auth/{provider}/login` stores a random `state` in an HttpOnly cookie and sends it to the provider.
2. `/api/auth/{provider}/callback` accepts the response only if its `state` equals the one in the cookie,
    so that nobody can be logged in to someone else's account by opening a prepared link.
3. The callback stores a single-use ticket in another HttpOnly cookie and redirects to the frontend.
4. The frontend exchanges the ticket for an access token with `POST /api/auth/oauth/token`.

The access token is therefore never part of a URL, where it could end up in logs, history or `Referer` headers.
The cookies work only if the browser reaches the login and callback endpoints through the same host as the frontend.
"""
import hashlib
import os
import secrets
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import HTTPException, status
from fastapi.responses import RedirectResponse, Response
from loguru import logger

from src.config.settings import settings
from src.crud.oauth_ticket import pop_oauth_ticket, set_oauth_ticket

COOKIE_PATH = "/api/auth"
STATE_EXPIRE_SECONDS = 10 * 60
TICKET_COOKIE = "oauth_ticket"
TICKET_EXPIRE_SECONDS = 60


class OAuthError(Exception):
    """The message is logged, so it must not contain tokens, emails or responses of the provider."""


def set_auth_cookie(response: Response, key: str, value: str, path: str, max_age: int | None = None) -> None:
    response.set_cookie(key, value, max_age=max_age, path=path, httponly=True, samesite="lax",
                        secure=settings.is_cookie_secure())


def delete_auth_cookie(response: Response, key: str, path: str) -> None:
    response.delete_cookie(key, path=path, httponly=True, samesite="lax", secure=settings.is_cookie_secure())


def _state_cookie(provider: str) -> str:
    return f"oauth_state_{provider}"


def _hash(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


def redirect_to_provider(provider: str, authorize_url: str, params: dict[str, str]) -> RedirectResponse:
    state = secrets.token_urlsafe(24)
    response = RedirectResponse(f"{authorize_url}?{urlencode({**params, 'state': state})}")
    set_auth_cookie(response, _state_cookie(provider), state, COOKIE_PATH, STATE_EXPIRE_SECONDS)
    return response


def check_state(state: str | None, expected: str | None) -> None:
    if not state or not expected or not secrets.compare_digest(state.encode(), expected.encode()):
        raise OAuthError("state is missing or does not match")


def redirect_to_frontend(provider: str, result: str) -> RedirectResponse:
    frontend_url = os.environ.get("FRONTEND_REDIRECT_URL") or "http://localhost:8000/user/login"
    parts = urlsplit(frontend_url)
    query = urlencode([*parse_qsl(parts.query), ("oauth", result)])
    response = RedirectResponse(urlunsplit(parts._replace(query=query)))
    delete_auth_cookie(response, _state_cookie(provider), COOKIE_PATH)
    return response


async def finish_login(provider: str, email: str) -> RedirectResponse:
    ticket = secrets.token_urlsafe(32)
    # only the hash is stored, so the content of Redis can't be used to log in
    if not await set_oauth_ticket(_hash(ticket), email, TICKET_EXPIRE_SECONDS):
        raise OAuthError("the ticket could not be stored")
    response = redirect_to_frontend(provider, "success")
    set_auth_cookie(response, TICKET_COOKIE, ticket, COOKIE_PATH, TICKET_EXPIRE_SECONDS)
    return response


def fail_login(provider: str, error: Exception) -> RedirectResponse:
    # the message of other exceptions may contain responses of the provider
    reason = str(error) if isinstance(error, OAuthError) else type(error).__name__
    logger.warning(f"{provider} login failed: {reason}")
    return redirect_to_frontend(provider, "error")


async def redeem_ticket(ticket: str | None) -> str:
    """
    Return the email of the user the ticket was issued to. A ticket can be used only once.
    """
    email = await pop_oauth_ticket(_hash(ticket)) if ticket else None
    if not email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired login ticket")
    return email
