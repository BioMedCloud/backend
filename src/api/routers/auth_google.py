# backend/src/api/routers/auth_google.py
from __future__ import annotations

from pathlib import Path
from dotenv import load_dotenv

import os
from typing import Annotated, Any, Dict, Optional

import httpx
from fastapi import APIRouter, Cookie, HTTPException

from src.api.oauth import OAuthError, check_state, fail_login, finish_login, redirect_to_provider
from src.database.mysql import SessionLocal, Role, UserInfo
from src.crud.user import get_user_by_email

router = APIRouter(prefix="/api/auth", tags=["auth-google"])

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v3/userinfo"


def _load_env():
    cur = Path(__file__).resolve().parent
    for p in [cur] + list(cur.parents):
        cand = p / ".env"
        if cand.exists():
            load_dotenv(dotenv_path=cand, override=False)
            return


_load_env()


def _env(name: str, default: Optional[str] = None) -> str:
    v = os.environ.get(name, default)
    if v is None or v == "":
        raise RuntimeError(f"Missing env var: {name}")
    return v


async def _fetch_google_userinfo(code: str, redirect_uri: str) -> Dict[str, Any]:
    client_id = _env("GOOGLE_CLIENT_ID")
    client_secret = _env("GOOGLE_CLIENT_SECRET")

    # 1) code -> google access_token
    async with httpx.AsyncClient(timeout=20) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

    if token_resp.status_code != 200:
        raise OAuthError("the code could not be exchanged")

    access_token = token_resp.json().get("access_token")
    if not access_token:
        raise OAuthError("the code could not be exchanged")

    # 2) access_token -> userinfo
    async with httpx.AsyncClient(timeout=20) as client:
        user_resp = await client.get(
            GOOGLE_USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )

    if user_resp.status_code != 200:
        raise OAuthError("the profile could not be read")

    return user_resp.json()


def _get_or_create_user(google_user: Dict[str, Any]) -> UserInfo:
    """
    Ensure a local user exists for this google email.
    Uses existing CRUD get_user_by_email; if not found, creates a minimal user record.
    """
    email = google_user.get("email")
    if not email:
        raise OAuthError("Google userinfo missing email")

    db = SessionLocal()
    try:
        user = get_user_by_email(db, email=email)
        if user:
            return user

        default_role = None
        for cand in ("USER", "user", "NORMAL", "normal", "DEFAULT", "default", "MEMBER", "member", "GUEST", "guest"):
            if hasattr(Role, cand):
                default_role = getattr(Role, cand)
                break
        if default_role is None:
            default_role = list(Role)[0]

        payload = {}

        if hasattr(UserInfo, "email"):
            payload["email"] = email
        elif hasattr(UserInfo, "username"):
            payload["username"] = email
        else:
            raise HTTPException(status_code=500, detail="UserInfo has no email/username field")

        name_val = google_user.get("name") or email.split("@")[0]
        if hasattr(UserInfo, "name"):
            payload["name"] = name_val
        elif hasattr(UserInfo, "full_name"):
            payload["full_name"] = name_val
        elif hasattr(UserInfo, "display_name"):
            payload["display_name"] = name_val

        if hasattr(UserInfo, "role"):
            payload["role"] = default_role

        for pwd_field in ("hashed_password", "password", "password_digest", "password_encrypted", "pwd_hash", "passwordHash"):
            if hasattr(UserInfo, pwd_field):
                payload[pwd_field] = "__google_oauth__"
                break
            
        user = UserInfo(**payload)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user  

    finally:
        db.close()


@router.get("/google/login")
async def google_login():
    """
    Frontend clicks Google icon -> hit this endpoint -> redirect to Google.
    """
    return redirect_to_provider("google", GOOGLE_AUTH_URL, {
        "client_id": _env("GOOGLE_CLIENT_ID"),
        "redirect_uri": _env("GOOGLE_REDIRECT_URI"),
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
    })


@router.get("/google/callback")
async def google_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    expected_state: Annotated[Optional[str], Cookie(alias="oauth_state_google")] = None,
):
    """
    Google redirects here with ?code=...&state=..., or with ?error=... if the user cancelled the login.
    See `src/api/oauth.py` for how the login is completed.
    """
    try:
        check_state(state, expected_state)
        if not code:
            raise OAuthError("no code was returned, the login may have been cancelled")
        google_user = await _fetch_google_userinfo(code=code, redirect_uri=_env("GOOGLE_REDIRECT_URI"))
        if google_user.get("email_verified") not in (True, "true"):
            raise OAuthError("the email is not verified by Google")
        user = _get_or_create_user(google_user)
        return await finish_login("google", user.email)
    except (OAuthError, HTTPException, httpx.HTTPError) as e:
        return fail_login("google", e)
