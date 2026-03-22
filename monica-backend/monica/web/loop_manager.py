"""Manages per-user MonicaLoop instances with TTL-based cleanup."""
from __future__ import annotations

import asyncio
import time
from pathlib import Path

from loguru import logger

from ..bus.queue import MessageBus
from ..config import MonicaConfig
from ..db.connection import init_db_at
from ..db.repository import Repository
from ..engine.loop import MonicaLoop
from ..llm.provider import LiteLLMProvider
from ..db.master import MasterRepository

TTL = 1800  # 30 minutes


class LoopManager:
    def __init__(self, config: MonicaConfig, master: MasterRepository):
        self._config = config
        self._master = master
        self._loops: dict[str, MonicaLoop] = {}
        self._last_active: dict[str, float] = {}
        self._ws_registry: dict[str, list] = {}  # user_id → [WebSocket, ...]
        self._locks: dict[str, asyncio.Lock] = {}
        self._cleanup_task: asyncio.Task | None = None
        # Shared persona data (loaded once)
        self._persona_data = None

    async def start(self):
        """Start the cleanup background task."""
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())

    async def stop(self):
        if self._cleanup_task:
            self._cleanup_task.cancel()

    async def get_loop(self, user_id: str) -> MonicaLoop:
        """Get or create a MonicaLoop for the given user."""
        if user_id in self._loops:
            self._last_active[user_id] = time.time()
            return self._loops[user_id]

        # Build per-user dependencies
        db_path = self._config.resolve_user_db_path(user_id)

        # Ensure user DB exists and is initialized
        if not db_path.exists():
            await init_db_at(db_path)

        repo = Repository(db_path=db_path)

        # Get user's LLM config or use system default
        llm_cfg = await self._master.get_llm_config(user_id)
        if llm_cfg.get("llm_api_key"):
            provider = LiteLLMProvider(
                api_key=llm_cfg["llm_api_key"],
                api_base=llm_cfg.get("llm_api_base") or "",
                default_model=llm_cfg.get("llm_model") or self._config.model,
            )
            settlement_model = llm_cfg.get("llm_model") or self._config.model
        else:
            provider = LiteLLMProvider(
                api_key=self._config.api_key,
                api_base=self._config.api_base,
                default_model=self._config.model,
            )
            settlement_model = self._config.resolve_settlement_model()

        bus = MessageBus()
        loop = MonicaLoop(
            bus=bus,
            provider=provider,
            config=self._config,
            repo=repo,
            settlement_model=settlement_model,
            user_id=user_id,
        )
        await loop.start()

        self._loops[user_id] = loop
        self._last_active[user_id] = time.time()
        self._locks[user_id] = asyncio.Lock()
        logger.info(f"Created MonicaLoop for user {user_id}")
        return loop

    def get_lock(self, user_id: str) -> asyncio.Lock:
        """Get processing lock for a user (prevents multi-tab duplicate processing)."""
        if user_id not in self._locks:
            self._locks[user_id] = asyncio.Lock()
        return self._locks[user_id]

    def touch(self, user_id: str):
        self._last_active[user_id] = time.time()

    # ── WebSocket Registry ──

    def register_ws(self, user_id: str, ws):
        self._ws_registry.setdefault(user_id, []).append(ws)

    def unregister_ws(self, user_id: str, ws):
        if user_id in self._ws_registry:
            self._ws_registry[user_id] = [
                w for w in self._ws_registry[user_id] if w is not ws
            ]

    def get_ws_list(self, user_id: str) -> list:
        return self._ws_registry.get(user_id, [])

    async def broadcast(self, user_id: str, data: dict):
        """Send JSON to all WebSocket connections for a user."""
        for ws in self.get_ws_list(user_id):
            try:
                await ws.send_json(data)
            except Exception:
                pass

    async def broadcast_all(self, data: dict):
        """Send JSON to ALL connected WebSocket users."""
        for user_id in list(self._ws_registry.keys()):
            await self.broadcast(user_id, data)

    # ── Force Remove (for ban/delete) ──

    async def remove_loop(self, user_id: str):
        """Force-remove a loop, triggering heavy_settle first if applicable."""
        if user_id in self._loops:
            loop = self._loops[user_id]
            try:
                session_id = f"web:{user_id}"
                await loop._end_session(session_id)
            except Exception as e:
                logger.warning(f"Error during cleanup settle for {user_id}: {e}")
            await loop.stop()
            # Close persistent DB connection
            await loop.repo.close()
            del self._loops[user_id]
            self._last_active.pop(user_id, None)
            self._locks.pop(user_id, None)

        # Close all WebSocket connections
        for ws in self.get_ws_list(user_id):
            try:
                await ws.close(code=4003, reason="账号已被封禁")
            except Exception:
                pass
        self._ws_registry.pop(user_id, None)
        logger.info(f"Removed MonicaLoop for user {user_id}")

    async def recreate_loop(self, user_id: str):
        """Remove and recreate a loop (for LLM config changes)."""
        if user_id in self._loops:
            old = self._loops.pop(user_id)
            await old.stop()
            await old.repo.close()
            self._last_active.pop(user_id, None)
        # Next get_loop() call will create a fresh one

    # ── Cleanup ──

    async def _cleanup_loop(self):
        while True:
            await asyncio.sleep(300)  # Every 5 minutes
            now = time.time()
            expired = [
                uid for uid, t in self._last_active.items()
                if now - t > TTL and uid in self._loops
            ]
            for uid in expired:
                logger.info(f"TTL cleanup for user {uid}")
                loop = self._loops[uid]
                try:
                    session_id = f"web:{uid}"
                    if loop._turn_counter.get(session_id, 0) > 0:
                        await loop._end_session(session_id)
                except Exception as e:
                    logger.warning(f"Cleanup settle error for {uid}: {e}")
                await loop.stop()
                await loop.repo.close()
                del self._loops[uid]
                del self._last_active[uid]
                self._locks.pop(uid, None)
