from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone

import boto3
import jwt
from boto3.session import Config
from fastapi import APIRouter, Cookie, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from src.api.security import check_compute_allowed
from src.config.settings import settings
from src.database.mysql import SessionLocal

router = APIRouter(prefix="/api/datasets", tags=["datasets"])

BUCKET = os.getenv("BIOMEDCLOUD_DATASET_BUCKET", "biomedcloud-dataset")
PREFIX = os.getenv("BIOMEDCLOUD_DATASET_PREFIX", "uploads/")
REGION = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION") or "us-east-2"

s3 = boto3.client("s3", region_name=REGION, config=Config(s3={"addressing_style": "virtual"}))


def _sanitize_filename(name: str) -> str:
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._\-()+\[\] ]+", "_", name).strip().replace(" ", "_")
    return name or "dataset.bin"


def _sanitize_subdir(subdir: str) -> str:
    subdir = subdir.replace("\\", "/").strip().strip("/")
    parts = [p for p in subdir.split("/") if p and p not in (".", "..")]
    safe_parts = [re.sub(r"[^A-Za-z0-9._\-]+", "_", p) for p in parts]
    return "/".join([p for p in safe_parts if p])


def _extract_bearer(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
        return parts[1].strip()
    return None


def _pick_token(
    authorization: str | None,
    access_token_cookie: str | None,
    authorization_cookie: str | None,
    token_cookie: str | None,
) -> str | None:
    tok = _extract_bearer(authorization)
    if tok:
        return tok
    if access_token_cookie:
        return access_token_cookie.strip() or None
    if authorization_cookie:
        t = _extract_bearer(authorization_cookie) or authorization_cookie.strip()
        return t or None
    if token_cookie:
        return token_cookie.strip() or None
    return None


def _get_user_identifier_from_request(
    authorization: str | None,
    access_token_cookie: str | None,
    authorization_cookie: str | None,
    token_cookie: str | None,
) -> str:
    token = _pick_token(
        authorization=authorization,
        access_token_cookie=access_token_cookie,
        authorization_cookie=authorization_cookie,
        token_cookie=token_cookie,
    )
    if not token:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    try:
        payload = jwt.decode(
            token,
            settings.JWT_ACCESS_TOKEN_SECRET,
            algorithms=["HS256"],
            options={"verify_aud": False},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError as e:
        raise HTTPException(status_code=401, detail=f"Invalid token: {e}")
    uid = payload.get("sub") or payload.get("user_id") or payload.get("id") or payload.get("uid")
    if not uid:
        raise HTTPException(status_code=401, detail="Token missing user id")
    return str(uid)


def _get_user_db_id(user_identifier: str) -> str | None:
    db = SessionLocal()
    try:
        row = db.execute(
            text("SELECT id FROM user_info WHERE email = :v LIMIT 1"),
            {"v": user_identifier},
        ).fetchone()
        if row and row[0]:
            return str(row[0])
        row = db.execute(
            text("SELECT id FROM user_info WHERE id = :v LIMIT 1"),
            {"v": user_identifier},
        ).fetchone()
        return str(row[0]) if row and row[0] else None
    finally:
        db.close()


def _user_prefix(user_identifier: str) -> str:
    # Use the user ID rather than the user name, because names are not unique.
    user_id = _get_user_db_id(user_identifier)
    if not user_id:
        raise HTTPException(status_code=401, detail="User not found in user_info")
    base = PREFIX.rstrip("/") + "/"
    return f"{base}{user_id}/"


def _infer_format_from_name(name: str) -> str:
    n = (name or "").lower()
    if "." in n:
        return n.rsplit(".", 1)[-1][:32]
    return "bin"


def _upsert_file_record_for_s3_object(user_identifier: str, bucket: str, key: str) -> dict:
    owner_id = _get_user_db_id(user_identifier)
    if not owner_id:
        raise HTTPException(status_code=401, detail="User not found in user_info")

    uri = f"s3://{bucket}/{key}"
    name = key.split("/")[-1] if key else "dataset.bin"
    fmt = _infer_format_from_name(name)

    try:
        head = s3.head_object(Bucket=bucket, Key=key)
        size_bytes = int(head.get("ContentLength") or 0)
    except Exception:
        size_bytes = 0

    now = datetime.now(timezone.utc).replace(tzinfo=None)

    db = SessionLocal()
    try:
        row = db.execute(text("SELECT id FROM file WHERE uri = :uri LIMIT 1"), {"uri": uri}).fetchone()
        if row and row[0]:
            file_id = str(row[0])
            db.execute(
                text(
                    """
                    UPDATE file
                    SET size_bytes = :size_bytes,
                        name = :name,
                        format = :format,
                        storage_provider = :storage_provider,
                        owner_id = :owner_id,
                        updated_at = :updated_at
                    WHERE id = :id
                    """
                ),
                {
                    "size_bytes": size_bytes,
                    "name": name,
                    "format": fmt,
                    "storage_provider": "s3",
                    "owner_id": owner_id,
                    "updated_at": now,
                    "id": file_id,
                },
            )
            db.commit()
            return {
                "id": file_id,
                "owner_id": owner_id,
                "uri": uri,
                "storage_provider": "s3",
                "format": fmt,
                "size_bytes": size_bytes,
                "name": name,
            }

        file_id = uuid.uuid4().hex
        db.execute(
            text(
                """
                INSERT INTO file
                  (id, owner_id, uri, storage_provider, format, size_bytes, name, description, created_at, updated_at)
                VALUES
                  (:id, :owner_id, :uri, :storage_provider, :format, :size_bytes, :name, :description, :created_at, :updated_at)
                """
            ),
            {
                "id": file_id,
                "owner_id": owner_id,
                "uri": uri,
                "storage_provider": "s3",
                "format": fmt,
                "size_bytes": size_bytes,
                "name": name,
                "description": None,
                "created_at": now,
                "updated_at": now,
            },
        )
        db.commit()
        return {
            "id": file_id,
            "owner_id": owner_id,
            "uri": uri,
            "storage_provider": "s3",
            "format": fmt,
            "size_bytes": size_bytes,
            "name": name,
        }
    finally:
        db.close()


def _is_hex32(s: str) -> bool:
    s = (s or "").strip().lower()
    return len(s) == 32 and all(c in "0123456789abcdef" for c in s)


def _is_staging_subdir(subdir: str | None) -> bool:
    """
    staging 定义：subdir 的第一个 path segment 是 32 位 hex（uuid4.hex）
    - "aabb...ff" -> True
    - "aabb...ff/xxx" -> True
    - None / "" -> False
    """
    if not subdir:
        return False
    s = subdir.strip().strip("/")
    if not s:
        return False
    first = s.split("/", 1)[0]
    return _is_hex32(first)


def _extract_subdir_from_key(prefix: str, key: str) -> str | None:
    if not key.startswith(prefix):
        return None
    rest = key[len(prefix):]
    parts = [p for p in rest.split("/") if p]
    if len(parts) >= 2:
        return parts[0]
    return None


class InitReq(BaseModel):
    filename: str
    subdir: str | None = None
    content_type: str | None = None


class InitResp(BaseModel):
    upload_id: str
    key: str
    bucket: str


class PresignPartsReq(BaseModel):
    key: str
    upload_id: str
    part_numbers: list[int]


class CompleteReq(BaseModel):
    key: str
    upload_id: str
    parts: list[dict]


class PresignReq(BaseModel):
    filename: str = Field(..., description="Original filename from client")
    content_type: str | None = None
    subdir: str | None = None


class RegisterReq(BaseModel):
    key: str


@router.post("/multipart/init", response_model=InitResp)
def multipart_init(
    req: InitReq,
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Cookie(default=None, alias="access_token"),
    auth_cookie: str | None = Cookie(default=None, alias="Authorization"),
    token_cookie: str | None = Cookie(default=None, alias="token"),
):
    user_identifier = _get_user_identifier_from_request(authorization, access_token, auth_cookie, token_cookie)
    check_compute_allowed(user_identifier)

    filename = _sanitize_filename(req.filename)
    sub = _sanitize_subdir(req.subdir) if req.subdir else ""
    prefix = _user_prefix(user_identifier)
    key = f"{prefix}{sub}/{filename}" if sub else f"{prefix}{filename}"

    try:
        params = {"Bucket": BUCKET, "Key": key}
        if req.content_type:
            params["ContentType"] = req.content_type
        resp = s3.create_multipart_upload(**params)
        return InitResp(upload_id=resp["UploadId"], key=key, bucket=BUCKET)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"init multipart failed: {e}")


@router.post("/multipart/presign")
def multipart_presign(
    req: PresignPartsReq,
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Cookie(default=None, alias="access_token"),
    auth_cookie: str | None = Cookie(default=None, alias="Authorization"),
    token_cookie: str | None = Cookie(default=None, alias="token"),
):
    user_identifier = _get_user_identifier_from_request(authorization, access_token, auth_cookie, token_cookie)
    allowed_prefix = _user_prefix(user_identifier)
    if not req.key.startswith(allowed_prefix):
        raise HTTPException(status_code=403, detail="Key not allowed for this user")
    try:
        urls: dict[int, str] = {}
        for pn in req.part_numbers:
            urls[pn] = s3.generate_presigned_url(
                ClientMethod="upload_part",
                Params={"Bucket": BUCKET, "Key": req.key, "UploadId": req.upload_id, "PartNumber": pn},
                ExpiresIn=3600,
            )
        return {"bucket": BUCKET, "key": req.key, "upload_id": req.upload_id, "urls": urls}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"presign parts failed: {e}")


