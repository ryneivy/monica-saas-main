"""DailySchedule — Monica's daily routine and activity tracking."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TimeBlock(BaseModel):
    """A rough plan for a time period."""
    period: str  # morning / afternoon / evening / night
    plan: str  # what Monica roughly plans to do
    actual: str = ""  # what she actually said she did (updated during conversation)


class ImportantEvent(BaseModel):
    """An important event worth remembering beyond 1 week."""
    summary: str
    emotional_weight: float = 0.5  # how emotionally significant


class DailySchedule(BaseModel):
    date: str  # YYYY-MM-DD
    is_workday: bool = True
    time_blocks: list[TimeBlock] = Field(default_factory=list)
    important_events: list[ImportantEvent] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.now)

    def get_current_block(self) -> TimeBlock | None:
        """Get the time block for the current hour."""
        hour = datetime.now().hour
        if hour < 6:
            period = "night"
        elif hour < 12:
            period = "morning"
        elif hour < 18:
            period = "afternoon"
        else:
            period = "evening"

        for block in self.time_blocks:
            if block.period == period:
                return block
        return None

    def describe_for_prompt(self) -> str:
        """Format schedule for system prompt — natural language."""
        lines = []
        for block in self.time_blocks:
            label = {
                "morning": "上午", "afternoon": "下午",
                "evening": "晚上", "night": "深夜"
            }.get(block.period, block.period)
            if block.actual:
                lines.append(f"- {label}：计划{block.plan} 实际{block.actual}")
            else:
                lines.append(f"- {label}：{block.plan}")
        return "\n".join(lines)
