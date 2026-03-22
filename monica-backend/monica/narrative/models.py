"""Data models for the narrative system."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class FragmentDef(BaseModel):
    """A file fragment to drop on disk when a beat triggers."""

    type: str  # "text" or "image"
    filename: str
    content: str | None = None  # for text fragments, inline content
    prompt: str | None = None  # for image fragments, generation prompt


class Beat(BaseModel):
    """A single story beat definition loaded from YAML."""

    id: str
    phase: str  # 起 / 承 / 转 / 合
    thresholds: dict[str, float]  # e.g. {"closeness": 25, "trust": 15}
    keywords: list[str]
    directive: str  # injected into system prompt on trigger
    fragments: list[FragmentDef] = Field(default_factory=list)


class NarrativeScript(BaseModel):
    """A full narrative script containing multiple beats."""

    name: str
    description: str = ""
    beats: list[Beat]


class TriggeredBeat(BaseModel):
    """Record of a beat that has been triggered."""

    beat_id: str
    triggered_at: str


class NarrativeState(BaseModel):
    """Persistent narrative progress."""

    script_name: str = "canvas"
    current_beat: int = 0  # index of next beat to trigger
    triggered_beats: list[TriggeredBeat] = Field(default_factory=list)
    updated_at: datetime = Field(default_factory=datetime.now)
