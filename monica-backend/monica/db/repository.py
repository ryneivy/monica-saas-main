"""Repository — all CRUD operations for Monica's SQLite database."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import aiosqlite

from ..models import (
    Event,
    EventStatus,
    EventType,
    LongTermMemoryItem,
    MemoryCategory,
    Mood,
    RelationshipStage,
    RelationshipState,
    ShortTermContext,
)
from ..models.impression import UserImpression
from ..models.schedule import DailySchedule, ImportantEvent, TimeBlock
from .connection import get_connection


class Repository:

    def __init__(self, db_path: str | Path | None = None):
        self._db_path = str(db_path) if db_path else None
        self._conn: aiosqlite.Connection | None = None

    async def _get_conn(self) -> aiosqlite.Connection:
        """Return persistent connection, creating lazily on first call."""
        if self._conn is not None:
            return self._conn
        if self._db_path:
            from .connection import open_persistent
            self._conn = await open_persistent(self._db_path)
        else:
            self._conn = await get_connection()
        return self._conn

    async def close(self) -> None:
        """Close the persistent connection (called by LoopManager on cleanup)."""
        if self._conn is not None:
            try:
                await self._conn.close()
            except Exception:
                pass
            self._conn = None

    # ── Messages ──

    async def store_message(
        self, role: str, content: str, session_id: str = "default", turn_number: int = 0
    ) -> int:
        # Use game time for message timestamps
        game_time_str, _ = await self.get_game_time()
        db = await self._get_conn()
        cursor = await db.execute(
            "INSERT INTO messages (session_id, role, content, timestamp, turn_number) "
            "VALUES (?, ?, ?, ?, ?)",
            (session_id, role, content, game_time_str, turn_number),
        )
        await db.commit()
        return cursor.lastrowid

    async def delete_last_message(self, session_id: str, turn_number: int) -> None:
        """Delete the last user message for a failed turn (avoid polluting history)."""
        db = await self._get_conn()
        await db.execute(
            "DELETE FROM messages WHERE id = ("
            "  SELECT id FROM messages WHERE session_id = ? AND turn_number = ? "
            "  ORDER BY id DESC LIMIT 1"
            ")",
            (session_id, turn_number),
        )
        await db.commit()

    async def get_recent_messages(
        self, session_id: str = "default", limit: int = 20
    ) -> list[dict]:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT id, role, content, timestamp, turn_number FROM messages "
            "WHERE session_id = ? ORDER BY id DESC LIMIT ?",
            (session_id, limit),
        )
        rows = await cursor.fetchall()
        return [
            {
                "id": r["id"],
                "role": r["role"],
                "content": r["content"],
                "timestamp": r["timestamp"],
                "turn_number": r["turn_number"],
            }
            for r in reversed(rows)
        ]

    async def get_max_turn_number(self, session_id: str = "default") -> int:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT MAX(turn_number) as max_turn FROM messages WHERE session_id = ?",
            (session_id,),
        )
        row = await cursor.fetchone()
        return row["max_turn"] or 0

    # ── Mood ──

    async def get_mood(self) -> Mood:
        db = await self._get_conn()
        cursor = await db.execute("SELECT * FROM mood_state WHERE id = 1")
        row = await cursor.fetchone()
        if not row:
            return Mood()
        return Mood(
            warmth=row["warmth"],
            fatigue=row["fatigue"],
            softness=row["softness"],
            distance=row["distance"],
            jealous_tension=row["jealous_tension"],
            sadness=row["sadness"],
            calmness=row["calmness"],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def update_mood(self, mood: Mood) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE mood_state SET warmth=?, fatigue=?, softness=?, distance=?, "
            "jealous_tension=?, sadness=?, calmness=?, updated_at=? WHERE id=1",
            (
                mood.warmth,
                mood.fatigue,
                mood.softness,
                mood.distance,
                mood.jealous_tension,
                mood.sadness,
                mood.calmness,
                mood.updated_at.isoformat(),
            ),
        )
        await db.commit()

    # ── ShortTermContext ──

    async def get_short_term_context(self) -> ShortTermContext:
        db = await self._get_conn()
        cursor = await db.execute("SELECT context_json FROM short_term_context WHERE id = 1")
        row = await cursor.fetchone()
        if not row or not row["context_json"] or row["context_json"] == "{}":
            return ShortTermContext()
        return ShortTermContext.model_validate_json(row["context_json"])

    async def update_short_term_context(self, ctx: ShortTermContext) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE short_term_context SET context_json=?, updated_at=? WHERE id=1",
            (ctx.model_dump_json(), datetime.now().isoformat()),
        )
        await db.commit()

    # ── RelationshipState ──

    async def get_relationship(self) -> RelationshipState:
        db = await self._get_conn()
        cursor = await db.execute("SELECT * FROM relationship_state WHERE id = 1")
        row = await cursor.fetchone()
        if not row:
            return RelationshipState()
        return RelationshipState(
            closeness=row["closeness"],
            trust=row["trust"],
            possessiveness=row["possessiveness"],
            guardedness=row["guardedness"],
            dependency=row["dependency"],
            stage=RelationshipStage(row["stage"]),
            residue=row["residue"],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def update_relationship(self, rel: RelationshipState) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE relationship_state SET closeness=?, trust=?, possessiveness=?, "
            "guardedness=?, dependency=?, stage=?, residue=?, updated_at=? WHERE id=1",
            (
                rel.closeness,
                rel.trust,
                rel.possessiveness,
                rel.guardedness,
                rel.dependency,
                rel.stage.value,
                rel.residue,
                rel.updated_at.isoformat(),
            ),
        )
        await db.commit()

    # ── Events ──

    async def create_event(self, event: Event) -> int:
        db = await self._get_conn()
        cursor = await db.execute(
            "INSERT INTO events (event_type, status, importance, summary, "
            "related_message_ids, emotion_weight, possible_followup) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                event.event_type.value,
                event.status.value,
                event.importance,
                event.summary,
                json.dumps(event.related_message_ids),
                event.emotion_weight,
                event.possible_followup,
            ),
        )
        await db.commit()
        return cursor.lastrowid

    async def get_active_events(self, limit: int = 3) -> list[Event]:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM events WHERE status = 'open' ORDER BY importance DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._row_to_event(r) for r in rows]

    async def update_event(self, event_id: int, **kwargs) -> None:
        db = await self._get_conn()
        sets = []
        vals = []
        for k, v in kwargs.items():
            if k == "related_message_ids":
                v = json.dumps(v)
            sets.append(f"{k}=?")
            vals.append(v)
        sets.append("updated_at=?")
        vals.append(datetime.now().isoformat())
        vals.append(event_id)
        await db.execute(
            f"UPDATE events SET {', '.join(sets)} WHERE id=?",
            vals,
        )
        await db.commit()

    async def close_event(self, event_id: int) -> None:
        await self.update_event(event_id, status=EventStatus.CLOSED.value)

    def _row_to_event(self, row) -> Event:
        return Event(
            id=row["id"],
            event_type=EventType(row["event_type"]),
            status=EventStatus(row["status"]),
            importance=row["importance"],
            summary=row["summary"],
            related_message_ids=json.loads(row["related_message_ids"]),
            emotion_weight=row["emotion_weight"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
            possible_followup=row["possible_followup"],
        )

    # ── Long-Term Memories ──

    async def store_memory(self, item: LongTermMemoryItem) -> int:
        db = await self._get_conn()
        cursor = await db.execute(
            "INSERT INTO long_term_memories (category, content, source_turn_ids, "
            "confidence, emotional_weight, decay_score) VALUES (?, ?, ?, ?, ?, ?)",
            (
                item.category.value,
                item.content,
                json.dumps(item.source_turn_ids),
                item.confidence,
                item.emotional_weight,
                item.decay_score,
            ),
        )
        await db.commit()
        return cursor.lastrowid

    async def search_memories(
        self, keywords: list[str], limit: int = 5
    ) -> list[LongTermMemoryItem]:
        """Search memories using keyword overlap + emotional_weight + decay_score + recency.

        Memories with zero keyword hits require a much higher score to be returned,
        preventing irrelevant high-emotion memories from polluting context.
        """
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM long_term_memories ORDER BY decay_score DESC"
        )
        rows = await cursor.fetchall()
        scored = []
        for r in rows:
            content_lower = r["content"].lower()
            # keyword overlap score (0.4 weight)
            keyword_hits = sum(1 for kw in keywords if kw.lower() in content_lower)
            keyword_score = min(keyword_hits / max(len(keywords), 1), 1.0) * 0.4

            # emotional weight (0.3 weight)
            emo_score = r["emotional_weight"] * 0.3

            # decay score (0.2 weight)
            decay = r["decay_score"] * 0.2

            # recency (0.1 weight) — newer = higher
            last_used = datetime.fromisoformat(r["last_used_at"])
            days_ago = (datetime.now() - last_used).days
            recency = max(0, 1 - days_ago / 365) * 0.1

            total = keyword_score + emo_score + decay + recency

            # Require at least one keyword hit; without keyword relevance,
            # only surface memories with very high emotional weight (>0.8)
            if keyword_hits > 0 and total > 0.05:
                scored.append((total, r))
            elif keyword_hits == 0 and r["emotional_weight"] > 0.8 and total > 0.35:
                scored.append((total, r))

        scored.sort(key=lambda x: x[0], reverse=True)
        results = []
        for _, r in scored[:limit]:
            results.append(self._row_to_memory(r))
        return results

    async def get_recent_memories(self, limit: int = 10) -> list[LongTermMemoryItem]:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM long_term_memories ORDER BY created_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._row_to_memory(r) for r in rows]

    async def decay_all_memories(self, factor: float = 0.95) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE long_term_memories SET decay_score = decay_score * ?", (factor,)
        )
        await db.commit()

    async def touch_memory(self, memory_id: int) -> None:
        """Update last_used_at to now."""
        db = await self._get_conn()
        await db.execute(
            "UPDATE long_term_memories SET last_used_at=? WHERE id=?",
            (datetime.now().isoformat(), memory_id),
        )
        await db.commit()

    def _row_to_memory(self, row) -> LongTermMemoryItem:
        return LongTermMemoryItem(
            id=row["id"],
            category=MemoryCategory(row["category"]),
            content=row["content"],
            source_turn_ids=json.loads(row["source_turn_ids"]),
            confidence=row["confidence"],
            emotional_weight=row["emotional_weight"],
            last_used_at=datetime.fromisoformat(row["last_used_at"]),
            decay_score=row["decay_score"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    # ── Settlement Logs ──

    async def log_settlement(
        self, turn_number: int, settlement_type: str, result_json: str
    ) -> None:
        db = await self._get_conn()
        await db.execute(
            "INSERT INTO settlement_logs (turn_number, settlement_type, result_json) "
            "VALUES (?, ?, ?)",
            (turn_number, settlement_type, result_json),
        )
        await db.commit()

    async def get_settlement_log(self, turn_number: int) -> dict | None:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM settlement_logs WHERE turn_number = ? "
            "ORDER BY created_at DESC LIMIT 1",
            (turn_number,),
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "turn_number": row["turn_number"],
            "settlement_type": row["settlement_type"],
            "result_json": json.loads(row["result_json"]),
            "created_at": row["created_at"],
        }

    # ── User Impression ──

    async def get_impression(self) -> UserImpression:
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT impression_json FROM user_impression WHERE id = 1"
        )
        row = await cursor.fetchone()
        if not row or not row["impression_json"] or row["impression_json"] == "{}":
            return UserImpression()
        return UserImpression.model_validate_json(row["impression_json"])

    async def update_impression(self, impression: UserImpression) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE user_impression SET impression_json=?, updated_at=? WHERE id=1",
            (impression.model_dump_json(), datetime.now().isoformat()),
        )
        await db.commit()

    # ── Daily Schedules ──

    async def get_schedule(self, date_str: str) -> DailySchedule | None:
        """Get schedule for a specific date (YYYY-MM-DD)."""
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM daily_schedules WHERE date = ?", (date_str,)
        )
        row = await cursor.fetchone()
        if not row:
            return None
        return DailySchedule(
            date=row["date"],
            is_workday=bool(row["is_workday"]),
            time_blocks=[TimeBlock(**b) for b in json.loads(row["schedule_json"])],
            important_events=[
                ImportantEvent(**e)
                for e in json.loads(row["important_events_json"])
            ],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    async def save_schedule(self, schedule: DailySchedule) -> None:
        """Insert or replace a daily schedule."""
        db = await self._get_conn()
        await db.execute(
            "INSERT OR REPLACE INTO daily_schedules "
            "(date, is_workday, schedule_json, important_events_json, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                schedule.date,
                int(schedule.is_workday),
                json.dumps(
                    [b.model_dump() for b in schedule.time_blocks], ensure_ascii=False
                ),
                json.dumps(
                    [e.model_dump() for e in schedule.important_events],
                    ensure_ascii=False,
                ),
                schedule.created_at.isoformat(),
            ),
        )
        await db.commit()

    async def update_schedule_activity(
        self, date_str: str, period: str, actual: str
    ) -> None:
        """Update what Monica actually did in a time block."""
        schedule = await self.get_schedule(date_str)
        if not schedule:
            return
        for block in schedule.time_blocks:
            if block.period == period:
                block.actual = actual
                break
        await self.save_schedule(schedule)

    async def add_important_event(
        self, date_str: str, summary: str, emotional_weight: float = 0.5
    ) -> None:
        """Mark an important event on a date."""
        schedule = await self.get_schedule(date_str)
        if not schedule:
            schedule = DailySchedule(date=date_str)
        schedule.important_events.append(
            ImportantEvent(summary=summary, emotional_weight=emotional_weight)
        )
        await self.save_schedule(schedule)

    async def get_recent_schedules(self, days: int = 7) -> list[DailySchedule]:
        """Get schedules from the last N days, ordered by date desc."""
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT * FROM daily_schedules "
            "WHERE date >= date('now', ? || ' days') "
            "ORDER BY date DESC",
            (f"-{days}",),
        )
        rows = await cursor.fetchall()
        return [
            DailySchedule(
                date=r["date"],
                is_workday=bool(r["is_workday"]),
                time_blocks=[
                    TimeBlock(**b) for b in json.loads(r["schedule_json"])
                ],
                important_events=[
                    ImportantEvent(**e)
                    for e in json.loads(r["important_events_json"])
                ],
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]

    async def cleanup_old_schedules(self, keep_days: int = 7) -> int:
        """Delete schedules older than keep_days, but preserve important events."""
        db = await self._get_conn()
        # Delete old schedules that have NO important events
        cursor = await db.execute(
            "DELETE FROM daily_schedules "
            "WHERE date < date('now', ? || ' days') "
            "AND important_events_json = '[]'",
            (f"-{keep_days}",),
        )
        deleted_trivial = cursor.rowcount

        # For old schedules WITH important events, clear time_blocks but keep events
        await db.execute(
            "UPDATE daily_schedules SET schedule_json = '[]' "
            "WHERE date < date('now', ? || ' days') "
            "AND important_events_json != '[]'",
            (f"-{keep_days}",),
        )
        await db.commit()
        return deleted_trivial

    # ── Narrative State ──

    async def get_narrative_state(self) -> "NarrativeState":
        from ..narrative.models import NarrativeState, TriggeredBeat

        db = await self._get_conn()
        cursor = await db.execute("SELECT * FROM narrative_state WHERE id = 1")
        row = await cursor.fetchone()
        if not row:
            return NarrativeState()
        return NarrativeState(
            script_name=row["script_name"],
            current_beat=row["current_beat"],
            triggered_beats=[
                TriggeredBeat(**tb) for tb in json.loads(row["triggered_beats"])
            ],
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    async def update_narrative_state(self, state: "NarrativeState") -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE narrative_state SET script_name=?, current_beat=?, "
            "triggered_beats=?, updated_at=? WHERE id=1",
            (
                state.script_name,
                state.current_beat,
                json.dumps(
                    [tb.model_dump() for tb in state.triggered_beats],
                    ensure_ascii=False,
                ),
                state.updated_at.isoformat(),
            ),
        )
        await db.commit()

    async def reset_narrative_state(self) -> None:
        db = await self._get_conn()
        await db.execute(
            "UPDATE narrative_state SET script_name='canvas', current_beat=0, "
            "triggered_beats='[]', updated_at=datetime('now') WHERE id=1"
        )
        await db.commit()

    # ── Game Clock ──

    async def get_game_time(self) -> tuple[str, int]:
        """Return (game_time_str, total_days) with real-time elapsed since last update."""
        db = await self._get_conn()
        cursor = await db.execute(
            "SELECT game_time, total_days, updated_at FROM game_clock WHERE id = 1"
        )
        row = await cursor.fetchone()
        if not row:
            return "2025-04-01 08:00:00", 1

        game_time_str = row["game_time"]
        total_days = row["total_days"]
        updated_at_str = row["updated_at"]

        # Calculate elapsed real time since last DB update
        game_dt = datetime.fromisoformat(game_time_str)
        stored_updated = datetime.fromisoformat(updated_at_str)
        now_utc = datetime.utcnow()
        elapsed = now_utc - stored_updated

        if elapsed.total_seconds() <= 0:
            return game_time_str, total_days

        # Add elapsed real time to game time
        new_game_dt = game_dt + elapsed
        new_total_days = total_days
        if new_game_dt.date() > game_dt.date():
            new_total_days += (new_game_dt.date() - game_dt.date()).days

        return new_game_dt.strftime("%Y-%m-%d %H:%M:%S"), new_total_days

    async def advance_game_time(self, hours: float) -> tuple[str, int]:
        """Advance game clock by `hours` and return (new_time_str, total_days).

        First syncs elapsed real time, then adds fast-forward hours on top.
        """
        # get_game_time already includes real-time elapsed
        current_time_str, total_days = await self.get_game_time()
        try:
            game_dt = datetime.fromisoformat(current_time_str)
            new_dt = game_dt + timedelta(hours=hours)
            if new_dt.date() > game_dt.date():
                total_days += (new_dt.date() - game_dt.date()).days
            new_time_str = new_dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            new_time_str = current_time_str
        db = await self._get_conn()
        await db.execute(
            "UPDATE game_clock SET game_time = ?, total_days = ?, "
            "updated_at = datetime('now') WHERE id = 1",
            (new_time_str, total_days),
        )
        await db.commit()
        return new_time_str, total_days

    # ── Reset ──

    async def reset_all(self) -> None:
        """Reset all state — use with caution."""
        db = await self._get_conn()
        for table in [
            "messages",
            "events",
            "long_term_memories",
            "settlement_logs",
            "persona_snapshot",
            "daily_schedules",
        ]:
            await db.execute(f"DELETE FROM {table}")
        await db.execute(
            "UPDATE mood_state SET warmth=30, fatigue=20, softness=35, distance=65, "
            "jealous_tension=0, sadness=10, calmness=70, updated_at=datetime('now') WHERE id=1"
        )
        await db.execute(
            "UPDATE short_term_context SET context_json='{}', "
            "updated_at=datetime('now') WHERE id=1"
        )
        await db.execute(
            "UPDATE relationship_state SET closeness=5, trust=5, possessiveness=0, "
            "guardedness=60, dependency=0, stage='polite_distant', residue='', "
            "updated_at=datetime('now') WHERE id=1"
        )
        await db.execute(
            "UPDATE user_impression SET impression_json='{}', "
            "updated_at=datetime('now') WHERE id=1"
        )
        await db.execute(
            "UPDATE narrative_state SET script_name='canvas', current_beat=0, "
            "triggered_beats='[]', updated_at=datetime('now') WHERE id=1"
        )
        await db.execute(
            "UPDATE game_clock SET game_time=datetime('now', 'localtime'), total_days=1, "
            "updated_at=datetime('now') WHERE id=1"
        )
        await db.commit()
