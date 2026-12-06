"""Environment-backed application settings and feature limits."""

import os
import re
import uuid
from datetime import timedelta, timezone
from pathlib import Path

from init_db import DB_PATH


DEFAULT_SECRET = "change-me-for-public-couple-spaces"
APP_ENV = os.getenv("LOVE_APP_ENV", "development").lower()
IS_PRODUCTION = APP_ENV in {"production", "prod"}
SECRET = os.getenv("LOVE_APP_SECRET", DEFAULT_SECRET)
BIRTHDAY_PREVIEW_USER_ID = os.getenv("LOVE_BIRTHDAY_PREVIEW_USER_ID", "").strip()
BIRTHDAY_PREVIEW_DATE = os.getenv("LOVE_BIRTHDAY_PREVIEW_DATE", "").strip()
UPLOAD_DIR = Path(os.getenv("LOVE_UPLOAD_DIR", Path(__file__).resolve().parent.parent / "uploads"))
PHOTO_TOTAL_LIMIT = int(os.getenv("LOVE_PHOTO_TOTAL_LIMIT", str(1 * 1024 * 1024 * 1024)))
PHOTO_SINGLE_LIMIT = int(os.getenv("LOVE_PHOTO_SINGLE_LIMIT", str(10 * 1024 * 1024)))
PHOTO_BATCH_LIMIT = 10
IMAGE_MAX_PIXELS = max(1_000_000, int(os.getenv("LOVE_IMAGE_MAX_PIXELS", "25000000")))
TIME_MACHINE_PAUSED = os.getenv("LOVE_TIME_MACHINE_PAUSED", "1").strip().lower() not in {"0", "false", "no", "off"}
BACKGROUND_REFERENCE_LIMIT = 1
BACKGROUND_GENERATION_REFERENCE_LIMIT = 1
BACKGROUND_GENERATE_DAILY_LIMIT = max(1, min(2, int(os.getenv("LOVE_BACKGROUND_GENERATE_DAILY_LIMIT", "2"))))
BACKGROUND_GENERATED_RETAIN_LIMIT = max(1, min(4, int(os.getenv("LOVE_BACKGROUND_GENERATED_RETAIN_LIMIT", "4"))))
BACKGROUND_IMAGE_API_URL = os.getenv("LOVE_IMAGE_API_URL", "").strip().rstrip("/")
BACKGROUND_IMAGE_API_KEY = os.getenv("LOVE_IMAGE_API_KEY", "").strip()
BACKGROUND_IMAGE_MODEL = os.getenv("LOVE_IMAGE_MODEL", "gpt-image-2").strip()
BACKGROUND_IMAGE_SIZE = os.getenv("LOVE_IMAGE_SIZE", "1024x1024").strip()
BACKGROUND_IMAGE_QUALITY = os.getenv("LOVE_IMAGE_QUALITY", "auto").strip()
BACKGROUND_IMAGE_RETRY_STATUS = {502, 503, 504, 524}
BACKGROUND_IMAGE_MAX_ATTEMPTS = 2
MUSIC_SINGLE_LIMIT = int(os.getenv("LOVE_MUSIC_SINGLE_LIMIT", str(50 * 1024 * 1024)))
MUSIC_TOTAL_LIMIT = int(os.getenv("LOVE_MUSIC_TOTAL_LIMIT", str(300 * 1024 * 1024)))
MUSIC_TRACK_LIMIT = max(2, int(os.getenv("LOVE_MUSIC_TRACK_LIMIT", "30")))
SMS_CODE_TTL_MINUTES = int(os.getenv("LOVE_SMS_CODE_TTL_MINUTES", "10"))
SMS_CODE_COOLDOWN_SECONDS = int(os.getenv("LOVE_SMS_CODE_COOLDOWN_SECONDS", "60"))
SMS_PROVIDER = os.getenv("LOVE_SMS_PROVIDER", "").strip().lower()
REQUIRE_SMS_VERIFICATION = os.getenv("LOVE_REQUIRE_SMS_VERIFICATION", "0").strip().lower() in {"1", "true", "yes", "on"}
SMS_WEBHOOK_URL = os.getenv("LOVE_SMS_WEBHOOK_URL", "").strip()
SMS_WEBHOOK_TOKEN = os.getenv("LOVE_SMS_WEBHOOK_TOKEN", "").strip()
TENCENT_SMS_SECRET_ID = os.getenv("TENCENTCLOUD_SECRET_ID", "").strip()
TENCENT_SMS_SECRET_KEY = os.getenv("TENCENTCLOUD_SECRET_KEY", "").strip()
TENCENT_SMS_REGION = os.getenv("TENCENT_SMS_REGION", "ap-guangzhou").strip()
TENCENT_SMS_SDK_APP_ID = os.getenv("TENCENT_SMS_SDK_APP_ID", "").strip()
TENCENT_SMS_SIGN_NAME = os.getenv("TENCENT_SMS_SIGN_NAME", "").strip()
TENCENT_SMS_TEMPLATE_ID = os.getenv("TENCENT_SMS_TEMPLATE_ID", "").strip()
VAPID_PUBLIC_KEY = os.getenv("LOVE_VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.getenv("LOVE_VAPID_PRIVATE_KEY", "").strip()
VAPID_PRIVATE_KEY_FILE = os.getenv("LOVE_VAPID_PRIVATE_KEY_FILE", "").strip()
VAPID_SUBJECT = os.getenv("LOVE_VAPID_SUBJECT", "mailto:you@example.com").strip()
USER_SESSION_HOURS = int(os.getenv("LOVE_USER_SESSION_HOURS", str(24 * 30)))
MEDIA_COOKIE_NAME = "love_media_session"
CHINA_TZ = timezone(timedelta(hours=8))
REDIS_URL = os.getenv("LOVE_REDIS_URL", "redis://127.0.0.1:6379/0").strip()
PRESENCE_KEY_PREFIX = os.getenv("LOVE_PRESENCE_KEY_PREFIX", "couple-template:presence").strip() or "couple-template:presence"
PRESENCE_TTL_SECONDS = max(30, int(os.getenv("LOVE_PRESENCE_TTL_SECONDS", "75")))
PRESENCE_HEARTBEAT_SECONDS = max(10, min(30, PRESENCE_TTL_SECONDS // 3))
REMINDER_SCAN_INTERVAL_SECONDS = max(30, min(60, int(os.getenv("LOVE_REMINDER_SCAN_INTERVAL_SECONDS", "30"))))
REMINDER_MAX_RETRIES = max(1, int(os.getenv("LOVE_REMINDER_MAX_RETRIES", "3")))
REMINDER_CREATE_DAILY_LIMIT = max(1, int(os.getenv("LOVE_REMINDER_CREATE_DAILY_LIMIT", "20")))
REMINDER_CREATE_WINDOW_LIMIT = max(1, int(os.getenv("LOVE_REMINDER_CREATE_WINDOW_LIMIT", "5")))
REMINDER_CREATE_WINDOW_SECONDS = max(60, int(os.getenv("LOVE_REMINDER_CREATE_WINDOW_SECONDS", "600")))
BACKGROUND_GENERATE_GLOBAL_DAILY_LIMIT = max(5, int(os.getenv("LOVE_BACKGROUND_GENERATE_GLOBAL_DAILY_LIMIT", "50")))
BACKGROUND_GENERATE_GLOBAL_CONCURRENCY = max(1, int(os.getenv("LOVE_BACKGROUND_GENERATE_GLOBAL_CONCURRENCY", "3")))
DEEPSEEK_API_KEY = os.getenv("LOVE_DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_API_URL = os.getenv("LOVE_DEEPSEEK_API_URL", "https://api.deepseek.com/chat/completions").strip()
DEEPSEEK_MODEL = os.getenv("LOVE_DEEPSEEK_MODEL", "deepseek-v4-flash").strip()
WEATHER_AI_VARIANTS_PER_DAY = max(1, min(10, int(os.getenv("LOVE_WEATHER_AI_VARIANTS_PER_DAY", "10"))))
WEATHER_CACHE_TTL_SECONDS = int(os.getenv("LOVE_WEATHER_CACHE_TTL_SECONDS", "900"))
WEATHER_CACHE_STALE_SECONDS = int(os.getenv("LOVE_WEATHER_CACHE_STALE_SECONDS", "21600"))
QUICK_INTERACTION_COOLDOWN_SECONDS = max(5, int(os.getenv("LOVE_QUICK_INTERACTION_COOLDOWN_SECONDS", "15")))
MESSAGE_INSIGHT_DAILY_AI_LIMIT = max(1, int(os.getenv("LOVE_MESSAGE_INSIGHT_DAILY_AI_LIMIT", "50")))
MESSAGE_INSIGHT_MINUTE_LIMIT = max(1, int(os.getenv("LOVE_MESSAGE_INSIGHT_MINUTE_LIMIT", "7")))
MESSAGE_INSIGHT_WINDOW_SECONDS = max(10, int(os.getenv("LOVE_MESSAGE_INSIGHT_WINDOW_SECONDS", "60")))
PROCESS_ID = uuid.uuid4().hex
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")
PHOTO_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
MUSIC_TYPES = {
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mp4": ".m4a",
    "audio/aac": ".aac",
    "audio/ogg": ".ogg",
    "audio/flac": ".flac",
    "audio/x-flac": ".flac",
}
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "LOVE_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174",
    ).split(",")
    if origin.strip()
]
