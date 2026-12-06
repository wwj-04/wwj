import asyncio
import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import random
import re
import socket
import sqlite3
import uuid
from datetime import date, datetime as dt, timedelta, timezone
from io import BytesIO
from math import asin, cos, radians, sin, sqrt
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from fastapi import Depends, File, Form, Header, HTTPException, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pypinyin import lazy_pinyin

from init_db import hash_password, init_db
from presence_hub import PresenceHub
from app_config import (
    DEFAULT_SECRET,
    APP_ENV,
    IS_PRODUCTION,
    SECRET,
    BIRTHDAY_PREVIEW_USER_ID,
    BIRTHDAY_PREVIEW_DATE,
    UPLOAD_DIR,
    PHOTO_TOTAL_LIMIT,
    PHOTO_SINGLE_LIMIT,
    PHOTO_BATCH_LIMIT,
    IMAGE_MAX_PIXELS,
    TIME_MACHINE_PAUSED,
    BACKGROUND_REFERENCE_LIMIT,
    BACKGROUND_GENERATION_REFERENCE_LIMIT,
    BACKGROUND_GENERATE_DAILY_LIMIT,
    BACKGROUND_GENERATED_RETAIN_LIMIT,
    BACKGROUND_IMAGE_API_URL,
    BACKGROUND_IMAGE_API_KEY,
    BACKGROUND_IMAGE_MODEL,
    BACKGROUND_IMAGE_SIZE,
    BACKGROUND_IMAGE_QUALITY,
    BACKGROUND_IMAGE_RETRY_STATUS,
    BACKGROUND_IMAGE_MAX_ATTEMPTS,
    MUSIC_SINGLE_LIMIT,
    MUSIC_TOTAL_LIMIT,
    MUSIC_TRACK_LIMIT,
    SMS_CODE_TTL_MINUTES,
    SMS_CODE_COOLDOWN_SECONDS,
    SMS_PROVIDER,
    REQUIRE_SMS_VERIFICATION,
    SMS_WEBHOOK_URL,
    SMS_WEBHOOK_TOKEN,
    TENCENT_SMS_SECRET_ID,
    TENCENT_SMS_SECRET_KEY,
    TENCENT_SMS_REGION,
    TENCENT_SMS_SDK_APP_ID,
    TENCENT_SMS_SIGN_NAME,
    TENCENT_SMS_TEMPLATE_ID,
    VAPID_PUBLIC_KEY,
    VAPID_PRIVATE_KEY,
    VAPID_PRIVATE_KEY_FILE,
    VAPID_SUBJECT,
    USER_SESSION_HOURS,
    MEDIA_COOKIE_NAME,
    CHINA_TZ,
    REDIS_URL,
    PRESENCE_KEY_PREFIX,
    PRESENCE_TTL_SECONDS,
    PRESENCE_HEARTBEAT_SECONDS,
    REMINDER_SCAN_INTERVAL_SECONDS,
    REMINDER_MAX_RETRIES,
    REMINDER_CREATE_DAILY_LIMIT,
    REMINDER_CREATE_WINDOW_LIMIT,
    REMINDER_CREATE_WINDOW_SECONDS,
    BACKGROUND_GENERATE_GLOBAL_DAILY_LIMIT,
    BACKGROUND_GENERATE_GLOBAL_CONCURRENCY,
    DEEPSEEK_API_KEY,
    DEEPSEEK_API_URL,
    DEEPSEEK_MODEL,
    WEATHER_AI_VARIANTS_PER_DAY,
    WEATHER_CACHE_STALE_SECONDS,
    WEATHER_CACHE_TTL_SECONDS,
    QUICK_INTERACTION_COOLDOWN_SECONDS,
    MESSAGE_INSIGHT_DAILY_AI_LIMIT,
    MESSAGE_INSIGHT_MINUTE_LIMIT,
    MESSAGE_INSIGHT_WINDOW_SECONDS,
    PROCESS_ID,
    PHONE_RE,
    PHOTO_TYPES,
    MUSIC_TYPES,
)
from app_schemas import (
    RegisterIn,
    LoginIn,
    SmsCodeIn,
    PushSubscribeIn,
    ResetPasswordIn,
    IdentityIn,
    SpaceIn,
    JoinSpaceIn,
    ProfileIn,
    SpaceDateIn,
    SpaceSettingsIn,
    WeatherLocationIn,
    InvitationIn,
    TextIn,
    NoteIn,
    EventIn,
    NextMeetingIn,
    TimeBottleIn,
    TimeBottleOpenIn,
    ActivityIn,
    BoardIn,
    ReminderIn,
    VisitIn,
    BackgroundGenerateIn,
    BackgroundSettingIn,
    QuickInteractionIn,
)
from background_prompts import (
    BACKGROUND_STYLES,
    BACKGROUND_STYLE_DISPLAY_LABELS,
    BASE_BACKGROUND_PROMPT,
    ENABLED_BACKGROUND_STYLE_KEYS,
    NEGATIVE_BACKGROUND_PROMPT,
)
from core.application import app
from core.database import configure_database, db, now_iso, row_dict, today_bounds
from core.rate_limit import check_rate_limit, request_ip

try:
    import redis
except Exception:  # pragma: no cover - optional dependency fallback
    redis = None

logger = logging.getLogger("couple-spaces")


def validate_runtime_config() -> None:
    if APP_ENV in {"production", "prod"} and SECRET == DEFAULT_SECRET:
        raise RuntimeError("生产环境必须设置 LOVE_APP_SECRET，不能使用默认密钥")
    if SECRET == DEFAULT_SECRET:
        logger.warning("当前正在使用默认 LOVE_APP_SECRET，仅适合本地开发，正式上线前必须修改。")


reminder_worker_task: asyncio.Task | None = None






def ensure_not_expired(expires_at: str | None, detail: str = "登录已过期，请重新进入") -> None:
    if not expires_at:
        raise HTTPException(status_code=401, detail=detail)
    try:
        if dt.fromisoformat(expires_at) < dt.now(timezone.utc):
            raise HTTPException(status_code=401, detail=detail)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=detail) from exc


