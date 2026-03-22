"""UserImpression — Monica's evolving impression of the user."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class UserImpression(BaseModel):
    """Monica 对用户的整体印象 每次重结算时由 LLM 重新生成
    不是追加 而是基于所有信息重写 像一个人脑子里对另一个人的模糊画像"""

    # 整体印象 — 一段自然语言 像 Monica 内心对这个人的感觉
    overall: str = "不了解这个人 刚认识"

    # 性格标签 — Monica 觉得这个人是什么样的
    personality_tags: list[str] = Field(default_factory=list)

    # 好感点 — 让 Monica 对这个人有好感的地方
    positive_traits: list[str] = Field(default_factory=list)

    # 反感点 — 让 Monica 不舒服的地方
    negative_traits: list[str] = Field(default_factory=list)

    # 相处感受 — Monica 和他聊天的感觉
    interaction_feel: str = ""

    # 未解的疑问 — Monica 对这个人好奇或困惑的地方
    open_questions: list[str] = Field(default_factory=list)

    updated_at: datetime = Field(default_factory=datetime.now)

    def describe_for_prompt(self) -> str:
        """Format for system prompt."""
        parts = [f"你对这个人的印象：{self.overall}"]

        if self.personality_tags:
            parts.append(f"你觉得他是：{' '.join(self.personality_tags)}")

        if self.positive_traits:
            parts.append("让你有好感的地方：")
            for t in self.positive_traits:
                parts.append(f"- {t}")

        if self.negative_traits:
            parts.append("让你不舒服的地方：")
            for t in self.negative_traits:
                parts.append(f"- {t}")

        if self.interaction_feel:
            parts.append(f"和他聊天的感觉：{self.interaction_feel}")

        if self.open_questions:
            parts.append("你对他好奇的：")
            for q in self.open_questions:
                parts.append(f"- {q}")

        return "\n".join(parts)
