"""ShortTermContext — current conversation context."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ShortTermContext(BaseModel):
    current_topic: str = ""
    recent_turn_summaries: list[str] = Field(default_factory=list)  # max 5
    last_emotional_shift: str = ""
    last_user_intent: str = ""
    unresolved_topics: list[str] = Field(default_factory=list)
    last_significant_exchange: str = ""
    updated_at: datetime = Field(default_factory=datetime.now)

    def add_turn_summary(self, summary: str) -> None:
        self.recent_turn_summaries.append(summary)
        if len(self.recent_turn_summaries) > 5:
            self.recent_turn_summaries = self.recent_turn_summaries[-5:]
        self.updated_at = datetime.now()
