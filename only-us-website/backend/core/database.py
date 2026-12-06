"""SQLite connection and timestamp helpers shared by all feature routes."""

import sqlite3
from datetime import datetime as dt, timedelta, timezone
from typing import Any

from app_config import CHINA_TZ
from init_db import DB_PATH


def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 60000")
    return con


def configure_database() -> None:
    con = sqlite3.connect(DB_PATH, timeout=60)
    try:
        con.execute("PRAGMA journal_mode = WAL")
        con.execute("PRAGMA synchronous = NORMAL")
        con.execute("PRAGMA busy_timeout = 60000")
    finally:
        con.close()


def row_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def now_iso() -> str:
    return dt.now(timezone.utc).isoformat(timespec="seconds")


def today_bounds() -> tuple[str, str]:
    start = dt.now(CHINA_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    return (
        start.astimezone(timezone.utc).isoformat(timespec="seconds"),
        end.astimezone(timezone.utc).isoformat(timespec="seconds"),
    )
