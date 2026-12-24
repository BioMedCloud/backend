# backend/src/api/routers/auth_github.py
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

router = APIRouter(prefix="/api/auth", tags=["auth-github"])

GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
GITHUB_EMAILS_URL = "https://api.github.com/user/emails"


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


def _pick_verified_email(profile_email: Optional[str], emails: Any) -> Optional[str]:
    """
    Accept only emails that GitHub has verified, otherwise someone could log in as the owner of another email.
    Prefer the public profile email, then the primary one.
    """
    if not isinstance(emails, list):
        return None
    verified = [e for e in emails if e.get("verified") is True and e.get("email")]
    for e in verified:
        if profile_email and e["email"].lower() == profile_email.lower():
            return e["email"]
    for e in verified:
        if e.get("primary"):
            return e["email"]
    return verified[0]["email"] if verified else None


async def _fetch_github_profile_and_email(code: str, redirect_uri: str) -> Dict[str, Any]:
    client_id = _env("GITHUB_CLIENT_ID")
    client_secret = _env("GITHUB_CLIENT_SECRET")

    # 1) code -> access_token
    async with httpx.AsyncClient(timeout=20) as client:
        token_resp = await client.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
            },
            headers={"Accept": "application/json"},
        )

    if token_resp.status_code != 200:
        raise OAuthError("the code could not be exchanged")

    token_json = token_resp.json()
    access_token = token_json.get("access_token")
    if not access_token:
        raise OAuthError("the code could not be exchanged")

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json",
    }

    # 2) access_token -> user profile
    async with httpx.AsyncClient(timeout=20) as client:
        user_resp = await client.get(GITHUB_USER_URL, headers=headers)
    if user_resp.status_code != 200:
        raise OAuthError("the profile could not be read")

    gh_user = user_resp.json()

    # 3) verified email
    async with httpx.AsyncClient(timeout=20) as client:
        emails_resp = await client.get(GITHUB_EMAILS_URL, headers=headers)
    if emails_resp.status_code != 200:
        raise OAuthError("the emails could not be read")

    email = _pick_verified_email(gh_user.get("email"), emails_resp.json())
    if not email:
        raise OAuthError("No verified GitHub email available")

    gh_user["resolved_email"] = email
    return gh_user


def _get_or_create_user(gh_user: Dict[str, Any]) -> UserInfo:
    """
    Match auth_google.py behavior:
    - Ensure a local user exists for this github email.
    - If not found, create a minimal user record.
    """
    email = gh_user.get("resolved_email")
    if not email:
        raise OAuthError("GitHub userinfo missing email")

    db = SessionLocal()
    try:
        user = get_user_by_email(db, email=email)
        if user:
            return user

        # Pick a default role
        default_role = None
        for cand in ("USER", "user", "NORMAL", "normal", "DEFAULT", "default", "MEMBER", "member", "GUEST", "guest"):
            if hasattr(Role, cand):
                default_role = getattr(Role, cand)
                break
        if default_role is None:
            default_role = list(Role)[0]

        payload: Dict[str, Any] = {}

        # email field
        if hasattr(UserInfo, "email"):
            payload["email"] = email
        elif hasattr(UserInfo, "username"):
            payload["username"] = email
        else:
            raise HTTPException(status_code=500, detail="UserInfo has no email/username field")

        # name field
        name_val = gh_user.get("name") or gh_user.get("login") or email.split("@")[0]
        if hasattr(UserInfo, "name"):
            payload["name"] = name_val
        elif hasattr(UserInfo, "full_name"):
            payload["full_name"] = name_val
        elif hasattr(UserInfo, "display_name"):
            payload["display_name"] = name_val

        # role
        if hasattr(UserInfo, "role"):
            payload["role"] = default_role

        # password placeholder
        for pwd_field in ("hashed_password", "password", "password_digest", "password_encrypted", "pwd_hash", "passwordHash"):
            if hasattr(UserInfo, pwd_field):
                payload[pwd_field] = "__github_oauth__"
                break

        user = UserInfo(**payload)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    finally:
        db.close()


@router.get("/github/login")
async def github_login():
    """
    Frontend clicks GitHub icon -> hit this endpoint -> redirect to GitHub.
    """
    return redirect_to_provider("github", GITHUB_AUTHORIZE_URL, {
        "client_id": _env("GITHUB_CLIENT_ID"),
        "redirect_uri": _env("GITHUB_REDIRECT_URI"),
        "response_type": "code",
        "scope": "read:user user:email",
    })


@router.get("/github/callback")
async def github_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    expected_state: Annotated[Optional[str], Cookie(alias="oauth_state_github")] = None,
):
    """
    GitHub redirects here with ?code=...&state=..., or with ?error=... if the user cancelled the login.
    See `src/api/oauth.py` for how the login is completed.
    """
    try:
        check_state(state, expected_state)
        if not code:
            raise OAuthError("no code was returned, the login may have been cancelled")
        github_user = await _fetch_github_profile_and_email(code=code, redirect_uri=_env("GITHUB_REDIRECT_URI"))
        user = _get_or_create_user(github_user)
        return await finish_login("github", user.email)
    except (OAuthError, HTTPException, httpx.HTTPError) as e:
        return fail_login("github", e)
