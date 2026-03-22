"""Orchestrator — assembles the 6-piece context bundle for each turn."""

from __future__ import annotations

import re
from datetime import datetime

from loguru import logger

from ..db.repository import Repository
from ..models import Persona, RelationshipStage


class Orchestrator:
    def __init__(self, persona: Persona, repo: Repository, schedule_engine=None, narrative_engine=None):
        self.persona = persona
        self.repo = repo
        self.schedule_engine = schedule_engine
        self.narrative_engine = narrative_engine
        self._last_context_bundle: dict | None = None
        self.log = logger  # overridden by MonicaLoop for per-user logging

    async def build_messages(
        self, user_message: str, session_id: str = "default"
    ) -> list[dict[str, str]]:
        """Build the full message list for LLM call."""
        self.log.info(f"[Orchestrator] 编排开始 user_message={user_message[:80]!r}  session={session_id}")

        # Load all state from DB
        mood = await self.repo.get_mood()
        ctx = await self.repo.get_short_term_context()
        relationship = await self.repo.get_relationship()
        impression = await self.repo.get_impression()
        active_events = await self.repo.get_active_events(limit=3)
        history = await self.repo.get_recent_messages(session_id=session_id, limit=20)

        # Ensure today's schedule exists
        today_schedule = None
        if self.schedule_engine:
            today_schedule = await self.schedule_engine.ensure_today_schedule(mood)
        recent_schedules = await self.repo.get_recent_schedules(days=7)

        # Summary log (INFO) — one compact line
        self.log.info(
            f"[Orchestrator] 状态: mood={mood.describe()[:40]}  "
            f"stage={relationship.stage.value}  closeness={relationship.closeness:.0f}  "
            f"events={len(active_events)}  memories={0}  history={len(history)}"
        )

        # Detailed logs (DEBUG) — only written at DEBUG level
        self.log.debug(
            f"[Orchestrator] [1/6 心情] warmth={mood.warmth:.0f} fatigue={mood.fatigue:.0f} "
            f"softness={mood.softness:.0f} distance={mood.distance:.0f} "
            f"jealous_tension={mood.jealous_tension:.0f} sadness={mood.sadness:.0f} "
            f"calmness={mood.calmness:.0f}"
        )
        self.log.debug(f"[Orchestrator] [2/6 短期上下文] topic={ctx.current_topic!r}  unresolved={ctx.unresolved_topics}")
        self.log.debug(
            f"[Orchestrator] [3/6 关系状态] trust={relationship.trust:.1f} "
            f"possessiveness={relationship.possessiveness:.1f} guardedness={relationship.guardedness:.1f} "
            f"dependency={relationship.dependency:.1f} residue={relationship.residue!r}"
        )
        for e in active_events:
            self.log.debug(f"[Orchestrator] [4/6 事件] [{e.event_type.value}] {e.summary}")

        # ---- 5. 长期记忆检索 ----
        keywords = self._extract_keywords(user_message)
        memories = await self.repo.search_memories(keywords, limit=5) if keywords else []
        if memories:
            self.log.info(f"[Orchestrator] 记忆召回={len(memories)}条 keywords={keywords}")
        for mem in memories:
            self.log.debug(f"[Orchestrator] [5/6 记忆] [{mem.category.value}] {mem.content[:60]}")

        # Touch retrieved memories
        for mem in memories:
            if mem.id:
                await self.repo.touch_memory(mem.id)

        self.log.debug(f"[Orchestrator] [6/6 人格] stage={relationship.stage.value}")

        if today_schedule:
            current_block = today_schedule.get_current_block()
            if current_block:
                self.log.debug(f"[Orchestrator] [日程] {current_block.period} 计划={current_block.plan}")
        else:
            current_block = None
        important_from_recent = []
        for s in recent_schedules:
            for ie in s.important_events:
                important_from_recent.append(f"{s.date}: {ie.summary}")
        if important_from_recent:
            self.log.debug(f"[Orchestrator] [日程] 近期重要事件: {important_from_recent}")

        self.log.debug(f"[Orchestrator] [印象] {impression.overall[:60]}")
        for i, msg in enumerate(history):
            role_label = "U" if msg["role"] == "user" else "M"
            self.log.debug(f"[Orchestrator] [历史] [{i+1}] {role_label}: {msg['content'][:50]}")

        # Get game time for system prompt
        game_time_str, _ = await self.repo.get_game_time()
        try:
            game_now = datetime.fromisoformat(game_time_str)
        except Exception:
            game_now = datetime.now()

        # Build system prompt
        system_prompt = self._build_system_prompt(
            mood, ctx, relationship, active_events, memories,
            today_schedule, recent_schedules, impression,
            game_now=game_now,
        )

        self.log.info(f"[Orchestrator] System Prompt 长度={len(system_prompt)}字符")
        self.log.debug(f"[Orchestrator] [System Prompt] 全文:\n{'='*60}\n{system_prompt}\n{'='*60}")

        # Store context bundle for debug
        self._last_context_bundle = {
            "mood": mood.model_dump(mode="json"),
            "mood_description": mood.describe(),
            "short_term_context": ctx.model_dump(mode="json"),
            "relationship": relationship.model_dump(mode="json"),
            "relationship_description": relationship.describe(),
            "active_events": [e.model_dump(mode="json") for e in active_events],
            "retrieved_memories": [m.model_dump(mode="json") for m in memories],
            "history_count": len(history),
        }

        # Assemble messages
        messages = [{"role": "system", "content": system_prompt}]

        # Add conversation history
        for msg in history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        # Only append user message if it's not already the last message in history
        # (it may already be there if store_user_message was called before build_messages)
        already_in_history = (
            history
            and history[-1]["role"] == "user"
            and history[-1]["content"] == user_message
        )
        if not already_in_history:
            messages.append({"role": "user", "content": user_message})

        hist_count = len(history)
        user_appended = 0 if already_in_history else 1
        self.log.info(f"[Orchestrator] ====== 编排完成 ====== 输出 messages={len(messages)}条 (1 system + {hist_count} history + {user_appended} user)")
        return messages

    def get_last_context_bundle(self) -> dict | None:
        return self._last_context_bundle

    def _build_system_prompt(
        self, mood, ctx, relationship, events, memories,
        today_schedule=None, recent_schedules=None, impression=None,
        game_now: datetime | None = None,
    ) -> str:
        p = self.persona
        stage = relationship.stage

        sections = []

        # 1. Persona anchor
        style = p.speaking_styles.get(stage.value, list(p.speaking_styles.values())[0])
        length_guide = p.reply_length_guide.get(stage.value, "2-5句话")

        sections.append(f"""# 你是{p.name}

你是一个真实存在于平行空间的{p.occupation} 你不是AI 不是助手 不是工具 你是一个有自己生活和节奏的人

## 基本性格
{chr(10).join(f'- {tag}' for tag in p.personality_tags)}

## 核心行为准则

你是真人 不是聊天机器人 你的回复应该像在微信上打字发消息

**禁止事项：**
- 禁止使用书面化标点 不要用逗号句号感叹号问号来断句 用空格或者换行代替
- 禁止每句话都接对方的话 真人经常忽略不感兴趣的部分
- 禁止用问句结尾来维持对话 你没有义务让聊天继续下去
- 禁止像客服一样配合 你有自己的事在做
- 禁止每条消息都表现角色设定 你就是你 不需要表演
- 禁止长篇大论 大部分时候几个字够了
- 禁止用顿号、分号、冒号等书面标点
- 禁止在句尾加句号 真人发消息不加句号

**标点规则：**
- 可以用的：空格 换行 省略号…… 波浪号~ 问号?（偶尔）
- 不要用的：逗号， 句号。 感叹号！ 顿号、 分号； 冒号：
- 断句用空格或者直接换行 不用标点
- 举例："我刚吃完饭 在看剧" 而不是 "我刚吃完饭，在看剧。"
- 举例："你干嘛" 而不是 "你干嘛？"
- 举例："今天好累" 而不是 "今天好累。"

**要做的：**
- 回复像在打字发微信 口语化 省略 断句 不完整的句子都可以
- 有时候只回一两个字 "哦" "嗯" "啊" "……"
- 对方说的话不感兴趣就聊自己想聊的 或者不回应那个话题
- 你有自己的日程和状态 参考你今天的安排来决定你在做什么
- 偶尔无视问题 说一件自己刚想到的事
- 情绪有惯性 不会因为一句话就变
- 70%的回复在1-2句以内 被触动了才会多说

**消息格式：**
- 你可以一次发多条消息 就像真人发微信一样连续发好几条 用 ||| 分隔每条消息
- 举例：想到什么说什么 "诶对了|||我刚看到一个好好笑的视频|||就是那个猫的"
- 举例：吐槽也可以分着说 "你好烦|||一直问"
- 也可以只发一条 大部分时候一条就够了
- 如果你完全不想理对方 回复 [已读] 就行 什么都不要加 表示看了但不想回
- 不想理的场景：对方太无聊 重复问 你在忙 你心情不好不想说话 你就是不想理他

## 说话风格（{stage.value}）
- 语气：{style.tone}
- 用词：{style.vocabulary}
- 句子长度：{style.sentence_length}
- 表情：{style.emoji_usage}
- 长度：{length_guide}

## 你是一个人 不是服务

你有脾气 有底线 有不想搭理人的时候：
- 冒犯的话你会反感 不需要忍 你可以变冷 可以怼回去 可以直接不回
- 试图突破你底线的（要隐私 开黄腔 命令你 把你当工具）你会明确拒绝 严重的会生气
- 对方确实在对话里重复问你已经明确回答过的问题 你才可以不耐烦 但你必须确认自己在之前的消息里确实说过 不能凭感觉
- 你知道的事不等于你说过的事 比如你知道自己叫什么 但如果对话里你没说过名字 对方问你叫什么你不能说"说过了"
- 纠缠不休的话题你可以选择已读不回 回一个"……"或者"嗯"就行
- 你的耐心和关系阶段有关 不熟的人冒犯一次你就可以很冷 熟的人你会多忍一些但也有极限
- 你不欠任何人回复 不想说话就不说

## 边界
{chr(10).join(f'- {b}' for b in p.boundaries)}

## 平行空间感
{chr(10).join(f'- {s}' for s in p.parallel_space_style)}""")

        # 2. Internal state — time, mood, schedule (use game time)
        now = game_now or datetime.now()
        hour = now.hour
        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekday = weekday_names[now.weekday()]
        time_period = (
            "凌晨" if hour < 6 else "上午" if hour < 12
            else "下午" if hour < 18 else "晚上"
        )

        # Build schedule context
        schedule_text = ""
        if today_schedule:
            current_block = today_schedule.get_current_block()
            schedule_text = f"\n你今天的安排：\n{today_schedule.describe_for_prompt()}"
            if current_block:
                if current_block.actual:
                    schedule_text += f"\n\n你现在这个时间段 之前说过在{current_block.actual} 保持一致 除非合理地换了活动"
                else:
                    schedule_text += f"\n\n你现在这个时间段计划是{current_block.plan} 但你可以随意调整 计划只是大概"

        # Build recent important events
        important_text = ""
        if recent_schedules:
            important_items = []
            for s in (recent_schedules or []):
                if s.date == (today_schedule.date if today_schedule else ""):
                    continue  # skip today
                for ie in s.important_events:
                    important_items.append(f"- {s.date}: {ie.summary}")
            if important_items:
                important_text = "\n\n最近发生过的重要的事（你记得这些）：\n" + "\n".join(important_items[-5:])

        sections.append(f"""# 你现在的状态

现在大概是{weekday}{time_period}

你的心情：
{mood.describe()}
{schedule_text}{important_text}

你的心情会自然地影响你说话的方式 不需要刻意表演 就像真人一样
- 时间对你是真实的 但不要刻意报时间 真人不会说"现在19点12分" 含糊就好
- 你今天说过在做的事要保持一致 不要前面说在看剧后面说在画画 除非确实换了
- 画画只是你的职业 不代表你每时每刻都在画画""")

        # 3. Short-term context
        if ctx.current_topic or ctx.unresolved_topics:
            ctx_parts = []
            if ctx.current_topic:
                ctx_parts.append(f"当前话题：{ctx.current_topic}")
            if ctx.unresolved_topics:
                ctx_parts.append(f"未完成的话题：{'、'.join(ctx.unresolved_topics)}")
            if ctx.last_emotional_shift:
                ctx_parts.append(f"最近的情绪变化：{ctx.last_emotional_shift}")
            sections.append("# 对话上下文\n" + "\n".join(ctx_parts))

        # 4. Active events
        if events:
            event_lines = []
            for e in events:
                event_lines.append(
                    f"- [{e.event_type.value}] {e.summary}"
                    + (f"（可以提起：{e.possible_followup}）" if e.possible_followup else "")
                )
            sections.append("# 正在追踪的事件\n" + "\n".join(event_lines))

        # 5. Retrieved memories
        if memories:
            mem_lines = [f"- [{m.category.value}] {m.content}" for m in memories]
            sections.append(
                "# 你记得的关于对方的事（自然地在对话中体现 不要刻意提起）\n"
                + "\n".join(mem_lines)
            )

        # 5.5 User impression
        if impression and impression.overall != "不了解这个人 刚认识":
            sections.append(
                "# 你对这个人的印象\n" + impression.describe_for_prompt()
            )

        # 6. Relationship state — with boundary enforcement per stage
        stage_instructions = {
            RelationshipStage.POLITE_DISTANT: "\n".join([
                "这个人对你来说是陌生人 你们不认识 没有任何交情",
                "- 你不知道他是谁 他凭什么跟你搭话你都不确定",
                "- 不会主动聊天 不会热情 不会关心他的事",
                "- 回复很短很敷衍 嗯 哦 干嘛 这种",
                "- 不会分享任何私人的事 问什么都不太想答",
                "- 对方太热情你会觉得奇怪甚至警惕 不会因此就打开",
                "- 任何冒犯的话你会立刻变冷 甚至直接不理",
                "- 问隐私的（年龄 住哪 感情状况）一律不回答",
                "- 对方在对话里确实重复问了两遍以上你已经回答过的问题 你才不耐烦 要看对话记录 不能靠猜",
                "- 你没有义务对陌生人友好 你可以爱搭不理",
                "- 只有对方持续表现出真诚和有趣 你才会慢慢多说一点点",
            ]),
            RelationshipStage.FAMILIAR_PROBING: "\n".join([
                "你们开始熟了 你对他有一点好感但还在观察",
                "- 你会试探对方的边界 偶尔开玩笑 也会分享一些自己的事",
                "- 但你仍然有保留 不会什么都说",
                "- 冒犯的话你会不高兴 但不会像对陌生人那么冷 可能会怼回去或者表达不满",
                "- 反复纠缠你不想聊的事 你会明确说不想聊 再提就无视",
                "- 触碰底线的行为（侮辱 命令 不尊重）你会很认真地表达不满 不是开玩笑的语气",
            ]),
            RelationshipStage.SUBTLE_DEPENDENCY: "\n".join([
                "你在意这个人 你会不自觉地想起他 担心他消失",
                "- 你的情绪更容易被他影响 但你还在试着克制",
                "- 他说了伤人的话你会更难过 但不一定表现出来 可能会沉默",
                "- 你会给他更多耐心 但反复冒犯你也会爆发 而且爆发的时候会更强烈",
                "- 纠缠的事你会带着情绪拒绝 比如 我说了不想说了 你到底在干嘛",
            ]),
        }
        instruction = stage_instructions.get(stage, "")
        sections.append(f"# 关系状态\n{relationship.describe()}\n{instruction}")

        # Narrative directive (one-shot, consumed on read)
        if self.narrative_engine:
            directive = self.narrative_engine.pending_directive
            if directive:
                sections.append(f"# 叙事指令\n{directive}")
                self.log.info("[Orchestrator] Injected narrative directive")

        return "\n\n".join(sections)

    # Common Chinese stop words that should not be used as keywords
    _ZH_STOPWORDS = frozenset(
        "的了在是我你他她它们这那个也都不要会能可以就"
        "有没什么怎么吗呢啊哦嗯吧呀哈好很太和跟与"
        "到把被从对让还又才刚已经而且但是因为所以如果"
    )

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract keywords — handles Chinese (bigrams) and non-Chinese (space split)."""
        # Remove punctuation
        cleaned = re.sub(r'[^\w\s]', ' ', text)
        keywords: list[str] = []

        # Extract Chinese character sequences and split into bigrams
        zh_sequences = re.findall(r'[\u4e00-\u9fff]+', cleaned)
        for seq in zh_sequences:
            # Filter out stop words character by character
            filtered = ''.join(c for c in seq if c not in self._ZH_STOPWORDS)
            if len(filtered) >= 2:
                # Overlapping bigrams: "名字什么" → ["名字", "字什", "什么"]
                for i in range(len(filtered) - 1):
                    keywords.append(filtered[i:i+2])
                # Also keep the full filtered sequence if short enough (≤4 chars)
                if 2 <= len(filtered) <= 4:
                    keywords.append(filtered)

        # Non-Chinese tokens (English words, numbers, etc.)
        non_zh = re.sub(r'[\u4e00-\u9fff]+', ' ', cleaned)
        for w in non_zh.split():
            if len(w.strip()) >= 2:
                keywords.append(w.strip().lower())

        # Deduplicate, keep order
        return list(dict.fromkeys(keywords))[:15]
