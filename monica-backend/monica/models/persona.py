"""Persona — immutable character configuration loaded from YAML."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel


class SpeakingStyle(BaseModel):
    tone: str
    vocabulary: str
    sentence_length: str
    emoji_usage: str
    example_phrases: list[str] = []


class StageTransition(BaseModel):
    from_stage: str
    to_stage: str
    closeness_min: float
    trust_min: float
    min_turns: int


class Persona(BaseModel):
    name: str
    occupation: str
    age_strategy: str  # e.g. "never reveal exact age"
    personality_tags: list[str]
    boundaries: list[str]
    speaking_styles: dict[str, SpeakingStyle]  # keyed by stage name
    emotional_baseline: dict[str, float]  # warmth, fatigue, etc.
    stage_transitions: list[StageTransition]
    reply_length_guide: dict[str, str]  # keyed by stage name
    parallel_space_style: list[str]  # expressions about living in parallel space

    @classmethod
    def from_yaml(cls, path: str | Path) -> Persona:
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f)
        return cls(**data)
