"""Master database: users, invite codes, daily usage."""
from __future__ import annotations

import base64
import hashlib
import secrets
import string
from datetime import datetime, date, timezone

import aiosqlite
from cryptography.fernet import Fernet

_fernet: Fernet | None = None


def init_encryption(jwt_secret: str) -> None:
    """Initialize Fernet encryption using jwt_secret as key derivation base."""
    global _fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(jwt_secret.encode()).digest())
    _fernet = Fernet(key)


def _encrypt(value: str) -> str:
    if not _fernet or not value:
        return value
    return _fernet.encrypt(value.encode()).decode()


def _decrypt(value: str) -> str:
    if not _fernet or not value:
        return value
    try:
        return _fernet.decrypt(value.encode()).decode()
    except Exception:
        return value  # fallback for unencrypted legacy data


MASTER_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    invite_code TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    last_active_at TEXT,
    is_banned INTEGER DEFAULT 0,
    llm_model TEXT,
    llm_api_key TEXT,
    llm_api_base TEXT,
    invites_remaining INTEGER DEFAULT 3,
    invited_by TEXT,
    daily_limit INTEGER
);

CREATE TABLE IF NOT EXISTS invite_codes (
    code TEXT PRIMARY KEY,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    used_by TEXT,
    used_at TEXT
);

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id TEXT NOT NULL,
    date TEXT NOT NULL,
    message_count INTEGER DEFAULT 0,
    PRIMARY KEY (user_id, date)
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

_ALPHABET = string.ascii_letters + string.digits


def _gen_code(length: int = 16) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


def _gen_id(length: int = 8) -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(length))


async def init_master_db(path: str) -> None:
    async with aiosqlite.connect(path) as db:
        await db.executescript(MASTER_SCHEMA)
        # Migrate: add daily_limit column if missing
        cols = await db.execute_fetchall("PRAGMA table_info(users)")
        col_names = {c[1] for c in cols}
        if "daily_limit" not in col_names:
            await db.execute("ALTER TABLE users ADD COLUMN daily_limit INTEGER")
        await db.commit()


