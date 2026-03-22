"""SettlementResult — output of light/heavy settlement analysis."""

from __future__ import annotations

from pydantic import BaseModel, Field


class MoodDelta(BaseModel):
    warmth: float = 0
    fatigue: float = 0
    softness: float = 0
    distance: float = 0
    jealous_tension: float = 0
    sadness: float = 0
    calmness: float = 0


class RelationshipDeltaCandidate(BaseModel):
    dimension: str  # closeness, trust, possessiveness, guardedness, dependency
    delta: float
    reason: str


class MemoryCandidate(BaseModel):
    category: str
    content: str
    confidence: float = Field(default=0.7, ge=0, le=1)
    emotional_weight: float = Field(default=0.5, ge=0, le=1)


class EventUpdate(BaseModel):
    event_id: int | str | None = None  # DB int ID, or None for create
    event_type: str = ""
    action: str = "create"  # create / update / close
    summary: str = ""
    importance: int = 5
    possible_followup: str = ""

    def get_int_id(self) -> int | None:
        """Return event_id as int, or None if not a valid DB ID."""
        if self.event_id is None:
            return None
        if isinstance(self.event_id, int):
            return self.event_id
        try:
            return int(self.event_id)
        except (ValueError, TypeError):
            return None


class SettlementResult(BaseModel):
    mood_delta: MoodDelta = Field(default_factory=MoodDelta)
    relationship_delta_candidates: list[RelationshipDeltaCandidate] = Field(default_factory=list)
    memory_candidates: list[MemoryCandidate] = Field(default_factory=list)
    event_updates: list[EventUpdate] = Field(default_factory=list)
    unresolved_topic_updates: list[str] = Field(default_factory=list)
    followup_candidates: list[str] = Field(default_factory=list)
