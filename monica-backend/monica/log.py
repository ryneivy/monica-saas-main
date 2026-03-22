"""Per-user logging — each user gets their own log file."""

from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

# Keep the main system logger as-is
_user_loggers: dict[str, logger.__class__] = {}
_log_dir: Path | None = None


def setup_logging(data_dir: Path, verbose: bool = False) -> None:
    """Configure the main system logger and set log directory for user logs."""
    global _log_dir
    _log_dir = data_dir / "logs"
    _log_dir.mkdir(parents=True, exist_ok=True)

    log_file = _log_dir / "monica.log"

    logger.remove()
    logger.add(
        str(log_file),
        level="DEBUG",
        rotation="5 MB",
        retention="3 days",
        encoding="utf-8",
        format="{time:HH:mm:ss.SSS} | {level:<7} | {message}",
    )

    if verbose:
        logger.add(
            sys.stderr,
            level="INFO",
            format="<dim>{time:HH:mm:ss}</dim> | <level>{level:<7}</level> | {message}",
            colorize=True,
        )
    else:
        logger.add(
            sys.stderr,
            level="WARNING",
            format="<level>{level:<7}</level> | {message}",
            colorize=True,
        )


def get_user_logger(user_id: str) -> logger.__class__:
    """Get or create a per-user logger that writes to ~/.monica/logs/users/{user_id}.log."""
    if user_id in _user_loggers:
        return _user_loggers[user_id]

    if _log_dir is None:
        # Fallback: not yet initialized, return main logger
        return logger

    user_log_dir = _log_dir / "users"
    user_log_dir.mkdir(parents=True, exist_ok=True)
    user_log_file = user_log_dir / f"{user_id}.log"

    user_logger = logger.bind(user_id=user_id)
    logger.add(
        str(user_log_file),
        level="INFO",
        rotation="2 MB",
        retention="7 days",
        encoding="utf-8",
        format="{time:HH:mm:ss.SSS} | {level:<7} | {message}",
        filter=lambda record, uid=user_id: record["extra"].get("user_id") == uid,
    )

    _user_loggers[user_id] = user_logger
    return user_logger
