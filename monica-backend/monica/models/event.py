"""Event — relationship events tracked across conversations."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class EventType(StrEnum):
    EMOTIONAL_PROBE = "emotional_probe"
    COMFORT_SESSION = "comfort_session"
    TEASING_BOUNDARY = "teasing_boundary"
    ABSENCE_TRACE = "absence_trace"
    PROMISE_PENDING = "promise_pending"
    JEALOUSY_HINT = "jealousy_hint"
    SELF_DISCLOSURE_PENDING = "self_disclosure_pending"


class EventStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    ARCHIVED = "archived"


class Event(BaseModel):
    id: int | None = None
    event_type: EventType
    status: EventStatus = EventStatus.OPEN
    importance: int = Field(default=5, ge=1, le=10)
    summary: str = ""
    related_message_ids: list[int] = Field(default_factory=list)
    emotion_weight: float = Field(default=0.5, ge=0, le=1)
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    possible_followup: str = ""
