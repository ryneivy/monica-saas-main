"""RelationshipState — tracks the evolving relationship between Monica and the user."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class RelationshipStage(StrEnum):
    POLITE_DISTANT = "polite_distant"
    FAMILIAR_PROBING = "familiar_probing"
    SUBTLE_DEPENDENCY = "subtle_dependency"


class RelationshipState(BaseModel):
    closeness: float = Field(default=5.0, ge=0, le=100)
    trust: float = Field(default=5.0, ge=0, le=100)
    possessiveness: float = Field(default=0.0, ge=0, le=100)
    guardedness: float = Field(default=60.0, ge=0, le=100)
    dependency: float = Field(default=0.0, ge=0, le=100)
    stage: RelationshipStage = RelationshipStage.POLITE_DISTANT
    residue: str = ""  # lingering emotional residue from last session
    updated_at: datetime = Field(default_factory=datetime.now)

    def describe(self) -> str:
        """One-line internal relationship description for system prompt."""
        stage_labels = {
            RelationshipStage.POLITE_DISTANT: "礼貌但有距离",
            RelationshipStage.FAMILIAR_PROBING: "渐渐熟悉，会试探边界",
            RelationshipStage.SUBTLE_DEPENDENCY: "有依赖感，会在意对方",
        }
        label = stage_labels.get(self.stage, self.stage)
        parts = [f"当前阶段：{label}"]
        parts.append(f"亲密度{self.closeness:.0f}")
        parts.append(f"信任{self.trust:.0f}")
        if self.possessiveness > 10:
            parts.append(f"占有欲{self.possessiveness:.0f}")
        if self.guardedness > 30:
            parts.append(f"防备心{self.guardedness:.0f}")
        if self.residue:
            parts.append(f"残留情绪：{self.residue}")
        return "，".join(parts)