class MasterRepository:
    def __init__(self, db_path: str):
        self._db_path = db_path
        self._conn_instance: aiosqlite.Connection | None = None

    async def _conn(self) -> aiosqlite.Connection:
        if self._conn_instance is not None:
            return self._conn_instance
        from .connection import open_persistent
        self._conn_instance = await open_persistent(self._db_path)
        return self._conn_instance

    async def close(self) -> None:
        """Close persistent connection (called on shutdown)."""
        if self._conn_instance is not None:
            try:
                await self._conn_instance.close()
            except Exception:
                pass
            self._conn_instance = None

    # ── Invite Codes ──

    async def generate_invite_codes(self, count: int, created_by: str) -> list[str]:
        codes = [_gen_code() for _ in range(count)]
        now = datetime.now(timezone.utc).isoformat()
        db = await self._conn()
        await db.executemany(
            "INSERT INTO invite_codes (code, created_by, created_at) VALUES (?, ?, ?)",
            [(c, created_by, now) for c in codes],
        )
        await db.commit()
        return codes

    async def activate_code(self, code: str) -> dict | str | None:
        """
        Returns:
          - dict with user info on success (new or existing)
          - "banned" if user is banned
          - None if code is invalid
        """
        db = await self._conn()
        row = await db.execute_fetchall(
            "SELECT * FROM invite_codes WHERE code = ?", (code,)
        )
        if not row:
            return None
        invite = dict(row[0])

        if invite["used_by"]:
            # Code already activated — re-login
            user_rows = await db.execute_fetchall(
                "SELECT * FROM users WHERE id = ?", (invite["used_by"],)
            )
            if not user_rows:
                return None
            user = dict(user_rows[0])
            if user["is_banned"]:
                return "banned"
            await db.execute(
                "UPDATE users SET last_active_at = ? WHERE id = ?",
                (datetime.now(timezone.utc).isoformat(), user["id"]),
            )
            await db.commit()
            return user

        # New activation
        user_id = _gen_id()
        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            """INSERT INTO users (id, invite_code, created_at, last_active_at, invited_by)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, code, now, now, invite["created_by"]),
        )
        await db.execute(
            "UPDATE invite_codes SET used_by = ?, used_at = ? WHERE code = ?",
            (user_id, now, code),
        )
        await db.commit()
        user_rows = await db.execute_fetchall(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        )
        return dict(user_rows[0])

    # ── Users ──

    async def get_user(self, user_id: str) -> dict | None:
        db = await self._conn()
        rows = await db.execute_fetchall(
            "SELECT * FROM users WHERE id = ?", (user_id,)
        )
        return dict(rows[0]) if rows else None

    async def list_users(self) -> list[dict]:
        db = await self._conn()
        rows = await db.execute_fetchall(
            "SELECT * FROM users ORDER BY created_at DESC"
        )
        return [dict(r) for r in rows]

    async def ban_user(self, user_id: str) -> None:
        db = await self._conn()
        await db.execute("UPDATE users SET is_banned = 1 WHERE id = ?", (user_id,))
        await db.commit()

    async def unban_user(self, user_id: str) -> None:
        db = await self._conn()
        await db.execute("UPDATE users SET is_banned = 0 WHERE id = ?", (user_id,))
        await db.commit()

    async def delete_user(self, user_id: str) -> None:
        db = await self._conn()
        await db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await db.execute(
            "DELETE FROM invite_codes WHERE used_by = ?", (user_id,)
        )
        await db.execute("DELETE FROM daily_usage WHERE user_id = ?", (user_id,))
        await db.commit()

    async def update_last_active(self, user_id: str) -> None:
        db = await self._conn()
        await db.execute(
            "UPDATE users SET last_active_at = ? WHERE id = ?",
            (datetime.now(timezone.utc).isoformat(), user_id),
        )
        await db.commit()

    # ── LLM Config ──

    async def update_llm_config(
        self, user_id: str, model: str, api_key: str, api_base: str
    ) -> None:
        db = await self._conn()
        await db.execute(
            """UPDATE users SET llm_model = ?, llm_api_key = ?, llm_api_base = ?
               WHERE id = ?""",
            (model, _encrypt(api_key), api_base, user_id),
        )
        await db.commit()

    async def get_llm_config(self, user_id: str) -> dict:
        user = await self.get_user(user_id)
        if not user:
            return {}
        return {
            "llm_model": user["llm_model"],
            "llm_api_key": _decrypt(user["llm_api_key"]) if user["llm_api_key"] else None,
            "llm_api_base": user["llm_api_base"],
        }

    # ── Daily Usage ──

    async def get_daily_usage(self, user_id: str, daily_limit: int = 20) -> tuple[int, int]:
        today = date.today().isoformat()
        db = await self._conn()
        # Check per-user daily_limit first
        user_rows = await db.execute_fetchall(
            "SELECT daily_limit FROM users WHERE id = ?", (user_id,)
        )
        if user_rows and user_rows[0]["daily_limit"] is not None:
            daily_limit = user_rows[0]["daily_limit"]
        rows = await db.execute_fetchall(
            "SELECT message_count FROM daily_usage WHERE user_id = ? AND date = ?",
            (user_id, today),
        )
        used = rows[0]["message_count"] if rows else 0
        return used, daily_limit

    async def increment_usage(self, user_id: str) -> None:
        today = date.today().isoformat()
        db = await self._conn()
        await db.execute(
            """INSERT INTO daily_usage (user_id, date, message_count) VALUES (?, ?, 1)
               ON CONFLICT(user_id, date) DO UPDATE SET message_count = message_count + 1""",
            (user_id, today),
        )
        await db.commit()

    # ── User Invites ──

    async def user_generate_invite(self, user_id: str) -> str | None:
        user = await self.get_user(user_id)
        if not user or user["invites_remaining"] <= 0:
            return None
        code = _gen_code()
        now = datetime.now(timezone.utc).isoformat()
        db = await self._conn()
        await db.execute(
            "INSERT INTO invite_codes (code, created_by, created_at) VALUES (?, ?, ?)",
            (code, user_id, now),
        )
        await db.execute(
            "UPDATE users SET invites_remaining = invites_remaining - 1 WHERE id = ?",
            (user_id,),
        )
        await db.commit()
        return code

    # ── Per-user Quota ──

    async def set_daily_limit_by_code(self, invite_code: str, daily_limit: int | None) -> bool:
        """Set per-user daily limit by invite code. None = use global default."""
        db = await self._conn()
        rows = await db.execute_fetchall(
            "SELECT used_by FROM invite_codes WHERE code = ?", (invite_code,)
        )
        if not rows or not rows[0]["used_by"]:
            return False
        user_id = rows[0]["used_by"]
        await db.execute(
            "UPDATE users SET daily_limit = ? WHERE id = ?",
            (daily_limit, user_id),
        )
        await db.commit()
        return True

    async def set_daily_limit_by_user(self, user_id: str, daily_limit: int | None) -> bool:
        """Set per-user daily limit by user ID. None = use global default."""
        db = await self._conn()
        rows = await db.execute_fetchall("SELECT id FROM users WHERE id = ?", (user_id,))
        if not rows:
            return False
        await db.execute(
            "UPDATE users SET daily_limit = ? WHERE id = ?",
            (daily_limit, user_id),
        )
        await db.commit()
        return True

    # ── Admin Stats ──

    async def get_stats(self) -> dict:
        today = date.today().isoformat()
        db = await self._conn()
        total = (await db.execute_fetchall("SELECT COUNT(*) as c FROM users"))[0]["c"]
        active = (await db.execute_fetchall(
            "SELECT COUNT(*) as c FROM users WHERE last_active_at >= ?",
            (today,),
        ))[0]["c"]
        usage = (await db.execute_fetchall(
            "SELECT COALESCE(SUM(message_count), 0) as c FROM daily_usage WHERE date = ?",
            (today,),
        ))[0]["c"]
        return {"total_users": total, "active_today": active, "messages_today": usage}

    async def list_invite_codes(self) -> list[dict]:
        db = await self._conn()
        rows = await db.execute_fetchall(
            "SELECT * FROM invite_codes ORDER BY created_at DESC"
        )
        return [dict(r) for r in rows]

    # ── Notifications ──

    async def create_notification(self, title: str, content: str) -> dict:
        now = datetime.now(timezone.utc).isoformat()
        db = await self._conn()
        cursor = await db.execute(
            "INSERT INTO notifications (title, content, created_at) VALUES (?, ?, ?)",
            (title, content, now),
        )
        await db.commit()
        return {"id": cursor.lastrowid, "title": title, "content": content, "created_at": now}

    async def list_notifications(self, limit: int = 50) -> list[dict]:
        db = await self._conn()
        rows = await db.execute_fetchall(
            "SELECT * FROM notifications ORDER BY id DESC LIMIT ?", (limit,)
        )
        return [dict(r) for r in rows]

    async def delete_notification(self, notif_id: int) -> bool:
        db = await self._conn()
        cursor = await db.execute(
            "DELETE FROM notifications WHERE id = ?", (notif_id,)
        )
        await db.commit()
        return cursor.rowcount > 0
