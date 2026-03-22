"""aiosqlite connection management with WAL mode and performance PRAGMAs."""

from __future__ import annotations

from pathlib import Path

import aiosqlite

from .schema import SCHEMA_SQL

_db_path: Path | None = None


async def _apply_pragmas(db: aiosqlite.Connection) -> None:
    """Apply performance PRAGMAs for high-concurrency SQLite."""
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    await db.execute("PRAGMA busy_timeout=5000")
    await db.execute("PRAGMA cache_size=-8000")      # 8 MB page cache
    await db.execute("PRAGMA synchronous=NORMAL")     # safe with WAL


def set_db_path(path: str | Path) -> None:
    global _db_path
    _db_path = Path(path)
    _db_path.parent.mkdir(parents=True, exist_ok=True)


async def get_connection() -> aiosqlite.Connection:
    if _db_path is None:
        raise RuntimeError("DB path not set. Call set_db_path() first.")
    db = await aiosqlite.connect(str(_db_path))
    db.row_factory = aiosqlite.Row
    await _apply_pragmas(db)
    return db


async def open_persistent(path: str | Path) -> aiosqlite.Connection:
    """Open a persistent connection with all performance PRAGMAs applied."""
    db = await aiosqlite.connect(str(path))
    db.row_factory = aiosqlite.Row
    await _apply_pragmas(db)
    return db


async def init_db() -> None:
    """Create tables if they don't exist."""
    db = await get_connection()
    try:
        await db.executescript(SCHEMA_SQL)
        await db.commit()
    finally:
        await db.close()


async def init_db_at(path: str | Path) -> None:
    """Initialize a specific database file with user tables."""
    path = str(path)
    db = await aiosqlite.connect(path)
    try:
        await _apply_pragmas(db)
        await db.executescript(SCHEMA_SQL)
        await db.commit()
    finally:
        await db.close()
