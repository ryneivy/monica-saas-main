"""MonicaLoop — main conversation loop, replaces AgentLoop for character chat."""

from __future__ import annotations

import asyncio
import random
import time
from datetime import datetime as dt
from typing import Callable

from loguru import logger

from monica.bus.events import InboundMessage, OutboundMessage
from monica.bus.queue import MessageBus

from ..config import MonicaConfig
from ..db.connection import init_db, set_db_path
from ..db.repository import Repository
from ..models import Persona
from ..narrative.engine import NarrativeEngine
from .orchestrator import Orchestrator
from .schedule import ScheduleEngine
from .settlement import SettlementEngine

# Proactive message prompts — Monica initiates conversation
PROACTIVE_PROMPT = """你是{name} 现在大概是{weekday}{time_period}

你有一段时间没和对方说话了 你想主动发一条消息

当前心情：{mood_description}
关系阶段：{stage}

你自己决定你现在在做什么 然后自然地发一条消息 可以是：
- 你正在做的事
- 突然想到的东西
- 看到了什么想分享
- 就是想到对方了
- 一个问题 一个抱怨 一个感慨 什么都行
- 也可能只是一个语气词或者表情

像真人发微信一样 不要用书面标点 不要太刻意 不要像在表演
你不是只会画画的 你有正常的日常生活

直接输出消息内容 不要任何解释"""