@router.post("/multipart/complete")
def multipart_complete(
    req: CompleteReq,
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Cookie(default=None, alias="access_token"),
    auth_cookie: str | None = Cookie(default=None, alias="Authorization"),
    token_cookie: str | None = Cookie(default=None, alias="token"),
):
    user_identifier = _get_user_identifier_from_request(authorization, access_token, auth_cookie, token_cookie)
    allowed_prefix = _user_prefix(user_identifier)
    if not req.key.startswith(allowed_prefix):
        raise HTTPException(status_code=403, detail="Key not allowed for this user")

    try:
        resp = s3.complete_multipart_upload(
            Bucket=BUCKET,
            Key=req.key,
            UploadId=req.upload_id,
            MultipartUpload={"Parts": req.parts},
        )

        subdir = _extract_subdir_from_key(allowed_prefix, req.key)
        file_rec = None
        if not _is_staging_subdir(subdir):
            file_rec = _upsert_file_record_for_s3_object(user_identifier, BUCKET, req.key)

        return {
            "location": resp.get("Location"),
            "bucket": BUCKET,
            "key": req.key,
            "etag": resp.get("ETag"),
            "file": file_rec,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"complete multipart failed: {e}")


@router.post("/presign")
@router.post("/presign/")
def presign(
    req: PresignReq,
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Cookie(default=None, alias="access_token"),
    auth_cookie: str | None = Cookie(default=None, alias="Authorization"),
    token_cookie: str | None = Cookie(default=None, alias="token"),
):
    user_identifier = _get_user_identifier_from_request(authorization, access_token, auth_cookie, token_cookie)
    check_compute_allowed(user_identifier)

    filename = _sanitize_filename(req.filename)
    sub = _sanitize_subdir(req.subdir) if req.subdir else ""
    prefix = _user_prefix(user_identifier)
    key = f"{prefix}{sub}/{filename}" if sub else f"{prefix}{filename}"

    try:
        params: dict = {"Bucket": BUCKET, "Key": key}
        if req.content_type:
            params["ContentType"] = req.content_type

        upload_url = s3.generate_presigned_url(ClientMethod="put_object", Params=params, ExpiresIn=3600)

        return {
            "upload_url": upload_url,
            "method": "PUT",
            "headers": {"Content-Type": req.content_type} if req.content_type else {},
            "bucket": BUCKET,
            "key": key,
            "s3_uri": f"s3://{BUCKET}/{key}",
            "expires_in": 3600,
            "issued_at": datetime.now(timezone.utc).isoformat(),
            "region": REGION,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"presign crashed: {type(e).__name__}: {e}")


@router.post("/register")
def register_uploaded_object(
    req: RegisterReq,
    authorization: str | None = Header(default=None, alias="Authorization"),
    access_token: str | None = Cookie(default=None, alias="access_token"),
    auth_cookie: str | None = Cookie(default=None, alias="Authorization"),
    token_cookie: str | None = Cookie(default=None, alias="token"),
):
    user_identifier = _get_user_identifier_from_request(authorization, access_token, auth_cookie, token_cookie)
    allowed_prefix = _user_prefix(user_identifier)
    if not req.key.startswith(allowed_prefix):
        raise HTTPException(status_code=403, detail="Key not allowed for this user")
    try:
        _ = s3.head_object(Bucket=BUCKET, Key=req.key)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"S3 object not found or not accessible: {e}")
    file_rec = _upsert_file_record_for_s3_object(user_identifier, BUCKET, req.key)
    return {"ok": True, "file": file_rec}
