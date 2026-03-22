"""SettlementEngine — light (per-turn) and heavy (per-session) settlement."""

from __future__ import annotations

import json
from datetime import datetime

from loguru import logger

from ..db.repository import Repository
from ..models import (
    Event,
    EventStatus,
    EventType,
    LongTermMemoryItem,
    MemoryCategory,
    RelationshipStage,
    SettlementResult,
)
from ..models.settlement import EventUpdate, MemoryCandidate, MoodDelta

LIGHT_SETTLEMENT_PROMPT = """你是一个对话分析系统。分析以下这一轮对话，输出JSON结果。

用户说：{user_message}
Monica回复：{assistant_message}

当前关系阶段：{stage}
当前心情：{mood_description}

请分析这轮对话并输出以下JSON（严格遵守格式）：
```json
{{
  "mood_delta": {{
    "warmth": 0, "fatigue": 0, "softness": 0, "distance": 0,
    "jealous_tension": 0, "sadness": 0, "calmness": 0
  }},
  "event_updates": [
    {{
      "action": "create|update|close",
      "event_type": "emotional_probe|comfort_session|teasing_boundary|absence_trace|promise_pending|jealousy_hint|self_disclosure_pending",
      "event_id": null,
      "summary": "",
      "importance": 5,
      "possible_followup": ""
    }}
  ],
  "relationship_delta_candidates": [
    {{"dimension": "closeness|trust|possessiveness|guardedness|dependency", "delta": 0.0, "reason": ""}}
  ],
  "unresolved_topic_updates": [],
  "followup_candidates": []
}}
```

规则：
- mood_delta每个维度的范围是-15到+15
- 每轮对话都应该有情绪波动 哪怕很小（±2~5都可以） 完全为0是不自然的
- 比如对方说了关心的话 warmth应该+3~8 softness+2~5
- 比如对方很久没来 distance可能+5 warmth可能-3
- 比如闲聊没什么内容 fatigue可能+2 calmness可能+1
- event_id在创建时填null 在update/close时填数字ID 不要自己编字符串ID
- 只有发生显著情感互动时才创建event
- relationship_delta_candidates的delta范围是-3到+3（小步慢变）
- 大部分普通对话不需要创建event

只输出JSON，不要其他文字。"""

HEAVY_SETTLEMENT_PROMPT = """你是一个对话分析系统。这是一个完整会话的所有对话（或最近20轮）。请做会话总结分析。

对话记录：
{conversation}

当前关系状态：{relationship_description}
当前阶段：{stage}
Monica之前对这个人的印象：{previous_impression}

请分析整个会话并输出以下JSON：
```json
{{
  "memory_candidates": [
    {{
      "category": "preference|aversion|habit|shared_memory|promise|conflict_trace|sensitivity|relationship_marker",
      "content": "值得长期记住的事",
      "confidence": 0.7,
      "emotional_weight": 0.5
    }}
  ],
  "relationship_delta_candidates": [
    {{"dimension": "closeness|trust|possessiveness|guardedness|dependency", "delta": 0.0, "reason": ""}}
  ],
  "residue": "这次会话留下的情绪残留，用一句话描述。如果没什么特别的就填空字符串",
  "impression_update": {{
    "overall": "Monica现在对这个人的整体印象 用Monica的口吻 像内心独白 比如'挺无聊的一个人' '还行 偶尔说话挺有意思' '有点烦 总是问东问西'",
    "personality_tags": ["对这个人的性格判断 比如 话多 无聊 还算真诚 有点油 等"],
    "positive_traits": ["让Monica有好感的地方 没有就空数组"],
    "negative_traits": ["让Monica不舒服的地方 没有就空数组"],
    "interaction_feel": "和他聊天的感受 比如'还行不累' '有点烦' '偶尔有点意思'",
    "open_questions": ["Monica对他好奇或困惑的地方 没有就空数组"]
  }}
}}
```

记忆写入规则（克制）：
- 只有真正重要的信息才写入记忆：用户的明确偏好、承诺、共同经历、敏感话题、关系标记
- 普通闲聊不需要写入记忆
- 如果对方提到的事可能是随口说的，不要急着记住，confidence设低一些
- 每次会话最多写入0-3条记忆

印象更新规则：
- impression_update是Monica脑子里对这个人的画像 不是客观描述 是她的主观感受
- 基于之前的印象+这次聊天 整体重写 不是追加
- 如果这次聊天很无聊没什么内容 印象可以基本不变
- 用口语 像Monica自己在心里想的 不要书面化

只输出JSON，不要其他文字。"""