class MonicaLoop:
    def __init__(
        self,
        bus: MessageBus,
        provider,
        config: MonicaConfig,
        *,
        repo: Repository | None = None,
        settlement_model: str | None = None,
        user_id: str = "",
    ):
        self.bus = bus
        self.provider = provider
        self.config = config
        self.user_id = user_id
        # Per-user logger
        if user_id:
            from ..log import get_user_logger
            self.log = get_user_logger(user_id)
        else:
            self.log = logger
        # Use provided repo or create one (backward compat)
        self.repo = repo or Repository()
        self._settlement_model = settlement_model or config.resolve_settlement_model()
        self.persona = Persona.from_yaml(config.resolve_persona_path())
        self.schedule_engine = ScheduleEngine(
            self.repo, provider, self._settlement_model
        )
        self.narrative = NarrativeEngine(
            self.repo,
            provider,
            fragments_path=config.narrative.fragments_path,
            image_model=config.narrative.image_model,
        )
        self.orchestrator = Orchestrator(
            self.persona, self.repo, self.schedule_engine, self.narrative
        )
        self.settlement = SettlementEngine(
            self.repo, provider, self._settlement_model
        )
        # Propagate per-user logger to sub-engines
        if user_id:
            self.orchestrator.log = self.log
            self.settlement.log = self.log
            self.schedule_engine.log = self.log
            self.narrative.log = self.log
        self._running = False
        self._active_tasks: dict[str, asyncio.Task] = {}
        self._turn_counter: dict[str, int] = {}
        self._last_message_time: float = time.time()
        self._proactive_task: asyncio.Task | None = None
        self._proactive_callback: Callable[[str], None] | None = None

    async def start(self) -> None:
        """Initialize DB and start consuming messages."""
        if self.repo._db_path:
            # Per-user mode: DB already initialized by auth flow
            pass
        else:
            # Legacy single-user mode: init global DB
            set_db_path(self.config.resolve_db_path())
            await init_db()

        if self.config.narrative.enabled:
            self.narrative.load_script()
        self._running = True
        self.log.info(f"MonicaLoop started — persona: {self.persona.name}")

    async def run(self) -> None:
        """Main loop — consume inbound messages and dispatch."""
        await self.start()
        while self._running:
            try:
                msg = await self.bus.consume_inbound()
                task = asyncio.create_task(self._dispatch(msg))
                self._active_tasks[msg.session_key] = task
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.log.error(f"MonicaLoop error: {e}")

    async def stop(self) -> None:
        self._running = False
        for task in self._active_tasks.values():
            task.cancel()
        self._active_tasks.clear()

    async def _dispatch(self, msg: InboundMessage) -> None:
        try:
            await self._process_message(msg)
        except Exception as e:
            self.log.error(f"Error processing message: {e}")
            error_reply = await self._generate_error_reply()
            await self.bus.publish_outbound(
                OutboundMessage(
                    channel=msg.channel,
                    chat_id=msg.chat_id,
                    content=error_reply,
                    reply_to=msg.metadata.get("message_id"),
                )
            )

    async def _process_message(
        self,
        msg: InboundMessage,
        on_progress: Callable[[str], None] | None = None,
    ) -> str:
        session_id = msg.session_key
        content = msg.content.strip()

        # Handle slash commands
        if content == "/new":
            await self._end_session(session_id)
            reply = await self._generate_session_greeting()
            await self.bus.publish_outbound(
                OutboundMessage(
                    channel=msg.channel, chat_id=msg.chat_id, content=reply
                )
            )
            return reply

        if content == "/debug":
            debug_info = await self._get_debug_info(session_id)
            await self.bus.publish_outbound(
                OutboundMessage(
                    channel=msg.channel, chat_id=msg.chat_id, content=debug_info
                )
            )
            return debug_info

        # Track turns
        turn = self._turn_counter.get(session_id, 0) + 1
        self._turn_counter[session_id] = turn

        # Store user message
        await self.repo.store_message("user", content, session_id, turn)

        # Check for session-ending signals
        is_ending = self._is_session_ending(content)

        # Build context and call LLM
        messages = await self.orchestrator.build_messages(content, session_id)

        response = await self.provider.chat(
            messages=messages,
            tools=None,  # No tools — Monica is pure conversation
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
        )

        # If LLM call failed, send error to user but do NOT store in history
        if response.finish_reason == "error":
            error_reply = response.content or "服务暂时不可用"
            self.log.warning(f"[MonicaLoop] LLM error, not storing in history: {error_reply[:80]}")
            await self.bus.publish_outbound(
                OutboundMessage(
                    channel=msg.channel,
                    chat_id=msg.chat_id,
                    content=error_reply,
                    reply_to=msg.metadata.get("message_id"),
                    metadata={"error": True},
                )
            )
            # Also remove the user message we just stored, so the failed turn doesn't pollute history
            await self.repo.delete_last_message(session_id, turn)
            return error_reply

        reply = response.content or "……"

        # Don't store [已读] responses
        if reply.strip() not in ("[已读]", "已读"):
            await self.repo.store_message("assistant", reply, session_id, turn)

        # Send reply to user
        await self.bus.publish_outbound(
            OutboundMessage(
                channel=msg.channel,
                chat_id=msg.chat_id,
                content=reply,
                reply_to=msg.metadata.get("message_id"),
            )
        )

        # Async light settlement + activity tracking + narrative (non-blocking)
        asyncio.create_task(
            self.settlement.light_settle(content, reply, turn, session_id)
        )
        asyncio.create_task(
            self.schedule_engine.update_activity_from_conversation(content, reply)
        )
        if self.config.narrative.enabled:
            asyncio.create_task(self.narrative.check_triggers(content))

        # If session ending, trigger heavy settlement
        if is_ending:
            asyncio.create_task(self._end_session(session_id))

        return reply

    async def store_user_message(self, text: str, session_id: str) -> None:
        """Store a user message in DB without calling LLM."""
        turn = self._turn_counter.get(session_id, 0) + 1
        self._turn_counter[session_id] = turn
        await self.repo.store_message("user", text, session_id, turn)
        self.log.info(f"[MonicaLoop] 存储用户消息 turn={turn}: {text[:80]!r}")

    async def process_direct(
        self,
        user_message: str,
        session_id: str = "cli:direct",
        skip_store: bool = False,
    ) -> str:
        """Direct processing for CLI mode — no message bus.

        Args:
            skip_store: If True, skip storing the user message (already stored by caller).
        """
        content = user_message.strip()

        # Handle slash commands
        if content == "/new":
            self.log.info("[MonicaLoop] 收到 /new 命令，结束当前会话")
            await self._end_session(session_id)
            return await self._generate_session_greeting()

        if content == "/debug":
            self.log.info("[MonicaLoop] 收到 /debug 命令")
            return await self._get_debug_info(session_id)

        if not skip_store:
            turn = self._turn_counter.get(session_id, 0) + 1
            self._turn_counter[session_id] = turn
        else:
            turn = self._turn_counter.get(session_id, 1)

        self.log.info(f"[MonicaLoop] Turn {turn} 开始 — user={content[:80]!r}")

        if not skip_store:
            await self.repo.store_message("user", content, session_id, turn)

        messages = await self.orchestrator.build_messages(content, session_id)

        self.log.debug(f"[MonicaLoop] 调用LLM model={self.config.model}  temp={self.config.temperature}  max_tokens={self.config.max_tokens}")

        response = await self.provider.chat(
            messages=messages,
            tools=None,
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
        )

        # If LLM call failed, don't pollute history
        if response.finish_reason == "error":
            error_reply = response.content or "服务暂时不可用"
            self.log.warning(f"[MonicaLoop] LLM error, not storing in history: {error_reply[:80]}")
            await self.repo.delete_last_message(session_id, turn)
            return error_reply

        reply = response.content or "……"
        self.log.info(f"[MonicaLoop] LLM回复 ({len(reply)}字): {reply[:100]!r}")

        # Don't store [已读] responses — they mean Monica chose not to reply
        if reply.strip() not in ("[已读]", "已读"):
            await self.repo.store_message("assistant", reply, session_id, turn)
        self._last_message_time = time.time()

        # Async light settlement + activity tracking + narrative
        self.log.debug(f"[MonicaLoop] 触发异步轻结算 turn={turn}")
        asyncio.create_task(
            self.settlement.light_settle(content, reply, turn, session_id)
        )
        asyncio.create_task(
            self.schedule_engine.update_activity_from_conversation(content, reply)
        )
        if self.config.narrative.enabled:
            asyncio.create_task(self.narrative.check_triggers(content))

        is_ending = self._is_session_ending(content)
        if is_ending:
            self.log.info("[MonicaLoop] 检测到会话结束信号，触发重结算")
            asyncio.create_task(self._end_session(session_id))

        self.log.info(f"[MonicaLoop] Turn {turn} 结束")
        return reply

    async def _end_session(self, session_id: str) -> None:
        """Trigger heavy settlement and reset short-term context."""
        self.log.info(f"Ending session {session_id}")
        await self.settlement.heavy_settle(session_id)
        self._turn_counter[session_id] = 0

    def _is_session_ending(self, text: str) -> bool:
        endings = ["晚安", "拜拜", "再见", "下次聊", "我先走了", "去睡了", "bye", "goodnight"]
        text_lower = text.lower().strip()
        return any(e in text_lower for e in endings)

    async def start_proactive_timer(
        self, callback: Callable[[str], None] | None = None
    ) -> None:
        """Start background timer for proactive messages."""
        self._proactive_callback = callback
        self._proactive_task = asyncio.create_task(self._proactive_loop())

    async def _proactive_loop(self) -> None:
        """Check periodically if Monica should send a proactive message."""
        while self._running:
            # Wait 3-8 minutes between checks
            await asyncio.sleep(random.randint(180, 480))

            elapsed = time.time() - self._last_message_time
            # Only send if user has been idle for 5+ minutes
            if elapsed < 300:
                continue

            # 30% chance per check to send a proactive message
            if random.random() > 0.3:
                continue

            try:
                msg = await self._generate_proactive_message()
                if msg and self._proactive_callback:
                    self.log.info(f"[主动消息] {msg!r}")
                    session_id = "cli:direct"
                    turn = self._turn_counter.get(session_id, 0) + 1
                    self._turn_counter[session_id] = turn
                    await self.repo.store_message("assistant", msg, session_id, turn)
                    self._last_message_time = time.time()
                    self._proactive_callback(msg)
            except Exception as e:
                self.log.error(f"[主动消息] 生成失败: {e}")

    async def _generate_proactive_message(self) -> str | None:
        """Ask LLM to generate a proactive message from Monica."""
        mood = await self.repo.get_mood()
        relationship = await self.repo.get_relationship()

        now = dt.now()
        hour = now.hour
        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekday = weekday_names[now.weekday()]
        time_period = (
            "凌晨" if hour < 6
            else "上午" if hour < 12
            else "下午" if hour < 18
            else "晚上"
        )

        prompt = PROACTIVE_PROMPT.format(
            name=self.persona.name,
            weekday=weekday,
            time_period=time_period,
            mood_description=mood.describe(),
            stage=relationship.stage.value,
        )

        response = await self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.config.model,
            max_tokens=256,
            temperature=0.85,
        )

        return response.content.strip() if response.content else None

    async def _generate_error_reply(self) -> str:
        """Let LLM generate a natural error/interruption reply."""
        try:
            mood = await self.repo.get_mood()
            response = await self.provider.chat(
                messages=[{"role": "user", "content": (
                    f"你是{self.persona.name} 你刚才走神了或者手机卡了一下 "
                    f"现在心情：{mood.describe()} "
                    f"用你的方式随便回一句 表示刚才没看到消息或者没反应过来 "
                    f"像真人发微信一样 不要用书面标点 一句话就好"
                )}],
                model=self.config.model,
                max_tokens=128,
                temperature=0.9,
            )
            return response.content.strip() if response.content else "……"
        except Exception:
            return "……"

    async def _generate_session_greeting(self) -> str:
        """Let LLM generate a natural new-session greeting."""
        try:
            now = dt.now()
            hour = now.hour
            weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
            weekday = weekday_names[now.weekday()]
            mood = await self.repo.get_mood()
            relationship = await self.repo.get_relationship()

            response = await self.provider.chat(
                messages=[{"role": "user", "content": (
                    f"你是{self.persona.name} 现在大概是{weekday}"
                    f"{'上午' if hour < 12 else '下午' if hour < 18 else '晚上'} "
                    f"你们重新开始聊天了 就像隔了一段时间又打开了对话 "
                    f"当前心情：{mood.describe()} "
                    f"关系阶段：{relationship.stage.value} "
                    f"用你的方式自然地开场 可以是招呼 可以是你正在做的事 "
                    f"也可以什么都不说就一个语气词 像真人一样 不要用书面标点"
                )}],
                model=self.config.model,
                max_tokens=128,
                temperature=0.9,
            )
            return response.content.strip() if response.content else "嗯"
        except Exception:
            return "嗯"

    async def _get_debug_info(self, session_id: str) -> str:
        mood = await self.repo.get_mood()
        rel = await self.repo.get_relationship()
        events = await self.repo.get_active_events()
        memories = await self.repo.get_recent_memories(limit=5)

        impression = await self.repo.get_impression()

        lines = [
            f"[Debug] Mood: {mood.describe()}",
            f"[Debug] Relationship: {rel.describe()}",
            f"[Debug] Impression: {impression.overall}",
        ]
        if impression.personality_tags:
            lines.append(f"  Tags: {' '.join(impression.personality_tags)}")
        if impression.positive_traits:
            lines.append(f"  Good: {impression.positive_traits}")
        if impression.negative_traits:
            lines.append(f"  Bad: {impression.negative_traits}")
        lines.append(f"[Debug] Active events: {len(events)}")
        for e in events:
            lines.append(f"  - [{e.event_type.value}] {e.summary}")
        lines.append(f"[Debug] Recent memories: {len(memories)}")
        for m in memories:
            lines.append(f"  - [{m.category.value}] {m.content}")

        bundle = self.orchestrator.get_last_context_bundle()
        if bundle:
            lines.append(f"[Debug] Last context: history={bundle['history_count']} msgs")

        if self.config.narrative.enabled:
            progress = await self.narrative.get_progress()
            lines.append(f"[Debug] Narrative: {progress['progress']} beats triggered")
            if progress.get("triggered"):
                for bid in progress["triggered"]:
                    lines.append(f"  - {bid}")
            if progress.get("next_beat"):
                lines.append(f"  Next: {progress['next_beat']} (needs {progress['next_thresholds']})")
                lines.append(f"  Keywords: {progress['next_keywords']}")
            fpath = self.narrative.fragments_path
            lines.append(f"  Fragments: {fpath}")

        return "\n".join(lines)