def create_user_session(con: sqlite3.Connection, user_id: int, identity: str = "") -> dict[str, str]:
    session_id = uuid.uuid4().hex
    expires_at = (dt.now(timezone.utc) + timedelta(hours=USER_SESSION_HOURS)).isoformat(timespec="seconds")
    con.execute(
        """
        INSERT INTO user_sessions(user_id, session_id, identity, created_at, expires_at, last_seen_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (user_id, session_id, identity, now_iso(), expires_at, now_iso()),
    )
    token = sign({"id": user_id, "session_id": session_id, "identity": identity, "exp": expires_at})
    return {"session_id": session_id, "expires_at": expires_at, "token": token}


def revoke_identity_sessions(con: sqlite3.Connection, user_id: int, identity: str, keep_session_id: str) -> list[str]:
    return []


def revoke_user_sessions(con: sqlite3.Connection, user_id: int) -> None:
    con.execute(
        "UPDATE user_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
        (now_iso(), user_id),
    )




def ensure_upload_dir() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def user_avatar_dir(user_id: int) -> Path:
    path = UPLOAD_DIR / "users" / str(user_id) / "avatar"
    path.mkdir(parents=True, exist_ok=True)
    return path


def space_avatar_dir(space_id: int) -> Path:
    path = UPLOAD_DIR / "spaces" / str(space_id) / "avatars"
    path.mkdir(parents=True, exist_ok=True)
    return path


def space_photo_dir(space_id: int) -> Path:
    path = UPLOAD_DIR / "spaces" / str(space_id) / "photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def space_music_dir(space_id: int) -> Path:
    path = UPLOAD_DIR / "spaces" / str(space_id) / "music"
    path.mkdir(parents=True, exist_ok=True)
    return path


def space_background_reference_dir(space_id: int) -> Path:
    path = UPLOAD_DIR / "spaces" / str(space_id) / "background_refs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def space_background_dir(space_id: int) -> Path:
    path = UPLOAD_DIR / "spaces" / str(space_id) / "backgrounds"
    path.mkdir(parents=True, exist_ok=True)
    return path


def photo_url(filename: str) -> str:
    return f"/api/photos/file/{filename}"


def photo_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["url"] = photo_url(data["filename"])
    return data


def photo_usage(con: sqlite3.Connection, space_id: int) -> dict[str, int]:
    row = con.execute(
        "SELECT COUNT(*) AS count, COALESCE(SUM(size), 0) AS used FROM photos WHERE space_id = ?",
        (space_id,),
    ).fetchone()
    used = int(row["used"] if row else 0)
    count = int(row["count"] if row else 0)
    return {
        "count": count,
        "used": used,
        "limit": PHOTO_TOTAL_LIMIT,
        "remaining": max(0, PHOTO_TOTAL_LIMIT - used),
        "singleLimit": PHOTO_SINGLE_LIMIT,
        "batchLimit": PHOTO_BATCH_LIMIT,
    }


def background_file_url(filename: str) -> str:
    return f"/api/backgrounds/file/{filename}"


def background_reference_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["url"] = background_file_url(data["filename"])
    return data


def background_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["url"] = background_file_url(data["filename"])
    data["is_current"] = bool(data.get("is_current"))
    data["motion_enabled"] = bool(data.get("motion_enabled"))
    try:
        data["reference_ids"] = json.loads(data.get("reference_ids") or "[]")
    except json.JSONDecodeError:
        data["reference_ids"] = []
    data.pop("prompt_text", None)
    return data


def background_job_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    try:
        data["reference_ids"] = json.loads(data.get("reference_ids") or "[]")
    except json.JSONDecodeError:
        data["reference_ids"] = []
    return data


def music_url(filename: str) -> str:
    return f"/api/music/file/{filename}"


def music_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["url"] = music_url(data["filename"])
    return data


def detect_image_file(content: bytes) -> tuple[str, str] | None:
    if content.startswith(b"\xff\xd8\xff"):
        return ("image/jpeg", ".jpg")
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ("image/png", ".png")
    if content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WEBP":
        return ("image/webp", ".webp")
    if content.startswith((b"GIF87a", b"GIF89a")):
        return ("image/gif", ".gif")
    return None


async def read_upload_limited(file: UploadFile, limit: int, detail: str) -> bytes:
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(status_code=400, detail=detail)
    if not content:
        raise HTTPException(status_code=400, detail="涓嶈兘涓婁紶绌烘枃浠?")
    return content


def validate_image_content(content: bytes) -> tuple[str, str]:
    detected = detect_image_file(content)
    if not detected:
        raise HTTPException(status_code=400, detail="Only JPG/PNG/WEBP/GIF are supported")
    try:
        with Image.open(BytesIO(content)) as image:
            width, height = image.size
            if width <= 0 or height <= 0 or width * height > IMAGE_MAX_PIXELS:
                raise HTTPException(status_code=400, detail="Image dimensions are too large")
            image.verify()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Image file is damaged or unsupported") from exc
    return detected


def validate_push_endpoint(endpoint: str) -> str:
    if len(endpoint) > 2048:
        raise HTTPException(status_code=400, detail="Push endpoint is too long")
    parsed = urlparse(endpoint)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Push endpoint must use HTTPS")
    if parsed.port not in {None, 443}:
        raise HTTPException(status_code=400, detail="Push endpoint port is not allowed")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)}
    except OSError as exc:
        raise HTTPException(status_code=400, detail="Push endpoint cannot be resolved") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise HTTPException(status_code=400, detail="Push endpoint cannot point to a private network")
    return endpoint


def avatar_media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    return {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".gif": "image/gif",
    }.get(suffix, "application/octet-stream")


def prepared_avatar_file(content: bytes) -> tuple[bytes, str, str]:
    validate_image_content(content)
    try:
        with Image.open(BytesIO(content)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((360, 360), Image.Resampling.LANCZOS)
            if img.mode != "RGB":
                if "A" in img.getbands():
                    base = Image.new("RGB", img.size, (255, 248, 250))
                    base.paste(img, mask=img.getchannel("A"))
                    img = base
                else:
                    img = img.convert("RGB")
            output = BytesIO()
            img.save(output, format="JPEG", quality=74, optimize=True, progressive=True)
            return output.getvalue(), ".jpg", "image/jpeg"
    except Exception as exc:
        logger.warning("Avatar compression failed: %s", exc)
        raise HTTPException(status_code=400, detail="Avatar image could not be processed") from exc


def background_style(style_key: str) -> dict[str, str]:
    key = style_key if style_key in BACKGROUND_STYLES else "sketchbook"
    style = dict(BACKGROUND_STYLES[key])
    style["label"] = BACKGROUND_STYLE_DISPLAY_LABELS.get(key, style.get("label", key))
    return style


def build_background_prompt(style_key: str, reference_count: int) -> tuple[str, str]:
    return build_compact_background_prompt(style_key, reference_count)


def prepared_background_reference(row: sqlite3.Row, path: Path) -> tuple[str, bytes, str]:
    content = path.read_bytes()
    filename = Path(str(row["filename"])).with_suffix(".jpg").name
    try:
        with Image.open(BytesIO(content)) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
            if img.mode != "RGB":
                if "A" in img.getbands():
                    base = Image.new("RGB", img.size, (255, 255, 255))
                    base.paste(img, mask=img.getchannel("A"))
                    img = base
                else:
                    img = img.convert("RGB")
            output = BytesIO()
            img.save(output, format="JPEG", quality=86, optimize=True)
            return filename, output.getvalue(), "image/jpeg"
    except Exception as exc:
        logger.warning("Background reference compression failed for %s: %s", row["filename"], exc)
    return row["filename"], content, row["content_type"]


def build_compact_background_prompt(style_key: str, reference_count: int) -> tuple[str, str]:
    style = background_style(style_key)
    reference_note = f"当前上传参考图数量：{reference_count} 张。生成时只以这一张参考图作为核心来源。"
    prompt = "\n\n".join(
        [
            BASE_BACKGROUND_PROMPT,
            reference_note,
            style["prompt"],
            NEGATIVE_BACKGROUND_PROMPT,
        ]
    )
    return style["label"], prompt


async def generate_background_image(reference_rows: list[sqlite3.Row], style_key: str) -> tuple[bytes, str, str, str]:
    if not BACKGROUND_IMAGE_API_KEY:
        raise HTTPException(status_code=400, detail="还没有配置 AI 生图密钥")
    if not reference_rows:
        raise HTTPException(status_code=400, detail="请先选择参考图")
    generation_rows = reference_rows[:1]
    if len(reference_rows) > 1:
        logger.info("Using one background reference because the image API times out on multi-image edits.")
    style_label, prompt = build_compact_background_prompt(style_key, len(generation_rows))
    files: list[tuple[str, tuple[str, bytes, str]]] = []
    for row in generation_rows:
        path = space_background_reference_dir(int(row["space_id"])) / row["filename"]
        if not path.exists():
            raise HTTPException(status_code=404, detail="有参考图文件不存在，请删除后重新上传")
        files.append(("image", prepared_background_reference(row, path)))
    data = {
        "model": BACKGROUND_IMAGE_MODEL,
        "prompt": prompt,
        "size": BACKGROUND_IMAGE_SIZE,
        "quality": BACKGROUND_IMAGE_QUALITY,
        "n": "1",
        "response_format": "b64_json",
    }
    headers = {"Authorization": f"Bearer {BACKGROUND_IMAGE_API_KEY}"}
    response: httpx.Response | None = None
    async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
        for attempt in range(1, BACKGROUND_IMAGE_MAX_ATTEMPTS + 1):
            try:
                response = await client.post(f"{BACKGROUND_IMAGE_API_URL}/images/edits", data=data, files=files, headers=headers)
            except httpx.HTTPError as exc:
                logger.warning("AI background request failed on attempt %s: %s", attempt, exc)
                if attempt >= BACKGROUND_IMAGE_MAX_ATTEMPTS:
                    raise HTTPException(status_code=502, detail="AI 生图服务暂时连接失败，请稍后再试") from exc
            else:
                if response.status_code not in BACKGROUND_IMAGE_RETRY_STATUS:
                    break
                logger.warning("AI background API returned retryable %s on attempt %s: %s", response.status_code, attempt, response.text[:500])
                if attempt >= BACKGROUND_IMAGE_MAX_ATTEMPTS:
                    raise HTTPException(status_code=502, detail="AI 生图服务网关暂时不稳定，请稍后再试")
            await asyncio.sleep(2 * attempt)
    if response is None:
        raise HTTPException(status_code=502, detail="AI 生图服务暂时没有响应，请稍后再试")
    if response.status_code >= 400:
        logger.warning("AI background API returned %s: %s", response.status_code, response.text[:500])
        if response.status_code == 400 and "content_policy_violation" in response.text:
            raise HTTPException(status_code=400, detail="这张参考图被 AI 生图服务拦截了，请换一张更普通、更不强调身体特征的图片再试")
        if response.status_code in {401, 403}:
            raise HTTPException(status_code=502, detail="AI 生图密钥无效或没有权限")
        if response.status_code == 429:
            raise HTTPException(status_code=502, detail="AI 生图额度不足或请求太频繁")
        raise HTTPException(status_code=502, detail="AI 生图服务返回错误，请稍后再试")
    try:
        payload = response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="AI 背景接口返回格式不正确") from exc
    item = (payload.get("data") or [{}])[0]
    image_bytes: bytes | None = None
    if item.get("b64_json"):
        image_bytes = base64.b64decode(item["b64_json"])
    elif item.get("url"):
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            image_response = await client.get(item["url"])
            image_response.raise_for_status()
            image_bytes = image_response.content
    if not image_bytes:
        raise HTTPException(status_code=502, detail="AI 背景接口没有返回图片")
    detected = detect_image_file(image_bytes)
    if not detected:
        raise HTTPException(status_code=502, detail="AI 背景返回的不是可用图片")
    content_type, suffix = detected
    return image_bytes, content_type, suffix, prompt


def detect_music_file(content: bytes) -> tuple[str, str] | None:
    if content.startswith(b"ID3") or (len(content) > 2 and content[0] == 0xFF and (content[1] & 0xE0) == 0xE0):
        return ("audio/mpeg", ".mp3")
    if content.startswith(b"RIFF") and len(content) >= 12 and content[8:12] == b"WAVE":
        return ("audio/wav", ".wav")
    if len(content) >= 12 and content[4:8] == b"ftyp":
        return ("audio/mp4", ".m4a")
    if content.startswith(b"OggS"):
        return ("audio/ogg", ".ogg")
    if content.startswith(b"fLaC"):
        return ("audio/flac", ".flac")
    if len(content) > 1 and content[0] == 0xFF and (content[1] & 0xF0) == 0xF0:
        return ("audio/aac", ".aac")
    return None


def cleanup_legacy_default_music() -> int:
    """Remove only the two retired bundled tracks, never user uploads."""
    con = db()
    try:
        rows = con.execute(
            """
            SELECT space_id, filename
            FROM music_tracks
            WHERE original_name IN (?, ?)
            """,
            ("默认歌曲 1.mp3", "默认歌曲 2.mp3"),
        ).fetchall()
        con.execute(
            "DELETE FROM music_tracks WHERE original_name IN (?, ?)",
            ("默认歌曲 1.mp3", "默认歌曲 2.mp3"),
        )
        con.commit()
    finally:
        con.close()

    for row in rows:
        (space_music_dir(int(row["space_id"])) / str(row["filename"])).unlink(missing_ok=True)
    return len(rows)


def parse_iso_datetime(value: str, label: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail=f"{label}不能为空")
    try:
        parsed = dt.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label}格式不正确") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CHINA_TZ)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def is_time_reached(value: str) -> bool:
    try:
        return dt.fromisoformat(value.replace("Z", "+00:00")) <= dt.now(timezone.utc)
    except ValueError:
        return False


def clean_bottle_title(value: str) -> str:
    title = (value or "").strip()
    if not title:
        raise HTTPException(status_code=400, detail="请给时光瓶写一个标题")
    if len(title) > 40:
        raise HTTPException(status_code=400, detail="时光瓶标题不能超过 40 个字")
    return title


def clean_bottle_content(value: str) -> str:
    content = (value or "").strip()
    if not content:
        raise HTTPException(status_code=400, detail="时光瓶内容不能为空")
    if len(content) > 2000:
        raise HTTPException(status_code=400, detail="时光瓶内容不能超过 2000 个字")
    return content


def clean_bottle_password(value: str, required: bool = True) -> str:
    password = value or ""
    if required and not password:
        raise HTTPException(status_code=400, detail="请设置提前打开密码")
    if password and (len(password) < 4 or len(password) > 64):
        raise HTTPException(status_code=400, detail="提前打开密码需要 4 到 64 位")
    return password


def time_bottle_payload(row: sqlite3.Row, space: dict[str, Any], viewer_identity: str, include_content: bool = False) -> dict[str, Any]:
    data = dict(row)
    unlocked = is_time_reached(data["unlock_at"])
    is_author = data["author_identity"] == viewer_identity
    can_read = is_author or unlocked or include_content
    return {
        "id": data["id"],
        "title": data["title"],
        "content": data["content"] if can_read else "",
        "author_identity": data["author_identity"],
        "target_identity": data["target_identity"],
        "author_name": identity_name(space, data["author_identity"]),
        "target_name": identity_name(space, data["target_identity"]),
        "unlock_at": data["unlock_at"],
        "created_at": data["created_at"],
        "updated_at": data["updated_at"],
        "is_author": is_author,
        "is_unlocked": unlocked,
        "can_open": can_read,
        "has_password": bool(data["password_hash"]),
    }


def sign(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()
    body = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    sig = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{sig}"


def read_token(token: str) -> dict[str, Any]:
    try:
        body, sig = token.split(".", 1)
        good = hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, good):
            raise ValueError("bad signature")
        padded = body + "=" * (-len(body) % 4)
        return json.loads(base64.urlsafe_b64decode(padded.encode()))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="登录已失效") from exc


def public_user(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    avatar = data.get("avatar", "")
    result = {
        "id": data["id"],
        "name": data.get("username") or data.get("name") or "",
        "username": data.get("username") or data.get("name") or "",
        "role": data.get("role", "member"),
        "identity": data.get("identity", ""),
        "avatar": avatar,
    }
    result["avatar_url"] = f"/api/users/avatar/{result['id']}?v={quote(avatar)}" if avatar else ""
    return result


def authenticated_user_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    user_id = payload.get("id")
    session_id = payload.get("session_id")
    payload_identity = payload.get("identity", "")
    if not user_id or not session_id:
        raise HTTPException(status_code=401, detail="登录已过期，请重新进入")
    ensure_not_expired(payload.get("exp"), "登录已过期，请重新进入")
    con = db()
    try:
        user = row_dict(
            con.execute(
                """
                SELECT u.id, u.username, u.avatar, s.identity AS session_identity
                FROM users u
                JOIN user_sessions s ON s.user_id = u.id
                WHERE u.id = ?
                  AND s.session_id = ?
                  AND s.revoked_at IS NULL
                  AND s.expires_at > ?
                """,
                (user_id, session_id, now_iso()),
            ).fetchone()
        )
        if user and user.get("session_identity") in ("male", "female") and payload_identity != user["session_identity"]:
            user = None
        if user:
            con.execute(
                "UPDATE user_sessions SET last_seen_at = ? WHERE user_id = ? AND session_id = ?",
                (now_iso(), user_id, session_id),
            )
            con.commit()
    finally:
        con.close()
    if not user:
        raise HTTPException(status_code=401, detail="登录已过期，请重新进入")
    result = public_user({**user, "identity": payload_identity})
    if result["identity"] not in ("male", "female"):
        result["identity"] = ""
    return result


def current_payload(authorization: str = Header("")) -> dict[str, Any]:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    return read_token(authorization.removeprefix("Bearer ").strip())


def current_user(authorization: str = Header("")) -> dict[str, Any]:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    payload = current_payload(authorization)
    return authenticated_user_from_payload(payload)




def current_user_from_token(token: str) -> dict[str, Any]:
    payload = read_token(token)
    return authenticated_user_from_payload(payload)


def current_media_user(request: Request, token: str = "", authorization: str = "") -> dict[str, Any]:
    if authorization.startswith("Bearer "):
        return current_user_from_token(authorization.removeprefix("Bearer ").strip())
    cookie_token = request.cookies.get(MEDIA_COOKIE_NAME, "").strip()
    if cookie_token:
        return current_user_from_token(cookie_token)
    if token:
        return current_user_from_token(token)
    raise HTTPException(status_code=401, detail="璇峰厛鐧诲綍")


def optional_user_from_authorization(authorization: str = "") -> dict[str, Any] | None:
    if not authorization.startswith("Bearer "):
        return None
    try:
        return current_user_from_token(authorization.removeprefix("Bearer ").strip())
    except Exception:
        return None


def verify_password(password: str, stored: str) -> bool:
    try:
        if stored.startswith("scrypt$"):
            _, salt_value, expected = stored.split("$", 2)
            actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_value), n=2**14, r=8, p=1, dklen=32).hex()
            return hmac.compare_digest(actual, expected)
        salt, expected = stored.split("$", 1)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def password_needs_rehash(stored: str) -> bool:
    return not stored.startswith("scrypt$")


def validate_password_value(password: str) -> str:
    value = password or ""
    if len(value) < 6:
        raise HTTPException(status_code=400, detail="密码至少 6 位")
    if len(value) > 128:
        raise HTTPException(status_code=400, detail="密码不能超过 128 位")
    return value


def normalize_phone(phone: str) -> str:
    value = re.sub(r"\D", "", phone or "")
    if not PHONE_RE.fullmatch(value):
        raise HTTPException(status_code=400, detail="请输入正确的 11 位手机号")
    return value


def validate_sms_purpose(purpose: str) -> str:
    value = (purpose or "").strip()
    if value not in {"register", "reset"}:
        raise HTTPException(status_code=400, detail="验证码用途不正确")
    return value


async def send_sms_code(phone: str, code: str, purpose: str) -> None:
    if SMS_PROVIDER == "tencent" or (
        not SMS_WEBHOOK_URL
        and TENCENT_SMS_SECRET_ID
        and TENCENT_SMS_SECRET_KEY
        and TENCENT_SMS_SDK_APP_ID
        and TENCENT_SMS_SIGN_NAME
        and TENCENT_SMS_TEMPLATE_ID
    ):
        missing = [
            name
            for name, value in {
                "TENCENTCLOUD_SECRET_ID": TENCENT_SMS_SECRET_ID,
                "TENCENTCLOUD_SECRET_KEY": TENCENT_SMS_SECRET_KEY,
                "TENCENT_SMS_SDK_APP_ID": TENCENT_SMS_SDK_APP_ID,
                "TENCENT_SMS_SIGN_NAME": TENCENT_SMS_SIGN_NAME,
                "TENCENT_SMS_TEMPLATE_ID": TENCENT_SMS_TEMPLATE_ID,
            }.items()
            if not value
        ]
        if missing:
            raise HTTPException(status_code=500, detail=f"腾讯云短信配置缺少：{', '.join(missing)}")
        try:
            from tencentcloud.common import credential
            from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException
            from tencentcloud.common.profile.client_profile import ClientProfile
            from tencentcloud.common.profile.http_profile import HttpProfile
            from tencentcloud.sms.v20210111 import models, sms_client
        except ImportError as exc:
            raise HTTPException(status_code=500, detail="缺少腾讯云短信 SDK，请先安装依赖") from exc

        try:
            cred = credential.Credential(TENCENT_SMS_SECRET_ID, TENCENT_SMS_SECRET_KEY)
            http_profile = HttpProfile()
            http_profile.endpoint = "sms.tencentcloudapi.com"
            client_profile = ClientProfile()
            client_profile.httpProfile = http_profile
            client = sms_client.SmsClient(cred, TENCENT_SMS_REGION, client_profile)
            req = models.SendSmsRequest()
            req.SmsSdkAppId = TENCENT_SMS_SDK_APP_ID
            req.SignName = TENCENT_SMS_SIGN_NAME
            req.TemplateId = TENCENT_SMS_TEMPLATE_ID
            req.TemplateParamSet = [code, str(SMS_CODE_TTL_MINUTES)]
            req.PhoneNumberSet = [f"+86{phone}"]
            resp = client.SendSms(req)
            failed = [item for item in resp.SendStatusSet if item.Code != "Ok"]
            if failed:
                logger.warning("腾讯云短信发送失败：%s", failed[0].Message)
                raise HTTPException(status_code=502, detail=f"短信发送失败：{failed[0].Message}")
            return
        except TencentCloudSDKException as exc:
            logger.warning("腾讯云短信接口异常：%s", exc)
            raise HTTPException(status_code=502, detail="短信发送失败，请稍后再试") from exc
    if SMS_WEBHOOK_URL:
        headers = {"Content-Type": "application/json"}
        if SMS_WEBHOOK_TOKEN:
            headers["Authorization"] = f"Bearer {SMS_WEBHOOK_TOKEN}"
        async with httpx.AsyncClient(timeout=8) as client:
            res = await client.post(
                SMS_WEBHOOK_URL,
                json={"phone": phone, "code": code, "purpose": purpose},
                headers=headers,
            )
            if res.status_code >= 400:
                raise HTTPException(status_code=502, detail="短信发送失败，请稍后再试")
        return
    if APP_ENV in {"production", "prod"}:
        raise HTTPException(status_code=500, detail="短信服务尚未配置")
    logger.warning("本地验证码 %s：%s（用途：%s）", phone, code, purpose)


def verify_phone_code(con: sqlite3.Connection, phone: str, purpose: str, code: str) -> None:
    value = (code or "").strip()
    if not re.fullmatch(r"\d{6}", value):
        raise HTTPException(status_code=400, detail="请输入 6 位短信验证码")
    row = con.execute(
        """
        SELECT * FROM phone_verification_codes
        WHERE phone = ? AND purpose = ? AND consumed_at IS NULL
        ORDER BY id DESC LIMIT 1
        """,
        (phone, purpose),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="请先获取短信验证码")
    if dt.fromisoformat(row["expires_at"]) < dt.now(timezone.utc):
        raise HTTPException(status_code=400, detail="验证码已过期，请重新获取")
    if not verify_password(value, row["code_hash"]):
        raise HTTPException(status_code=400, detail="验证码不正确")
    con.execute("UPDATE phone_verification_codes SET consumed_at = ? WHERE id = ?", (now_iso(), row["id"]))


def vapid_private_key_value() -> str:
    if VAPID_PRIVATE_KEY:
        return VAPID_PRIVATE_KEY.replace("\\n", "\n")
    if VAPID_PRIVATE_KEY_FILE:
        return Path(VAPID_PRIVATE_KEY_FILE).read_text(encoding="utf-8")
    return ""


def push_enabled() -> bool:
    return bool(VAPID_PUBLIC_KEY and vapid_private_key_value())


def webpush_private_key():
    private_key = vapid_private_key_value().strip()
    if "BEGIN" not in private_key:
        return private_key
    try:
        from py_vapid import Vapid
    except ImportError:
        return private_key
    return Vapid.from_pem(private_key.encode("utf-8"))


def push_payload(title: str, body: str, tag: str, url: str = "/", require_interaction: bool = False) -> str:
    return json.dumps(
        {
            "title": title,
            "body": body,
            "tag": tag,
            "url": url,
            "require_interaction": bool(require_interaction),
        },
        ensure_ascii=False,
    )


def send_push_to_identity(space_id: int, identity: str, payload: str) -> None:
    if not push_enabled():
        return
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        logger.warning("缺少 pywebpush，无法发送后台通知")
        return
    con = db()
    try:
        rows = con.execute(
            "SELECT id, subscription_json FROM push_subscriptions WHERE space_id = ? AND identity = ?",
            (space_id, identity),
        ).fetchall()
    finally:
        con.close()
    private_key = webpush_private_key()
    stale_ids: list[int] = []
    for row in rows:
        try:
            webpush(
                subscription_info=json.loads(row["subscription_json"]),
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=120,
                timeout=5,
            )
        except WebPushException as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code in {400, 404, 410}:
                stale_ids.append(int(row["id"]))
            else:
                logger.warning("后台通知发送失败：%s", exc)
        except Exception as exc:
            logger.warning("后台通知发送异常：%s", exc)
    if stale_ids:
        con = db()
        try:
            con.executemany("DELETE FROM push_subscriptions WHERE id = ?", [(item_id,) for item_id in stale_ids])
            con.commit()
        finally:
            con.close()


def send_push_to_user(space_id: int, user_id: int, payload: str) -> None:
    if not push_enabled():
        return
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        logger.warning("缺少 pywebpush，无法发送后台通知")
        return
    con = db()
    try:
        rows = con.execute(
            "SELECT id, subscription_json FROM push_subscriptions WHERE space_id = ? AND user_id = ?",
            (space_id, user_id),
        ).fetchall()
    finally:
        con.close()
    private_key = webpush_private_key()
    stale_ids: list[int] = []
    for row in rows:
        try:
            webpush(
                subscription_info=json.loads(row["subscription_json"]),
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=120,
                timeout=5,
            )
        except WebPushException as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code in {400, 404, 410}:
                stale_ids.append(int(row["id"]))
            else:
                logger.warning("后台通知发送失败：%s", exc)
        except Exception as exc:
            logger.warning("后台通知发送异常：%s", exc)
    if stale_ids:
        con = db()
        try:
            con.executemany("DELETE FROM push_subscriptions WHERE id = ?", [(item_id,) for item_id in stale_ids])
            con.commit()
        finally:
            con.close()


def send_push_to_user_report(space_id: int, user_id: int, payload: str) -> dict[str, Any]:
    result = {"attempted": 0, "sent": 0, "stale": 0, "errors": []}
    if not push_enabled():
        result["errors"].append("push_not_configured")
        return result
    try:
        from pywebpush import WebPushException, webpush
    except ImportError:
        result["errors"].append("pywebpush_missing")
        return result
    con = db()
    try:
        rows = con.execute(
            "SELECT id, subscription_json FROM push_subscriptions WHERE space_id = ? AND user_id = ?",
            (space_id, user_id),
        ).fetchall()
    finally:
        con.close()
    if not rows:
        result["errors"].append("no_push_subscription")
        return result
    private_key = webpush_private_key()
    stale_ids: list[int] = []
    for row in rows:
        result["attempted"] += 1
        try:
            webpush(
                subscription_info=json.loads(row["subscription_json"]),
                data=payload,
                vapid_private_key=private_key,
                vapid_claims={"sub": VAPID_SUBJECT},
                ttl=120,
                timeout=5,
            )
            result["sent"] += 1
        except WebPushException as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code in {400, 404, 410}:
                stale_ids.append(int(row["id"]))
                result["stale"] += 1
            else:
                result["errors"].append(str(exc)[:160])
        except Exception as exc:
            result["errors"].append(str(exc)[:160])
    if stale_ids:
        con = db()
        try:
            con.executemany("DELETE FROM push_subscriptions WHERE id = ?", [(item_id,) for item_id in stale_ids])
            con.commit()
        finally:
            con.close()
    return result


def queue_push_to_identity(space_id: int, identity: str, payload: str) -> None:
    asyncio.create_task(asyncio.to_thread(send_push_to_identity, space_id, identity, payload))


def queue_push_to_user(space_id: int, user_id: int, payload: str) -> None:
    asyncio.create_task(asyncio.to_thread(send_push_to_user, space_id, user_id, payload))


def validate_not_future(value: str | None, label: str) -> None:
    if not value:
        return
    try:
        selected = date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{label}格式不正确") from exc
    if selected > date.today():
        raise HTTPException(status_code=400, detail=f"{label}不能晚于今天")


def validate_birthday_mmdd(value: str | None) -> str:
    birthday = (value or "").strip()
    if not birthday:
        return ""
    if not re.fullmatch(r"\d{2}-\d{2}", birthday):
        raise HTTPException(status_code=400, detail="生日请按月-日填写，例如 03-14")
    try:
        dt.strptime(f"2000-{birthday}", "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="生日日期不正确") from exc
    return birthday


def require_time_machine_enabled() -> None:
    if TIME_MACHINE_PAUSED:
        raise HTTPException(status_code=403, detail="时光机暂时暂停使用，为了节省服务器空间，稍后再开放")


def space_payload(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    male_avatar = data.get("male_avatar", "")
    female_avatar = data.get("female_avatar", "")
    return {
        "id": data["id"],
        "name": data["name"],
        "theme": data["theme"],
        "met_date": data["met_date"],
        "together_date": data["met_date"],
        "anniversary_day": data["anniversary_day"],
        "male_name": data.get("male_name", ""),
        "female_name": data.get("female_name", ""),
        "male_avatar": male_avatar,
        "female_avatar": female_avatar,
        "male_avatar_url": f"/api/spaces/{data['id']}/avatar/male?v={quote(male_avatar)}" if male_avatar else "",
        "female_avatar_url": f"/api/spaces/{data['id']}/avatar/female?v={quote(female_avatar)}" if female_avatar else "",
        "male_location": data.get("male_location", ""),
        "female_location": data.get("female_location", ""),
        "owner_id": data["owner_id"],
        "role": data.get("role", "partner"),
        "identity": data.get("identity", ""),
        "my_identity": data.get("identity", ""),
        "display_name": data.get("display_name", ""),
        "member_count": data.get("member_count", 1),
    }


def clean_identity(value: str | None) -> str:
    return "female" if value == "female" else "male"


def clean_device_type(value: str | None) -> str:
    return "mobile" if value == "mobile" else "desktop"


def mask_phone(value: str | None) -> str:
    text = (value or "").strip()
    if len(text) == 11 and text.isdigit():
        return f"{text[:3]}****{text[-4:]}"
    if len(text) > 6:
        return f"{text[:2]}***{text[-2:]}"
    return text


def normalize_identity_label(value: str | None) -> str:
    clean = (value or "").strip()
    if clean == "男方":
        return "身份一"
    if clean == "女方":
        return "身份二"
    return clean


def identity_name(space: dict[str, Any], identity: str, fallback: str = "") -> str:
    if identity == "female":
        return normalize_identity_label(space.get("female_name")) or normalize_identity_label(fallback) or "身份二"
    return normalize_identity_label(space.get("male_name")) or normalize_identity_label(fallback) or "身份一"


def other_identity(identity: str) -> str:
    return "female" if identity == "male" else "male"


def require_space_member(con: sqlite3.Connection, user_id: int, space_id: int) -> dict[str, Any]:
    row = con.execute(
        """
        SELECT s.*, m.role, m.identity, m.display_name,
            (SELECT COUNT(*) FROM couple_members cm WHERE cm.space_id = s.id) AS member_count
        FROM couple_spaces s
        JOIN couple_members m ON m.space_id = s.id
        WHERE s.id = ? AND m.user_id = ?
        """,
        (space_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=403, detail="你不在这个空间里")
    return space_payload(row)


def current_space(
    x_space_id: str | None = Header(None, alias="X-Space-Id"),
    user: dict[str, Any] = Depends(current_user),
) -> dict[str, Any]:
    if not x_space_id:
        raise HTTPException(status_code=400, detail="请先选择双人空间")
    try:
        space_id = int(x_space_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="空间参数不正确") from exc
    con = db()
    try:
        space = require_space_member(con, int(user["id"]), space_id)
    finally:
        con.close()
    user = {**user, "identity": clean_identity(space.get("identity"))}
    if user.get("identity") not in ("male", "female"):
        raise HTTPException(status_code=400, detail="请先选择登录身份")
    space["user"] = user
    return space


def member_ids(con: sqlite3.Connection, space_id: int) -> list[int]:
    return [int(r["user_id"]) for r in con.execute("SELECT user_id FROM couple_members WHERE space_id = ?", (space_id,))]


def other_member_ids(con: sqlite3.Connection, space_id: int, user_id: int) -> list[int]:
    return [
        int(r["user_id"])
        for r in con.execute(
            "SELECT user_id FROM couple_members WHERE space_id = ? AND user_id != ?",
            (space_id, user_id),
        )
    ]


def member_identity(con: sqlite3.Connection, space_id: int, user_id: int) -> str:
    row = con.execute(
        "SELECT identity FROM couple_members WHERE space_id = ? AND user_id = ?",
        (space_id, user_id),
    ).fetchone()
    return clean_identity(row["identity"] if row else "")


def parse_reminder_time(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="请选择提醒时间")
    try:
        selected = dt.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="提醒时间格式不正确") from exc
    if selected.tzinfo is None:
        selected = selected.replace(tzinfo=CHINA_TZ)
    selected_utc = selected.astimezone(timezone.utc).replace(microsecond=0)
    if selected_utc <= dt.now(timezone.utc):
        raise HTTPException(status_code=400, detail="提醒时间不能早于现在")
    return selected_utc.isoformat(timespec="seconds")


def clean_reminder_content(value: str) -> str:
    content = re.sub(r"\s+", " ", (value or "").strip())
    if not content:
        raise HTTPException(status_code=400, detail="提醒内容不能为空")
    if len(content) > 200:
        raise HTTPException(status_code=400, detail="提醒内容最多 200 字")
    return content


def other_member(con: sqlite3.Connection, couple_id: int, user_id: int) -> sqlite3.Row:
    row = con.execute(
        """
        SELECT m.user_id, m.identity, m.display_name
        FROM couple_members m
        WHERE m.space_id = ? AND m.user_id != ?
        ORDER BY m.id ASC
        LIMIT 1
        """,
        (couple_id, user_id),
    ).fetchone()
    if not row:
        raise HTTPException(status_code=400, detail="还没有绑定另一半，暂时不能创建提醒")
    return row


def reminder_row(row: sqlite3.Row | dict[str, Any], current_user_id: int | None = None) -> dict[str, Any]:
    item = dict(row)
    creator_name = item.pop("creator_name", "") or item.pop("creator_display_name", "") or "我"
    receiver_name = item.pop("receiver_name", "") or item.pop("receiver_display_name", "") or "TA"
    item["creator_name"] = normalize_identity_label(creator_name) or "我"
    item["receiver_name"] = normalize_identity_label(receiver_name) or "TA"
    if current_user_id is not None:
        item["mine"] = int(item.get("creator_user_id") or 0) == int(current_user_id)
        item["received"] = int(item.get("receiver_user_id") or 0) == int(current_user_id)
    return item


def reminder_select_sql(where: str = "") -> str:
    return f"""
        SELECT r.*,
               COALESCE(cm_creator.display_name, '') AS creator_name,
               COALESCE(cm_receiver.display_name, '') AS receiver_name
        FROM reminders r
        LEFT JOIN couple_members cm_creator
          ON cm_creator.space_id = r.couple_id AND cm_creator.user_id = r.creator_user_id
        LEFT JOIN couple_members cm_receiver
          ON cm_receiver.space_id = r.couple_id AND cm_receiver.user_id = r.receiver_user_id
        {where}
    """


async def space_presence(space: dict[str, Any]) -> dict[str, Any]:
    con = db()
    rows = con.execute(
        """
        SELECT identity, device_type, COUNT(*) AS count
        FROM push_subscriptions
        WHERE space_id = ?
        GROUP BY identity, device_type
        """,
        (space["id"],),
    ).fetchall()
    con.close()
    push_map = {(row["identity"], clean_device_type(row["device_type"])): int(row["count"]) for row in rows}
    identities: dict[str, dict[str, Any]] = {}
    for identity in ("male", "female"):
        computer_live, mobile_live = await asyncio.gather(
            asyncio.to_thread(hub.identity_device_online, int(space["id"]), identity, "desktop"),
            asyncio.to_thread(hub.identity_device_online, int(space["id"]), identity, "mobile"),
        )
        computer_online = computer_live or push_map.get((identity, "desktop"), 0) > 0
        mobile_online = mobile_live or push_map.get((identity, "mobile"), 0) > 0
        identities[identity] = {
            "identity": identity,
            "name": identity_name(space, identity),
            "computer_online": computer_online,
            "mobile_online": mobile_online,
            "online": computer_online or mobile_online,
        }
    return {"space_id": int(space["id"]), "identities": identities}


def load_member_ids_for_space(space_id: int) -> list[int]:
    con = db()
    try:
        return member_ids(con, space_id)
    finally:
        con.close()


hub = PresenceHub(
    redis_module=redis,
    redis_url=REDIS_URL,
    presence_key_prefix=PRESENCE_KEY_PREFIX,
    presence_ttl_seconds=PRESENCE_TTL_SECONDS,
    process_id=PROCESS_ID,
    member_ids_loader=load_member_ids_for_space,
    clean_identity=clean_identity,
    clean_device_type=clean_device_type,
    now_iso=now_iso,
    logger=logger,
)


def session_is_active(user_id: int, session_id: str) -> bool:
    con = db()
    try:
        row = con.execute(
            "SELECT expires_at FROM user_sessions WHERE user_id = ? AND session_id = ? AND revoked_at IS NULL",
            (user_id, session_id),
        ).fetchone()
        return bool(row and dt.fromisoformat(row["expires_at"]) > dt.now(timezone.utc))
    finally:
        con.close()


async def presence_heartbeat(ws: WebSocket, user_id: int, session_id: str) -> None:
    try:
        while True:
            await asyncio.sleep(PRESENCE_HEARTBEAT_SECONDS)
            if not await asyncio.to_thread(session_is_active, user_id, session_id):
                await ws.close(code=4401, reason="Session expired")
                return
            await asyncio.to_thread(hub.refresh_ws_presence, ws)
    except asyncio.CancelledError:
        return


@app.on_event("startup")
def on_startup() -> None:
    validate_runtime_config()
    init_db()
    configure_database()
    hub.configure_presence_store()
    ensure_upload_dir()
    removed_music = cleanup_legacy_default_music()
    if removed_music:
        logger.info("Removed %s retired default music track(s) during startup", removed_music)
    removed_references = cleanup_background_references_on_startup()
    if removed_references:
        logger.info("Removed %s temporary background reference(s) during startup", removed_references)








def claim_due_reminder(reminder_id: int, due_at: str) -> dict[str, Any] | None:
    con = db()
    try:
        con.execute("BEGIN IMMEDIATE")
        updated_at = now_iso()
        cur = con.execute(
            """
            UPDATE reminders
            SET status = 'processing', updated_at = ?, failure_reason = ''
            WHERE id = ?
              AND remind_at <= ?
              AND (
                status = 'pending'
                OR (status = 'failed' AND retry_count < ?)
              )
            """,
            (updated_at, reminder_id, due_at, REMINDER_MAX_RETRIES),
        )
        if cur.rowcount != 1:
            con.rollback()
            return None
        row = con.execute(reminder_select_sql("WHERE r.id = ?"), (reminder_id,)).fetchone()
        con.commit()
        return reminder_row(row) if row else None
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


async def deliver_reminder(item: dict[str, Any]) -> None:
    reminder_id = int(item["id"])
    couple_id = int(item["couple_id"])
    receiver_id = int(item["receiver_user_id"])
    creator_id = int(item["creator_user_id"])
    content = item["content"]
    push_error = ""
    try:
        delivered_payload = {
            **item,
            "status": "sent",
            "sent_at": now_iso(),
        }
        await hub.send_user(
            receiver_id,
            {
                "type": "reminder",
                "space_id": couple_id,
                "payload": delivered_payload,
            },
        )
        push_result = await asyncio.to_thread(
            send_push_to_user_report,
            couple_id,
            receiver_id,
            push_payload("提醒TA", content, f"reminder-{reminder_id}", "/"),
        )
        if push_result.get("errors") and int(push_result.get("sent") or 0) <= 0:
            push_error = "系统通知未送达：" + "；".join(push_result["errors"][:2])
        sent_at = now_iso()
        con = db()
        try:
            con.execute(
                """
                UPDATE reminders
                SET status = 'sent', sent_at = ?, failure_reason = ?, updated_at = ?
                WHERE id = ? AND status = 'processing'
                """,
                (sent_at, push_error[:500], sent_at, reminder_id),
            )
            con.commit()
            row = con.execute(reminder_select_sql("WHERE r.id = ?"), (reminder_id,)).fetchone()
        finally:
            con.close()
        if row:
            payload = reminder_row(row)
            await hub.send_user(receiver_id, {"type": "reminder_update", "space_id": couple_id, "payload": payload})
            if creator_id != receiver_id:
                await hub.send_user(creator_id, {"type": "reminder_update", "space_id": couple_id, "payload": payload})
    except Exception as exc:
        reason = str(exc)[:500]
        failed_at = now_iso()
        con = db()
        try:
            retry_row = con.execute("SELECT retry_count FROM reminders WHERE id = ?", (reminder_id,)).fetchone()
            next_retry = int(retry_row["retry_count"] or 0) + 1 if retry_row else 1
            con.execute(
                """
                UPDATE reminders
                SET status = 'failed', retry_count = ?, failure_reason = ?, updated_at = ?
                WHERE id = ? AND status = 'processing'
                """,
                (next_retry, reason, failed_at, reminder_id),
            )
            con.commit()
        finally:
            con.close()


async def scan_due_reminders_once() -> None:
    due_at = now_iso()
    stale_processing_before = (dt.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")
    con = db()
    try:
        con.execute(
            """
            UPDATE reminders
            SET status = 'failed', failure_reason = 'processing timeout', retry_count = retry_count + 1, updated_at = ?
            WHERE status = 'processing' AND updated_at < ? AND retry_count < ?
            """,
            (due_at, stale_processing_before, REMINDER_MAX_RETRIES),
        )
        rows = con.execute(
            """
            SELECT id FROM reminders
            WHERE remind_at <= ?
              AND (
                status = 'pending'
                OR (status = 'failed' AND retry_count < ?)
              )
            ORDER BY remind_at ASC
            LIMIT 20
            """,
            (due_at, REMINDER_MAX_RETRIES),
        ).fetchall()
        con.commit()
    finally:
        con.close()
    for row in rows:
        item = await asyncio.to_thread(claim_due_reminder, int(row["id"]), due_at)
        if item:
            await deliver_reminder(item)


async def reminder_worker() -> None:
    try:
        while True:
            try:
                await scan_due_reminders_once()
            except Exception as exc:
                logger.warning("reminder scan failed: %s", exc)
            await asyncio.sleep(REMINDER_SCAN_INTERVAL_SECONDS)
    except asyncio.CancelledError:
        return


@app.on_event("startup")
async def start_reminder_worker() -> None:
    global reminder_worker_task
    if reminder_worker_task is None or reminder_worker_task.done():
        reminder_worker_task = asyncio.create_task(reminder_worker())


@app.on_event("shutdown")
async def stop_reminder_worker() -> None:
    global reminder_worker_task
    if reminder_worker_task:
        reminder_worker_task.cancel()
        await reminder_worker_task
        reminder_worker_task = None












































































































def wind_direction(deg: float) -> str:
    names = ["北风", "东北风", "东风", "东南风", "南风", "西南风", "西风", "西北风"]
    return names[round(deg / 45) % 8]


COMMON_CITY_COORDS = {
    "北京": (39.9042, 116.4074),
    "上海": (31.2304, 121.4737),
    "广州": (23.1291, 113.2644),
    "深圳": (22.5431, 114.0579),
    "大连": (38.9140, 121.6147),
    "杭州": (30.2741, 120.1551),
    "南京": (32.0603, 118.7969),
    "成都": (30.5728, 104.0668),
    "重庆": (29.5630, 106.5516),
    "武汉": (30.5928, 114.3055),
    "西安": (34.3416, 108.9398),
    "天津": (39.3434, 117.3616),
    "青岛": (36.0671, 120.3826),
    "苏州": (31.2989, 120.5853),
    "商丘": (34.4143, 115.6561),
    "长沙": (28.2282, 112.9388),
    "郑州": (34.7466, 113.6254),
    "厦门": (24.4798, 118.0894),
    "福州": (26.0745, 119.2965),
    "沈阳": (41.8057, 123.4315),
    "哈尔滨": (45.8038, 126.5349),
    "长春": (43.8171, 125.3235),
    "济南": (36.6512, 117.1201),
    "合肥": (31.8206, 117.2272),
    "南昌": (28.6820, 115.8582),
    "昆明": (25.0389, 102.7183),
    "贵阳": (26.6470, 106.6302),
    "南宁": (22.8170, 108.3669),
    "海口": (20.0440, 110.1999),
    "石家庄": (38.0428, 114.5149),
    "太原": (37.8706, 112.5489),
    "呼和浩特": (40.8426, 111.7492),
    "兰州": (36.0611, 103.8343),
    "银川": (38.4872, 106.2309),
    "西宁": (36.6171, 101.7782),
    "乌鲁木齐": (43.8256, 87.6168),
    "拉萨": (29.6520, 91.1721),
}
Image.MAX_IMAGE_PIXELS = IMAGE_MAX_PIXELS

WEATHER_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}
GEOCODE_CACHE: dict[str, dict[str, Any]] = {}
WTTR_CODE_LABELS = {
    113: "晴",
    116: "多云",
    119: "多云",
    122: "阴",
    143: "雾",
    176: "阵雨",
    179: "雨夹雪",
    182: "雨夹雪",
    185: "冻雨",
    200: "雷雨",
    227: "吹雪",
    230: "暴雪",
    248: "雾",
    260: "雾",
    263: "小雨",
    266: "毛毛雨",
    281: "冻雨",
    284: "冻雨",
    293: "小雨",
    296: "小雨",
    299: "中雨",
    302: "中雨",
    305: "大雨",
    308: "大雨",
    311: "冻雨",
    314: "冻雨",
    317: "雨夹雪",
    320: "小雪",
    323: "小雪",
    326: "小雪",
    329: "中雪",
    332: "大雪",
    335: "大雪",
    338: "大雪",
    350: "冰粒",
    353: "阵雨",
    356: "中雨",
    359: "大雨",
    362: "雨夹雪",
    365: "雨夹雪",
    368: "小雪",
    371: "大雪",
    374: "冰粒",
    377: "冰粒",
    386: "雷阵雨",
    389: "雷雨",
    392: "雷阵雪",
    395: "大雪",
}


def city_from_common_coords(name: str) -> dict[str, Any] | None:
    clean = name.strip().replace("市", "").replace("省", "")
    for city, (lat, lon) in COMMON_CITY_COORDS.items():
        if city in clean:
            return {"name": city, "lat": lat, "lon": lon}
    return None


async def geocode_city(client: httpx.AsyncClient, name: str) -> dict[str, Any] | None:
    clean = name.strip()
    if not clean:
        return None
    known = city_from_common_coords(clean)
    if known:
        return known

    cache_key = clean.replace(" ", "").replace("市", "").replace("省", "")
    cached = GEOCODE_CACHE.get(cache_key)
    if cached:
        return dict(cached)

    queries = [clean]
    pinyin_query = "".join(lazy_pinyin(cache_key)).strip()
    if pinyin_query and pinyin_query.casefold() != clean.casefold():
        queries.append(pinyin_query)

    candidates: list[dict[str, Any]] = []
    for query in queries:
        try:
            res = await client.get(
                "https://geocoding-api.open-meteo.com/v1/search",
                params={"name": query, "count": 5, "language": "zh", "format": "json"},
            )
            data = res.raise_for_status().json()
            candidates.extend(
                item
                for item in (data.get("results") or [])
                if str(item.get("country_code") or "").upper() == "CN"
            )
        except Exception:
            continue
    if not candidates:
        return None

    def normalized(value: Any) -> str:
        return str(value or "").replace(" ", "").replace("市", "").replace("省", "")

    def candidate_score(item: dict[str, Any]) -> tuple[int, int]:
        score = 0
        if normalized(item.get("admin2")) == cache_key:
            score += 100
        if normalized(item.get("name")) == cache_key:
            score += 30
        score += {"PPLA": 50, "PPLA2": 45, "PPLA3": 25, "PPLA4": 10}.get(
            str(item.get("feature_code") or ""),
            0,
        )
        return score, int(item.get("population") or 0)

    first = max(candidates, key=candidate_score)
    resolved = {
        "name": clean.replace("市", "").strip(),
        "lat": first["latitude"],
        "lon": first["longitude"],
    }
    GEOCODE_CACHE[cache_key] = resolved
    return dict(resolved)


def distance_km(a: dict[str, Any], b: dict[str, Any]) -> float:
    radius = 6371.0
    lat1, lon1, lat2, lon2 = map(radians, [a["lat"], a["lon"], b["lat"], b["lon"]])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return round(2 * radius * asin(sqrt(h)), 2)


def wttr_weather_icon(code: int) -> str:
    if code in {113}:
        return "sunny"
    if code in {116, 119}:
        return "cloudy"
    if code in {122}:
        return "overcast"
    if code in {143, 248, 260}:
        return "fog"
    if code in {263, 266}:
        return "drizzle"
    if code in {176, 293, 296, 299, 302, 305, 308, 353, 356, 359}:
        return "rain"
    if code in {179, 182, 185, 281, 284, 311, 314, 317, 362, 365, 350, 374, 377}:
        return "shower"
    if code in {200, 386, 389}:
        return "thunderstorm"
    if code in {227, 230, 320, 323, 326, 329, 332, 335, 338, 368, 371, 392, 395}:
        return "snow"
    return "cloudy"


def wttr_label(code: int, fallback: str = "") -> str:
    return WTTR_CODE_LABELS.get(code) or fallback or "天气变化中"


def safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


async def fetch_wttr_weather(client: httpx.AsyncClient, city: dict[str, Any]) -> dict[str, Any] | None:
    try:
        res = await client.get(f"https://wttr.in/{quote(str(city['name']))}", params={"format": "j1"})
        data = res.raise_for_status().json()
        current = (data.get("current_condition") or [None])[0] or {}
        code = safe_int(current.get("weatherCode"))
        forecasts = []
        for item in (data.get("weather") or [])[:5]:
            hourly = item.get("hourly") or []
            sample = hourly[min(4, len(hourly) - 1)] if hourly else {}
            day_code = safe_int(sample.get("weatherCode"), code)
            forecasts.append({
                "date": item.get("date", ""),
                "high": safe_int(item.get("maxtempC")),
                "low": safe_int(item.get("mintempC")),
                "condition": wttr_label(day_code),
                "icon": wttr_weather_icon(day_code),
                "weekday": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][dt.strptime(item["date"], "%Y-%m-%d").weekday()] if item.get("date") else "",
            })
        wind_degree = safe_int(current.get("winddirDegree"), -1)
        return {
            "identity": "",
            "city": city["name"],
            "temperature": safe_int(current.get("temp_C")),
            "condition": wttr_label(code),
            "icon": wttr_weather_icon(code),
            "wind": wind_direction(wind_degree) if wind_degree >= 0 else "--",
            "source": "wttr.in 备用接口",
            "forecast": forecasts,
        }
    except Exception:
        return None


























QUICK_INTERACTION_LABELS = {
    "miss_you": "想你了",
    "what_doing": "在干嘛",
    "drink_water": "多喝水",
    "unhappy": "he~tui",
    "weather": "天气关心",
}

QUICK_INTERACTION_TEXTS = {
    "miss_you": [
        "突然好想{receiver}，想把这一秒悄悄送过去。",
        "{sender}发出一颗想念小信号，目的地是{receiver}。",
        "今天的风刚好，适合告诉{receiver}：我想你了。",
        "{sender}把想念揉成一颗小心心，送给{receiver}。",
        "这一秒有点想{receiver}，比上一秒还多一点。",
        "{sender}偷偷按下想你按钮，让{receiver}快点收到。",
        "想念正在路上，轻轻飞向{receiver}。",
        "{sender}的心动小信号，已经发给{receiver}啦。",
        "不忙的时候也想{receiver}，忙的时候更想。",
        "{receiver}，有人刚刚很认真地想你了一下。",
    ],
    "what_doing": [
        "{sender}想知道{receiver}现在在干嘛。",
        "小问号出发啦，去看看{receiver}在忙什么。",
        "{sender}有点好奇，{receiver}是不是也在偷偷想人。",
        "叮咚，{sender}向{receiver}发送了一个在干嘛。",
        "{receiver}在干嘛呀，{sender}的好奇心冒出来了。",
        "一个轻轻的小问号，飞到了{receiver}身边。",
        "{sender}想戳戳{receiver}：现在在做什么呢。",
        "这条消息没有别的意思，就是想找{receiver}说说话。",
        "{sender}的小问号排队出发，第一站是{receiver}。",
        "{receiver}，有人想知道你此刻的小日常。",
    ],
    "drink_water": [
        "{sender}提醒{receiver}喝口水，别忙到忘记自己。",
        "多喝水提醒送达，{receiver}要照顾好自己。",
        "{sender}给{receiver}递来一杯温柔的水。",
        "{receiver}，该喝一口水啦，这是{sender}的提醒。",
        "再忙也要喝水，{sender}已经替{receiver}记着了。",
        "一杯水小提醒，从{sender}送到{receiver}身边。",
        "{sender}说：{receiver}先喝水，再继续忙。",
        "补水时间到，{receiver}要乖乖喝一口。",
        "{sender}把关心装进水杯里，递给{receiver}。",
        "{receiver}今天也要好好喝水，好好被爱。",
    ],
}


def quick_interaction_fallback(
    kind: str,
    sender_name: str,
    receiver_name: str,
    context: dict[str, str],
    sequence: int = 0,
    notify_partner: bool = True,
) -> str:
    if kind == "weather":
        city = context.get("city") or "那边"
        condition = context.get("condition") or "天气有变化"
        temperature = context.get("temperature") or ""
        if not notify_partner:
            weather_summary = f"{city}现在{condition}"
            if temperature:
                weather_summary += f"，{temperature}"
            return f"{weather_summary}，愿今天的风和心情都刚刚好。"
        return f"{receiver_name}的{city}{condition}，提醒TA出门照顾好自己哦。"
    if kind == "unhappy":
        return f"he~tui吐了个口水给{receiver_name}"
    if kind in QUICK_INTERACTION_TEXTS:
        pool = QUICK_INTERACTION_TEXTS[kind]
        template = pool[sequence % len(pool)]
        return template.format(sender=sender_name, receiver=receiver_name)
    fallbacks = {
        "miss_you": f"突然很想{receiver_name}，想把这一秒的心动也告诉TA。",
        "what_doing": f"有点好奇{receiver_name}在干嘛，是不是也偷偷想我了。",
        "drink_water": f"提醒{receiver_name}喝口水，再忙也要好好照顾自己。",
    }
    return fallbacks.get(kind, f"{sender_name}给{receiver_name}送来了一条小小的关心。")


async def generate_weather_interaction_variants(
    sender_name: str,
    receiver_name: str,
    context: dict[str, str],
    notify_partner: bool = True,
) -> tuple[list[str], bool]:
    city = context.get("city") or "那边"
    condition = context.get("condition") or "天气有变化"
    temperature = context.get("temperature") or ""
    weather_summary = f"{city}{condition}"
    if temperature:
        weather_summary += f"，{temperature}"
    if notify_partner:
        fallbacks = [
            f"{receiver_name}那边{condition}，出门记得照顾好自己。",
            f"{city}今天{condition}，把这份天气关心送给{receiver_name}。",
            f"看到{city}的天气，忽然想提醒{receiver_name}多注意。",
            f"{receiver_name}，{city}今天{condition}，出门要当心哦。",
            f"天气隔着距离，也把关心送到了{city}。",
            f"{city}现在{condition}，愿{receiver_name}今天舒服一点。",
            f"替{receiver_name}看了眼天气，记得照顾好自己。",
            f"{city}的天气有变化，{receiver_name}出门多留意。",
            f"今天的天气提醒，已经轻轻送到{receiver_name}身边。",
            f"不在同一座城，也会认真关心{receiver_name}的天气。",
        ]
    else:
        fallbacks = [
            f"{weather_summary}，今天也要舒服地过。",
            f"{city}现在{condition}，适合按自己的节奏生活。",
            f"看一眼{city}的天气，也照顾一下今天的心情。",
            f"{weather_summary}，出门前记得准备好。",
            f"今天的{city}{condition}，愿一切都刚刚好。",
            f"{city}天气已收到，今天也要好好照顾自己。",
            f"{condition}的{city}，藏着今天的小小日常。",
            f"{weather_summary}，慢慢过好今天。",
            f"看看{city}的天气，再安心安排今天。",
            f"{city}今天{condition}，愿心情一直晴朗。",
        ]
    fallback_variants = [re.sub(r"\s+", " ", line).strip()[:24] for line in fallbacks]
    if not DEEPSEEK_API_KEY:
        return fallback_variants, False
    weather_detail = (
        f"城市：{city}；天气：{condition}；温度：{temperature or '未知'}。"
    )
    if not notify_partner:
        audience_instruction = (
            "这是发送者点击自己的城市天气。只自然描述本地天气、体感或适合做的事情；"
            "不要写‘提醒自己’、‘提醒TA’、‘对方’，也不要把发送者称为第三人称。"
        )
    else:
        audience_instruction = (
            "这是发送者点击对方的城市天气，可以自然表达对对方的天气关心，适当提到对方昵称。"
        )
    prompt = (
        "请一次写10句双人网站天气弹幕，返回严格的JSON字符串数组，不要代码块、标题或解释。"
        "每句12到22个汉字，彼此表达不同，自然、温柔、口语化，不油腻，不夸张。"
        f"发送者昵称：{sender_name}；对方昵称：{receiver_name}。"
        f"{weather_detail}{audience_instruction}"
    )
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            response = await client.post(
                DEEPSEEK_API_URL,
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": DEEPSEEK_MODEL,
                    "messages": [
                        {"role": "system", "content": "你负责为双人互动生成简短、克制、温柔的中文句子。"},
                        {"role": "user", "content": prompt},
                    ],
                    "thinking": {"type": "disabled"},
                    "temperature": 0.9,
                    "max_tokens": 500,
                    "stream": False,
                },
            )
            response.raise_for_status()
            data = response.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list):
                text = "".join(
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in content
                )
            elif isinstance(content, dict):
                text = str(content.get("text") or content.get("content") or "")
            else:
                text = ""
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
            variants: list[str] = []
            try:
                parsed = json.loads(cleaned)
                if isinstance(parsed, list):
                    variants = [str(item) for item in parsed]
            except Exception:
                variants = re.split(r"\n+|(?<=。)\s*", cleaned)
            normalized: list[str] = []
            for item in variants:
                line = re.sub(r"^\s*(?:\d+[.、)]|[-*])\s*", "", item)
                line = re.sub(r"\s+", " ", line).strip().strip('"“”[]')[:24]
                if line and line not in normalized:
                    normalized.append(line)
            generated_count = len(normalized)
            for fallback_line in fallback_variants:
                if len(normalized) >= WEATHER_AI_VARIANTS_PER_DAY:
                    break
                if fallback_line not in normalized:
                    normalized.append(fallback_line)
            return normalized[:WEATHER_AI_VARIANTS_PER_DAY], generated_count > 0
    except Exception as exc:
        logger.warning("DeepSeek weather variants failed: %s", str(exc)[:160])
        return fallback_variants, False


def message_insight_fallback(sender_name: str, viewer_name: str, content: str) -> str:
    short = re.sub(r"\s+", " ", content).strip()[:14]
    if sender_name == viewer_name:
        return f"这句悄悄话藏着认真心意：{short}"
    return f"{sender_name}正轻轻靠近你：{short}"


async def generate_message_insight_text(
    sender_name: str,
    viewer_name: str,
    content: str,
    fallback: str,
    context_items: list[dict[str, str]] | None = None,
) -> str:
    if not DEEPSEEK_API_KEY:
        return fallback
    context_lines = []
    for item in (context_items or [])[-10:]:
        name = re.sub(r"\s+", " ", str(item.get("user_name") or "TA")).strip()[:20]
        text = re.sub(r"\s+", " ", str(item.get("content") or "")).strip()[:90]
        if text:
            context_lines.append(f"{name}：{text}")
    context_text = "\n".join(context_lines) or "暂无上下文"
    prompt = (
        "请根据双人网站里的一条悄悄话，生成一条会从屏幕上方飘过的中文弹幕。\n"
        "要求：只输出一句话，不要标题、不要引号、不要解释；长度 14 到 28 个中文字符；"
        "语气可爱、温柔、像在读懂两个人的小情绪；不要油腻，不要夸张，不要暴露隐私。\n"
        "请结合最近 10 条悄悄话的上下文，但最终只围绕当前被点击的这一句生成。\n"
        "如果上下文和当前这句关系不大，就用当前这句本身的情绪，不要编造新剧情。\n"
        f"当前点击查看的人：{viewer_name}\n"
        f"这条悄悄话发送人：{sender_name}\n"
        f"最近 10 条上下文：\n{context_text}\n"
        f"当前被点击的悄悄话：{content[:200]}"
    )
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=4.0)) as client:
            response = await client.post(
                DEEPSEEK_API_URL,
                headers={"Authorization": f"Bearer {DEEPSEEK_API_KEY}", "Content-Type": "application/json"},
                json={
                    "model": DEEPSEEK_MODEL,
                    "messages": [
                        {"role": "system", "content": "你负责为双人网页生成短小、温柔、克制的中文弹幕。"},
                        {"role": "user", "content": prompt},
                    ],
                    "thinking": {"type": "disabled"},
                    "temperature": 0.82,
                    "max_tokens": 80,
                    "stream": False,
                },
            )
            response.raise_for_status()
            data = response.json()
            content_value = data.get("choices", [{}])[0].get("message", {}).get("content")
            if isinstance(content_value, str):
                text = content_value
            elif isinstance(content_value, list):
                text = "".join(
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in content_value
                )
            elif isinstance(content_value, dict):
                text = str(content_value.get("text") or content_value.get("content") or "")
            else:
                text = ""
            text = re.sub(r"\s+", " ", text).strip().strip('"“”')
            return text[:32] if text else fallback
    except Exception as exc:
        logger.warning("DeepSeek message insight failed: %s", str(exc)[:160])
        return fallback


def quick_interaction_row(space: dict[str, Any], row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    item["from_name"] = identity_name(space, item.get("from_identity", "male"))
    item["to_name"] = identity_name(space, item.get("to_identity", "female"))
    try:
        item["context"] = json.loads(item.pop("context_json", "{}") or "{}")
    except Exception:
        item["context"] = {}
    if item.get("kind") == "weather":
        if item.get("from_user") != item.get("to_user"):
            item["receiver_text"] = (
                item["context"].get("weather_receiver_text")
                or f"{item.get('ai_text') or ''}（来自{item['from_name']}的关心）"
            )
        else:
            item["receiver_text"] = item.get("ai_text") or ""
    elif item.get("kind") in QUICK_INTERACTION_LABELS and item.get("from_user") != item.get("to_user"):
        item["receiver_text"] = f"{item.get('ai_text') or ''}（来自{item['from_name']}）"
    return item












































def validate_background_generation_request(data: BackgroundGenerateIn) -> list[int]:
    reference_ids = [int(item) for item in data.reference_ids if isinstance(item, int) or str(item).isdigit()]
    if not reference_ids:
        raise HTTPException(status_code=400, detail="请至少选择一张参考图")
    if len(reference_ids) > BACKGROUND_GENERATION_REFERENCE_LIMIT:
        raise HTTPException(status_code=400, detail=f"一次最多选择 {BACKGROUND_GENERATION_REFERENCE_LIMIT} 张参考图")
    if len(set(reference_ids)) != len(reference_ids):
        raise HTTPException(status_code=400, detail="参考图不能重复选择")
    if data.style_key not in ENABLED_BACKGROUND_STYLE_KEYS:
        raise HTTPException(status_code=400, detail="背景风格不存在")
    return reference_ids


def cleanup_background_references_after_job(space_id: int, reference_ids: list[int], job_id: int) -> list[int]:
    normalized_ids = sorted({int(item) for item in reference_ids if str(item).isdigit()})
    if not normalized_ids:
        return []

    con = db()
    rows: list[sqlite3.Row] = []
    try:
        con.execute("BEGIN IMMEDIATE")
        active_rows = con.execute(
            """
            SELECT reference_ids
            FROM background_generation_jobs
            WHERE space_id = ? AND id != ? AND status IN ('pending', 'running')
            """,
            (space_id, job_id),
        ).fetchall()
        active_reference_ids: set[int] = set()
        for active_row in active_rows:
            try:
                active_reference_ids.update(
                    int(item)
                    for item in json.loads(active_row["reference_ids"] or "[]")
                    if str(item).isdigit()
                )
            except (TypeError, ValueError, json.JSONDecodeError):
                continue

        removable_ids = [item for item in normalized_ids if item not in active_reference_ids]
        if not removable_ids:
            con.commit()
            return []
        placeholders = ",".join("?" for _ in removable_ids)
        rows = con.execute(
            f"SELECT id, filename FROM background_references WHERE space_id = ? AND id IN ({placeholders})",
            (space_id, *removable_ids),
        ).fetchall()
        if rows:
            row_ids = [int(row["id"]) for row in rows]
            row_placeholders = ",".join("?" for _ in row_ids)
            con.execute(
                f"DELETE FROM background_references WHERE space_id = ? AND id IN ({row_placeholders})",
                (space_id, *row_ids),
            )
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    for row in rows:
        (space_background_reference_dir(space_id) / row["filename"]).unlink(missing_ok=True)
    return [int(row["id"]) for row in rows]


def cleanup_background_references_on_startup() -> int:
    con = db()
    rows: list[sqlite3.Row] = []
    try:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute("SELECT id, space_id, filename FROM background_references").fetchall()
        con.execute(
            """
            UPDATE background_generation_jobs
            SET status = 'failed', error_message = ?, updated_at = ?
            WHERE status IN ('pending', 'running')
            """,
            ("服务重启，临时参考图已清理，请重新上传后生成", now_iso()),
        )
        con.execute("DELETE FROM background_references")
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()

    for row in rows:
        (space_background_reference_dir(int(row["space_id"])) / row["filename"]).unlink(missing_ok=True)
    return len(rows)


async def process_background_generation_job(job_id: int) -> None:
    con = db()
    job = con.execute("SELECT * FROM background_generation_jobs WHERE id = ?", (job_id,)).fetchone()
    if not job:
        con.close()
        return
    if job["status"] not in {"pending", "running"}:
        con.close()
        return
    space_id = int(job["space_id"])
    user_id = int(job["user_id"])
    identity = str(job["identity"])
    style_key = str(job["style_key"])
    try:
        reference_ids = json.loads(job["reference_ids"] or "[]")
    except json.JSONDecodeError:
        reference_ids = []
    con.execute("UPDATE background_generation_jobs SET status = 'running', updated_at = ? WHERE id = ?", (now_iso(), job_id))
    con.commit()
    running_job = con.execute("SELECT * FROM background_generation_jobs WHERE id = ?", (job_id,)).fetchone()
    con.close()
    await hub.broadcast_space(space_id, {"type": "background", "payload": {"action": "job_update", "job": background_job_row(running_job)}})

    filename = ""
    try:
        if not reference_ids:
            raise HTTPException(status_code=400, detail="请至少选择一张参考图")
        placeholders = ",".join("?" for _ in reference_ids)
        con = db()
        rows = con.execute(
            f"SELECT * FROM background_references WHERE space_id = ? AND id IN ({placeholders})",
            (space_id, *reference_ids),
        ).fetchall()
        con.close()
        if len(rows) != len(reference_ids):
            raise HTTPException(status_code=404, detail="有参考图不属于当前空间")

        image_bytes, content_type, suffix, prompt = await generate_background_image(list(rows), style_key)
        style = background_style(style_key)
        filename = f"{uuid.uuid4().hex}{suffix}"
        path = space_background_dir(space_id) / filename
        path.write_bytes(image_bytes)

        con = db()
        try:
            con.execute("UPDATE space_backgrounds SET is_current = 0 WHERE space_id = ?", (space_id,))
            cur = con.execute(
                """
                INSERT INTO space_backgrounds(
                    space_id, user_id, identity, filename, original_name, content_type, size,
                    source_type, style_key, style_label, prompt_text, reference_ids, is_current, motion_enabled, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ai', ?, ?, ?, ?, 1, 0, ?)
                """,
                (
                    space_id,
                    user_id,
                    identity,
                    filename,
                    f"{style['label']}背景{suffix}",
                    content_type,
                    len(image_bytes),
                    style_key,
                    style["label"],
                    prompt,
                    json.dumps(reference_ids),
                    now_iso(),
                ),
            )
            row = con.execute("SELECT * FROM space_backgrounds WHERE id = ? AND space_id = ?", (cur.lastrowid, space_id)).fetchone()
            retained_ids = [
                int(item["id"])
                for item in con.execute(
                    "SELECT id FROM space_backgrounds WHERE space_id = ? ORDER BY id DESC LIMIT ?",
                    (space_id, BACKGROUND_GENERATED_RETAIN_LIMIT),
                ).fetchall()
            ]
            retain_placeholders = ",".join("?" for _ in retained_ids)
            old_backgrounds = con.execute(
                f"SELECT id, filename FROM space_backgrounds WHERE space_id = ? AND id NOT IN ({retain_placeholders})",
                (space_id, *retained_ids),
            ).fetchall()
            con.execute(
                f"DELETE FROM space_backgrounds WHERE space_id = ? AND id NOT IN ({retain_placeholders})",
                (space_id, *retained_ids),
            )
            con.execute(
                """
                UPDATE background_generation_jobs
                SET status = 'succeeded', background_id = ?, error_message = '', updated_at = ?
                WHERE id = ?
                """,
                (row["id"], now_iso(), job_id),
            )
            con.commit()
            for old_background in old_backgrounds:
                (space_background_dir(space_id) / old_background["filename"]).unlink(missing_ok=True)
        except Exception:
            con.rollback()
            path.unlink(missing_ok=True)
            raise
        finally:
            con.close()
        await hub.broadcast_space(space_id, {"type": "background", "payload": {"action": "generate", "item": background_row(row)}})
    except Exception as exc:
        if filename:
            (space_background_dir(space_id) / filename).unlink(missing_ok=True)
        detail = getattr(exc, "detail", None) or "AI 背景生成失败，请稍后再试"
        logger.warning("Background generation job %s failed: %s", job_id, detail)
        con = db()
        con.execute(
            """
            UPDATE background_generation_jobs
            SET status = 'failed', error_message = ?, updated_at = ?
            WHERE id = ?
            """,
            (str(detail), now_iso(), job_id),
        )
        failed_job = con.execute("SELECT * FROM background_generation_jobs WHERE id = ?", (job_id,)).fetchone()
        con.commit()
        con.close()
        await hub.broadcast_space(space_id, {"type": "background", "payload": {"action": "job_update", "job": background_job_row(failed_job)}})
    finally:
        try:
            removed_reference_ids = cleanup_background_references_after_job(space_id, reference_ids, job_id)
        except Exception as cleanup_exc:
            logger.warning("Background reference cleanup failed for job %s: %s", job_id, cleanup_exc)
        else:
            if removed_reference_ids:
                await hub.broadcast_space(
                    space_id,
                    {
                        "type": "background",
                        "payload": {"action": "references_deleted", "ids": removed_reference_ids},
                    },
                )








































