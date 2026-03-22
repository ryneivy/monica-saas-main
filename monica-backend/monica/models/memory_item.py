"""LongTermMemoryItem — persistent memories about the user and relationship."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class MemoryCategory(StrEnum):
    PREFERENCE = "preference"
    AVERSION = "aversion"
    HABIT = "habit"
    SHARED_MEMORY = "shared_memory"
    PROMISE = "promise"
    CONFLICT_TRACE = "conflict_trace"
    SENSITIVITY = "sensitivity"
    RELATIONSHIP_MARKER = "relationship_marker"


class LongTermMemoryItem(BaseModel):
    id: int | None = None
    category: MemoryCategory
    content: str
    source_turn_ids: list[int] = Field(default_factory=list)
    confidence: float = Field(default=0.7, ge=0, le=1)
    emotional_weight: float = Field(default=0.5, ge=0, le=1)
    last_used_at: datetime = Field(default_factory=datetime.now)
    decay_score: float = Field(default=1.0, ge=0, le=1)
    created_at: datetime = Field(default_factory=datetime.now)
