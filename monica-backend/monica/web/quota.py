"""Daily message quota management."""
from __future__ import annotations

from monica.db.master import MasterRepository


class QuotaManager:
    def __init__(self, master: MasterRepository, daily_limit: int = 20):
        self._master = master
        self._daily_limit = daily_limit

    async def check_and_increment(self, user_id: str) -> tuple[bool, int, int]:
        """Check quota and increment if allowed.
        Returns (allowed, current_used, limit).
        If user has own API key, always allowed.
        """
        cfg = await self._master.get_llm_config(user_id)
        if cfg.get("llm_api_key"):
            return True, 0, -1
        used, limit = await self._master.get_daily_usage(user_id, self._daily_limit)
        if used >= limit:
            return False, used, limit
        await self._master.increment_usage(user_id)
        return True, used, limit

    async def get_usage(self, user_id: str) -> tuple[int, int]:
        """Get current usage without incrementing."""
        cfg = await self._master.get_llm_config(user_id)
        if cfg.get("llm_api_key"):
            return 0, -1
        used, limit = await self._master.get_daily_usage(user_id, self._daily_limit)
        return used, limit