class SettlementEngine:
    def __init__(self, repo: Repository, provider, model: str):
        self.repo = repo
        self.provider = provider
        self.model = model
        self.log = logger  # overridden by MonicaLoop for per-user logging

    async def light_settle(
        self,
        user_message: str,
        assistant_message: str,
        turn_number: int,
        session_id: str = "default",
    ) -> SettlementResult | None:
        """Light settlement after each turn. Returns None on failure."""
        self.log.info(f"[轻结算] Turn {turn_number} 开始")
        self.log.debug(f"[轻结算] user={user_message[:80]!r}  assistant={assistant_message[:80]!r}")
        try:
            mood = await self.repo.get_mood()
            relationship = await self.repo.get_relationship()
            self.log.debug(f"[轻结算] mood={mood.describe()[:40]}  stage={relationship.stage.value}")

            prompt = LIGHT_SETTLEMENT_PROMPT.format(
                user_message=user_message,
                assistant_message=assistant_message,
                stage=relationship.stage.value,
                mood_description=mood.describe(),
            )

            response = await self.provider.chat(
                messages=[{"role": "user", "content": prompt}],
                model=self.model,
                temperature=0.1,
                max_tokens=1024,
            )

            self.log.debug(f"[轻结算] LLM返回: {response.content[:200]}")

            result = self._parse_settlement_result(response.content)
            if result is None:
                self.log.warning("[轻结算] 解析失败，跳过本轮结算")
                return None

            # Apply mood delta
            mood_delta = result.mood_delta.model_dump()
            new_mood = mood.apply_delta(mood_delta)
            await self.repo.update_mood(new_mood)
            # Only log non-zero deltas
            nonzero = {k: v for k, v in mood_delta.items() if v != 0}
            if nonzero:
                self.log.info(f"[轻结算] mood变化: {nonzero}")

            # Process event updates
            for eu in result.event_updates:
                self.log.debug(f"[轻结算] 事件: {eu.action} [{eu.event_type}] {eu.summary}")
                await self._apply_event_update(eu)

            # Update short-term context
            ctx = await self.repo.get_short_term_context()
            if result.unresolved_topic_updates:
                ctx.unresolved_topics = result.unresolved_topic_updates
                self.log.debug(f"[轻结算] 未解决话题: {result.unresolved_topic_updates}")
            ctx.add_turn_summary(f"用户：{user_message[:50]} → Monica：{assistant_message[:50]}")
            await self.repo.update_short_term_context(ctx)

            if result.relationship_delta_candidates:
                for rc in result.relationship_delta_candidates:
                    self.log.debug(f"[轻结算] 关系候选: {rc.dimension} {rc.delta:+.2f}")

            if result.followup_candidates:
                self.log.debug(f"[轻结算] 后续候选: {result.followup_candidates}")

            # Log settlement
            await self.repo.log_settlement(
                turn_number, "light", result.model_dump_json()
            )

            self.log.info(f"[轻结算] Turn {turn_number} 完成")
            return result

        except Exception as e:
            self.log.error(f"[轻结算] Turn {turn_number} 失败: {e}", exc_info=True)
            return None

    async def heavy_settle(self, session_id: str = "default") -> SettlementResult | None:
        """Heavy settlement at end of session."""
        self.log.info(f"[重结算] 开始 session={session_id}")
        try:
            messages = await self.repo.get_recent_messages(session_id=session_id, limit=40)
            if not messages:
                self.log.warning("[重结算] 无消息记录，跳过")
                return None

            relationship = await self.repo.get_relationship()
            impression = await self.repo.get_impression()
            self.log.info(f"[重结算] stage={relationship.stage.value}  消息数={len(messages)}")

            conversation = "\n".join(
                f"{'用户' if m['role'] == 'user' else 'Monica'}: {m['content']}"
                for m in messages
            )

            prompt = HEAVY_SETTLEMENT_PROMPT.format(
                conversation=conversation,
                relationship_description=relationship.describe(),
                stage=relationship.stage.value,
                previous_impression=impression.describe_for_prompt(),
            )

            response = await self.provider.chat(
                messages=[{"role": "user", "content": prompt}],
                model=self.model,
                temperature=0.1,
                max_tokens=2048,
            )

            self.log.debug(f"[重结算] LLM返回: {response.content[:200]}")

            data = self._parse_json(response.content)
            if data is None:
                self.log.error("[重结算] JSON解析失败")
                return None

            # Apply relationship deltas
            for candidate in data.get("relationship_delta_candidates", []):
                dim = candidate.get("dimension", "")
                delta = float(candidate.get("delta", 0))
                if hasattr(relationship, dim):
                    old = getattr(relationship, dim)
                    new_val = max(0.0, min(100.0, old + delta))
                    setattr(relationship, dim, new_val)
                    self.log.info(f"[重结算] 关系: {dim} {old:.1f}→{new_val:.1f} ({delta:+.2f})")

            # Set residue
            residue = data.get("residue", "")
            if residue:
                relationship.residue = residue
                self.log.debug(f"[重结算] 残留: {residue}")

            # Check stage transitions
            old_stage = relationship.stage
            relationship = self._check_stage_transition(relationship)
            if relationship.stage != old_stage:
                self.log.info(f"[重结算] 关系阶段跳转! {old_stage.value} → {relationship.stage.value}")
            relationship.updated_at = datetime.now()
            await self.repo.update_relationship(relationship)

            # Store memory candidates
            memory_candidates = data.get("memory_candidates", [])
            for mc in memory_candidates:
                mem = LongTermMemoryItem(
                    category=MemoryCategory(mc["category"]),
                    content=mc["content"],
                    confidence=mc.get("confidence", 0.7),
                    emotional_weight=mc.get("emotional_weight", 0.5),
                )
                await self.repo.store_memory(mem)
            if memory_candidates:
                self.log.info(f"[重结算] 写入记忆 {len(memory_candidates)} 条")

            # Update user impression
            impression_data = data.get("impression_update")
            if impression_data:
                from ..models.impression import UserImpression
                new_impression = UserImpression(
                    overall=impression_data.get("overall", impression.overall),
                    personality_tags=impression_data.get("personality_tags", []),
                    positive_traits=impression_data.get("positive_traits", []),
                    negative_traits=impression_data.get("negative_traits", []),
                    interaction_feel=impression_data.get("interaction_feel", ""),
                    open_questions=impression_data.get("open_questions", []),
                )
                await self.repo.update_impression(new_impression)
                self.log.info(f"[重结算] 印象更新: {new_impression.overall[:60]}")

            # Decay old memories
            await self.repo.decay_all_memories(factor=0.95)

            # Build result for logging
            result = SettlementResult(
                relationship_delta_candidates=[
                    from_dict_to_rdc(c)
                    for c in data.get("relationship_delta_candidates", [])
                ],
                memory_candidates=[
                    MemoryCandidate(**mc) for mc in memory_candidates
                ],
            )

            turn = await self.repo.get_max_turn_number(session_id)
            await self.repo.log_settlement(turn, "heavy", result.model_dump_json())

            self.log.info("[重结算] 完成")
            return result

        except Exception as e:
            self.log.error(f"[重结算] 失败: {e}", exc_info=True)
            return None

    def _check_stage_transition(self, rel) -> object:
        """Check if relationship should transition to next stage."""
        if (
            rel.stage == RelationshipStage.POLITE_DISTANT
            and rel.closeness >= 35
            and rel.trust >= 25
        ):
            rel.stage = RelationshipStage.FAMILIAR_PROBING
            self.log.info("Stage transition: polite_distant -> familiar_probing")
        elif (
            rel.stage == RelationshipStage.FAMILIAR_PROBING
            and rel.closeness >= 65
            and rel.trust >= 50
        ):
            rel.stage = RelationshipStage.SUBTLE_DEPENDENCY
            self.log.info("Stage transition: familiar_probing -> subtle_dependency")
        return rel

    async def _apply_event_update(self, eu: EventUpdate) -> None:
        int_id = eu.get_int_id()
        if eu.action == "create" and eu.event_type:
            event = Event(
                event_type=EventType(eu.event_type),
                status=EventStatus.OPEN,
                importance=eu.importance,
                summary=eu.summary,
                possible_followup=eu.possible_followup,
            )
            await self.repo.create_event(event)
        elif eu.action == "close" and int_id:
            await self.repo.close_event(int_id)
        elif eu.action == "update" and int_id:
            updates = {}
            if eu.summary:
                updates["summary"] = eu.summary
            if eu.possible_followup:
                updates["possible_followup"] = eu.possible_followup
            if updates:
                await self.repo.update_event(int_id, **updates)

    def _parse_settlement_result(self, text: str | None) -> SettlementResult | None:
        data = self._parse_json(text)
        if data is None:
            return None
        try:
            return SettlementResult(
                mood_delta=MoodDelta(**data.get("mood_delta", {})),
                relationship_delta_candidates=[
                    from_dict_to_rdc(c)
                    for c in data.get("relationship_delta_candidates", [])
                ],
                event_updates=[
                    EventUpdate(**e) for e in data.get("event_updates", [])
                ],
                unresolved_topic_updates=[
                    ut if isinstance(ut, str) else ut.get("topic", ut.get("content", str(ut)))
                    for ut in data.get("unresolved_topic_updates", [])
                ],
                followup_candidates=[
                    fc if isinstance(fc, str) else fc.get("content", fc.get("type", str(fc)))
                    for fc in data.get("followup_candidates", [])
                ],
            )
        except Exception as e:
            self.log.error(f"Failed to parse settlement result: {e}")
            return None

    def _parse_json(self, text: str | None) -> dict | None:
        if not text:
            return None
        # Try to extract JSON from markdown code blocks
        import re

        match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
        raw = match.group(1) if match else text
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            # Try json_repair
            try:
                from json_repair import repair_json

                return json.loads(repair_json(raw))
            except Exception:
                self.log.error(f"Failed to parse JSON from settlement response: {text[:200]}")
                return None


def from_dict_to_rdc(d: dict):
    from ..models.settlement import RelationshipDeltaCandidate

    return RelationshipDeltaCandidate(
        dimension=d.get("dimension", ""),
        delta=float(d.get("delta", 0)),
        reason=d.get("reason", ""),
    )
