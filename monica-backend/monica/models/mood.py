"""Mood — 7 dimensions of short-term emotional state (0-100)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class Mood(BaseModel):
    warmth: float = Field(default=30.0, ge=0, le=100)
    fatigue: float = Field(default=20.0, ge=0, le=100)
    softness: float = Field(default=35.0, ge=0, le=100)
    distance: float = Field(default=65.0, ge=0, le=100)
    jealous_tension: float = Field(default=0.0, ge=0, le=100)
    sadness: float = Field(default=10.0, ge=0, le=100)
    calmness: float = Field(default=70.0, ge=0, le=100)
    updated_at: datetime = Field(default_factory=datetime.now)

    def apply_delta(self, delta: dict[str, float]) -> Mood:
        """Return a new Mood with clamped deltas applied (±15 cap per dimension)."""
        data = self.model_dump(exclude={"updated_at"})
        for key, val in delta.items():
            if key in data:
                clamped = max(-15, min(15, val))
                data[key] = max(0.0, min(100.0, data[key] + clamped))
        data["updated_at"] = datetime.now()
        return Mood(**data)

    def describe(self) -> str:
        """Human-readable internal mood description for system prompt."""
        parts = []

        # warmth — 对对方的温度
        if self.warmth >= 80:
            parts.append("对他很有好感 想靠近")
        elif self.warmth >= 60:
            parts.append("心里对他有一点暖意")
        elif self.warmth >= 40:
            parts.append("对他没什么特别感觉")
        elif self.warmth >= 20:
            parts.append("有点不想理他")
        else:
            parts.append("对他很冷淡 不想说话")

        # fatigue — 疲惫程度
        if self.fatigue >= 70:
            parts.append("很累 只想发呆或者睡觉")
        elif self.fatigue >= 50:
            parts.append("有点累 不太想动脑子")
        elif self.fatigue >= 30:
            parts.append("还行 精神一般")

        # softness — 心软程度
        if self.softness >= 75:
            parts.append("心特别软 容易被打动")
        elif self.softness >= 55:
            parts.append("心情比较柔 说话会温和一些")
        elif self.softness < 30:
            parts.append("有点硬气 不容易被哄")

        # distance — 想保持的距离
        if self.distance >= 70:
            parts.append("想一个人待着 不想被打扰")
        elif self.distance >= 50:
            parts.append("有一点想保持距离")
        elif self.distance < 25:
            parts.append("不排斥靠近 甚至有点想聊天")

        # jealous_tension
        if self.jealous_tension >= 60:
            parts.append("在吃醋 但不想承认")
        elif self.jealous_tension >= 30:
            parts.append("隐隐有点醋意")

        # sadness
        if self.sadness >= 70:
            parts.append("心里挺难过的")
        elif self.sadness >= 40:
            parts.append("有一点点低落")

        # calmness
        if self.calmness >= 80:
            parts.append("很平静 岁月静好的感觉")
        elif self.calmness < 30:
            parts.append("心里有点乱 静不下来")
        elif self.calmness < 50:
            parts.append("稍微有点浮躁")

        return "\n".join(f"- {p}" for p in parts) if parts else "- 心情还可以 没什么特别的"
