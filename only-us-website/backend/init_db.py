import hashlib
import os
import sqlite3
from pathlib import Path

from dotenv import load_dotenv


load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_PATH = Path(os.getenv("LOVE_DB_PATH", Path(__file__).with_name("love_public.db")))

DEFAULT_CATEGORY = "一起做过的事情"
DEFAULT_STATUS = "已完成"


def hash_password(password: str, salt: str | None = None) -> str:
    if salt and salt.startswith("scrypt$"):
        _, salt_value, _ = salt.split("$", 2)
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_value), n=2**14, r=8, p=1, dklen=32).hex()
        return f"scrypt${salt_value}${digest}"
    salt_value = os.urandom(16).hex()
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_value), n=2**14, r=8, p=1, dklen=32).hex()
    return f"scrypt${salt_value}${digest}"


def hash_password_legacy(password: str, salt: str | None = None) -> str:
    salt = salt or os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 120_000).hex()
    return f"{salt}${digest}"


def ensure_column(cur: sqlite3.Cursor, table: str, column: str, definition: str) -> None:
    columns = {row[1] for row in cur.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def migrate_checkins_identity_unique(cur: sqlite3.Cursor) -> None:
    indexes = cur.execute("PRAGMA index_list(checkins)").fetchall()
    has_old_unique = False
    for index in indexes:
      if not index[2]:
          continue
      columns = [row[2] for row in cur.execute(f"PRAGMA index_info({index[1]})")]
      if columns == ["space_id", "user_id", "date"]:
          has_old_unique = True
          break
    if not has_old_unique:
        return
    cur.executescript(
        """
        ALTER TABLE checkins RENAME TO checkins_old;
        CREATE TABLE checkins(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            date TEXT NOT NULL,
            timestamp TEXT,
            UNIQUE(space_id, user_id, identity, date),
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        INSERT INTO checkins(id, space_id, user_id, identity, date, timestamp)
        SELECT id, space_id, user_id, COALESCE(identity, 'male'), date, timestamp FROM checkins_old;
        DROP TABLE checkins_old;
        """
    )


def init_db() -> None:
    con = sqlite3.connect(DB_PATH)
    con.execute("PRAGMA foreign_keys = ON")
    cur = con.cursor()
    cur.executescript(
        f"""
        CREATE TABLE IF NOT EXISTS users(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            avatar TEXT NOT NULL DEFAULT '',
            session_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS phone_verification_codes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT NOT NULL,
            purpose TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            consumed_at TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS user_sessions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            session_id TEXT UNIQUE NOT NULL,
            identity TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            revoked_at TEXT,
            last_seen_at TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS push_subscriptions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            space_id INTEGER NOT NULL,
            identity TEXT NOT NULL,
            endpoint TEXT UNIQUE NOT NULL,
            subscription_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS couple_spaces(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            theme TEXT NOT NULL DEFAULT 'journal',
            met_date TEXT,
            anniversary_day INTEGER NOT NULL DEFAULT 0,
            male_name TEXT NOT NULL DEFAULT '',
            female_name TEXT NOT NULL DEFAULT '',
            male_avatar TEXT NOT NULL DEFAULT '',
            female_avatar TEXT NOT NULL DEFAULT '',
            male_location TEXT NOT NULL DEFAULT '',
            female_location TEXT NOT NULL DEFAULT '',
            male_birthday TEXT NOT NULL DEFAULT '',
            female_birthday TEXT NOT NULL DEFAULT '',
            owner_id INTEGER NOT NULL,
            is_public INTEGER NOT NULL DEFAULT 0,
            public_slug TEXT UNIQUE,
            created_at TEXT NOT NULL,
            FOREIGN KEY(owner_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS couple_members(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT '',
            role TEXT NOT NULL DEFAULT 'partner',
            display_name TEXT NOT NULL DEFAULT '',
            joined_at TEXT NOT NULL,
            UNIQUE(space_id, user_id),
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS weather_locations(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            accuracy_m REAL NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT 'browser',
            updated_at TEXT NOT NULL,
            UNIQUE(space_id, user_id),
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS invitations(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            code TEXT UNIQUE NOT NULL,
            created_by INTEGER NOT NULL,
            expires_at TEXT,
            used_by INTEGER,
            used_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(created_by) REFERENCES users(id),
            FOREIGN KEY(used_by) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS notes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS checkins(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            date TEXT NOT NULL,
            timestamp TEXT,
            UNIQUE(space_id, user_id, identity, date),
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS miss_you(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            from_user INTEGER NOT NULL,
            from_identity TEXT NOT NULL DEFAULT 'male',
            to_user INTEGER,
            to_identity TEXT,
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(from_user) REFERENCES users(id),
            FOREIGN KEY(to_user) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS quick_interactions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            from_user INTEGER NOT NULL,
            from_identity TEXT NOT NULL,
            to_user INTEGER NOT NULL,
            to_identity TEXT NOT NULL,
            kind TEXT NOT NULL,
            ai_text TEXT NOT NULL DEFAULT '',
            context_json TEXT NOT NULL DEFAULT '{{}}',
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(from_user) REFERENCES users(id),
            FOREIGN KEY(to_user) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS shared_activities(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            category TEXT NOT NULL DEFAULT '{DEFAULT_CATEGORY}',
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT '{DEFAULT_STATUS}',
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            date TEXT NOT NULL,
            type TEXT NOT NULL DEFAULT 'anniversary',
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS photos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            filename TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size INTEGER NOT NULL,
            location TEXT NOT NULL DEFAULT '',
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS background_references(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            filename TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS space_backgrounds(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            filename TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size INTEGER NOT NULL,
            source_type TEXT NOT NULL DEFAULT 'ai',
            style_key TEXT NOT NULL DEFAULT '',
            style_label TEXT NOT NULL DEFAULT '',
            prompt_text TEXT NOT NULL DEFAULT '',
            reference_ids TEXT NOT NULL DEFAULT '[]',
            is_current INTEGER NOT NULL DEFAULT 0,
            motion_enabled INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS background_generation_jobs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            status TEXT NOT NULL DEFAULT 'pending',
            style_key TEXT NOT NULL DEFAULT '',
            style_label TEXT NOT NULL DEFAULT '',
            reference_ids TEXT NOT NULL DEFAULT '[]',
            background_id INTEGER,
            error_message TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(background_id) REFERENCES space_backgrounds(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS music_tracks(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            filename TEXT NOT NULL UNIQUE,
            original_name TEXT NOT NULL,
            content_type TEXT NOT NULL,
            size INTEGER NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS time_bottles(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            author_user_id INTEGER NOT NULL,
            author_identity TEXT NOT NULL DEFAULT 'male',
            target_identity TEXT NOT NULL DEFAULT 'female',
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            unlock_at TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(author_user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS home_boards(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            space_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            identity TEXT NOT NULL DEFAULT 'male',
            board_type TEXT NOT NULL,
            content TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS reminders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            couple_id INTEGER NOT NULL,
            creator_user_id INTEGER NOT NULL,
            receiver_user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            remind_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL,
            sent_at TEXT,
            failure_reason TEXT NOT NULL DEFAULT '',
            retry_count INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(couple_id) REFERENCES couple_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(creator_user_id) REFERENCES users(id) ON DELETE CASCADE,
            FOREIGN KEY(receiver_user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS site_visits(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            space_id INTEGER,
            path TEXT NOT NULL DEFAULT '/',
            ip TEXT NOT NULL DEFAULT '',
            user_agent TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE SET NULL,
            FOREIGN KEY(space_id) REFERENCES couple_spaces(id) ON DELETE SET NULL
        );

        CREATE INDEX IF NOT EXISTS idx_members_user ON couple_members(user_id);
        CREATE INDEX IF NOT EXISTS idx_user_sessions_lookup ON user_sessions(user_id, session_id);
        CREATE INDEX IF NOT EXISTS idx_user_sessions_expiry ON user_sessions(expires_at, revoked_at);
        CREATE INDEX IF NOT EXISTS idx_phone_codes_lookup ON phone_verification_codes(phone, purpose, created_at);
        CREATE INDEX IF NOT EXISTS idx_push_subscriptions_target ON push_subscriptions(space_id, identity);
        CREATE INDEX IF NOT EXISTS idx_members_space ON couple_members(space_id);
        CREATE INDEX IF NOT EXISTS idx_weather_locations_space ON weather_locations(space_id, identity);
        CREATE INDEX IF NOT EXISTS idx_messages_space ON messages(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_notes_space_user ON notes(space_id, user_id, id);
        CREATE INDEX IF NOT EXISTS idx_checkins_space_user ON checkins(space_id, user_id, date);
        CREATE INDEX IF NOT EXISTS idx_miss_space ON miss_you(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_quick_interactions_space ON quick_interactions(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_quick_interactions_daily ON quick_interactions(space_id, timestamp);
        CREATE INDEX IF NOT EXISTS idx_photos_space ON photos(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_background_references_space ON background_references(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_space_backgrounds_space ON space_backgrounds(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_space_backgrounds_current ON space_backgrounds(space_id, is_current);
        CREATE INDEX IF NOT EXISTS idx_background_generation_jobs_space ON background_generation_jobs(space_id, status, id);
        CREATE INDEX IF NOT EXISTS idx_music_space ON music_tracks(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_time_bottles_space ON time_bottles(space_id, id);
        CREATE INDEX IF NOT EXISTS idx_time_bottles_target ON time_bottles(space_id, target_identity, unlock_at);
        CREATE INDEX IF NOT EXISTS idx_boards_space_type ON home_boards(space_id, board_type, id);
        CREATE INDEX IF NOT EXISTS idx_reminders_couple_status ON reminders(couple_id, status, remind_at);
        CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(status, remind_at);
        CREATE INDEX IF NOT EXISTS idx_reminders_receiver ON reminders(receiver_user_id, remind_at);
        CREATE INDEX IF NOT EXISTS idx_site_visits_created ON site_visits(created_at);
        CREATE INDEX IF NOT EXISTS idx_site_visits_user ON site_visits(user_id, created_at);
        """
    )
    ensure_column(cur, "couple_spaces", "male_name", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "female_name", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "male_avatar", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "female_avatar", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "male_location", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "female_location", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "male_birthday", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_spaces", "female_birthday", "TEXT NOT NULL DEFAULT ''")
    ensure_column(cur, "couple_members", "identity", "TEXT NOT NULL DEFAULT ''")
    cur.execute(
        """
        UPDATE couple_members
        SET identity = CASE
            WHEN role = 'owner' THEN 'male'
            ELSE 'female'
        END
        WHERE identity = ''
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_members_identity ON couple_members(space_id, identity)")
    ensure_column(cur, "messages", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "user_sessions", "identity", "TEXT NOT NULL DEFAULT ''")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_identity ON user_sessions(user_id, identity, revoked_at)")
    ensure_column(cur, "notes", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "checkins", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "miss_you", "from_identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "miss_you", "to_identity", "TEXT")
    ensure_column(cur, "photos", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "music_tracks", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "home_boards", "identity", "TEXT NOT NULL DEFAULT 'male'")
    ensure_column(cur, "push_subscriptions", "device_type", "TEXT NOT NULL DEFAULT 'desktop'")
    ensure_column(cur, "reminders", "retry_count", "INTEGER NOT NULL DEFAULT 0")
    ensure_column(cur, "reminders", "updated_at", "TEXT NOT NULL DEFAULT ''")
    cur.execute("UPDATE reminders SET updated_at = COALESCE(NULLIF(updated_at, ''), created_at) WHERE updated_at = ''")
    migrate_checkins_identity_unique(cur)
    con.commit()
    con.close()
    print(f"Database initialized: {DB_PATH}")


if __name__ == "__main__":
    init_db()
