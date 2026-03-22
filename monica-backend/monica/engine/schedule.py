"""ScheduleEngine — generates and manages Monica's daily routines."""

from __future__ import annotations

import json
from datetime import date, datetime

from loguru import logger

from ..db.repository import Repository
from ..models.schedule import DailySchedule, TimeBlock

SCHEDULE_GENERATION_PROMPT = """你是一个生活安排生成器 为一个年轻女画家生成今天的大致日程

今天是{weekday} {date_str}
这是{day_type}

她的当前心情：
{mood_description}

最近几天她做过的事（避免重复）：
{recent_context}

请生成她今天4个时间段的大致安排 输出JSON：
```json
{{
  "time_blocks": [
    {{"period": "morning", "plan": "..."}},
    {{"period": "afternoon", "plan": "..."}},
    {{"period": "evening", "plan": "..."}},
    {{"period": "night", "plan": "..."}}
  ]
}}
```

规则：
- 她是画家 但不是每天都画画 可能一周画3-4天
- {day_type_rules}
- plan用简短的描述 10-20个字 像她自己的内心想法
- 安排要合理：早上可能赖床/吃早餐/出门 下午可能工作/逛街/见朋友 晚上可能看剧/画画/出去吃饭
- 不要每天都一样 要有变化 但也不要太离谱
- 深夜大部分时候应该是睡觉 偶尔失眠或者熬夜
- 考虑她的心情 累的时候安排轻松的 心情好的时候可能出去玩

只输出JSON"""

WORKDAY_RULES = "工作日她可能会画画、去画室、见客户、处理订单 但也可能摸鱼"
WEEKEND_RULES = "休息日她比较自由 可能睡懒觉、出去玩、逛展览、见朋友、宅在家"

ACTIVITY_UPDATE_PROMPT = """分析Monica的这轮对话 判断她提到了自己正在做什么或做了什么

用户：{user_message}
Monica：{assistant_message}

如果Monica提到了她在做的事情 输出JSON：
```json
{{"activity": "她在做的事", "is_important": false, "important_reason": ""}}
```

如果她没提到具体活动 输出：
```json
{{"activity": "", "is_important": false, "important_reason": ""}}
```

判断重要事件的标准（is_important=true）：
- 提到具体的人（朋友、家人等）
- 情绪波动很大的事（吵架、感动、难过等）
- 承诺或约定
- 人生节点（搬家、展览、生病等）
- 不是日常琐事

只输出JSON"""


class ScheduleEngine:
    def __init__(self, repo: Repository, provider, model: str):
        self.repo = repo
        self.provider = provider
        self.model = model
        self.log = logger  # overridden by MonicaLoop for per-user logging

    async def ensure_today_schedule(self, mood) -> DailySchedule:
        """Get or generate today's schedule."""
        today = date.today().isoformat()
        schedule = await self.repo.get_schedule(today)

        if schedule:
            self.log.info(f"[日程] 今日日程已存在: {today}")
            return schedule

        logger.info(f"[日程] 生成今日日程: {today}")
        schedule = await self._generate_schedule(today, mood)
        await self.repo.save_schedule(schedule)

        # Cleanup old schedules
        deleted = await self.repo.cleanup_old_schedules(keep_days=7)
        if deleted:
            self.log.info(f"[日程] 清理了 {deleted} 条过期日程")

        return schedule

    async def update_activity_from_conversation(
        self, user_message: str, assistant_message: str
    ) -> None:
        """After each turn, check if Monica mentioned an activity and update schedule."""
        try:
            prompt = ACTIVITY_UPDATE_PROMPT.format(
                user_message=user_message,
                assistant_message=assistant_message,
            )

            response = await self.provider.chat(
                messages=[{"role": "user", "content": prompt}],
                model=self.model,
                temperature=0.1,
                max_tokens=256,
            )

            data = self._parse_json(response.content)
            if not data:
                return

            activity = data.get("activity", "")
            is_important = data.get("is_important", False)

            if activity:
                today = date.today().isoformat()
                hour = datetime.now().hour
                period = (
                    "night" if hour < 6
                    else "morning" if hour < 12
                    else "afternoon" if hour < 18
                    else "evening"
                )
                await self.repo.update_schedule_activity(today, period, activity)
                self.log.info(f"[日程] 更新活动: {period} → {activity}")

            if is_important:
                reason = data.get("important_reason", activity)
                today = date.today().isoformat()
                await self.repo.add_important_event(today, reason, 0.7)
                self.log.info(f"[日程] 标记重要事件: {reason}")

        except Exception as e:
            self.log.error(f"[日程] 更新活动失败: {e}")

    async def _generate_schedule(self, date_str: str, mood) -> DailySchedule:
        """Ask LLM to generate a day's schedule."""
        d = date.fromisoformat(date_str)
        weekday = d.weekday()  # 0=Monday
        is_workday = weekday < 5
        weekday_names = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

        # Get recent schedules for context
        recent = await self.repo.get_recent_schedules(days=3)
        recent_context = ""
        if recent:
            for s in recent:
                lines = [f"{s.date}:"]
                for b in s.time_blocks:
                    actual = b.actual if b.actual else b.plan
                    lines.append(f"  {b.period}: {actual}")
                if s.important_events:
                    for ie in s.important_events:
                        lines.append(f"  [重要] {ie.summary}")
                recent_context += "\n".join(lines) + "\n"
        else:
            recent_context = "（没有最近的记录）"

        prompt = SCHEDULE_GENERATION_PROMPT.format(
            weekday=weekday_names[weekday],
            date_str=date_str,
            day_type="工作日" if is_workday else "休息日",
            mood_description=mood.describe(),
            recent_context=recent_context,
            day_type_rules=WORKDAY_RULES if is_workday else WEEKEND_RULES,
        )

        response = await self.provider.chat(
            messages=[{"role": "user", "content": prompt}],
            model=self.model,
            temperature=0.7,
            max_tokens=512,
        )

        data = self._parse_json(response.content)
        if not data:
            self.log.warning("[日程] LLM返回解析失败 使用默认日程")
            return self._default_schedule(date_str, is_workday)

        blocks = []
        for b in data.get("time_blocks", []):
            blocks.append(TimeBlock(
                period=b.get("period", ""),
                plan=b.get("plan", ""),
            ))

        schedule = DailySchedule(
            date=date_str,
            is_workday=is_workday,
            time_blocks=blocks,
        )
        logger.info(f"[日程] 生成完成:\n{schedule.describe_for_prompt()}")
        return schedule

    def _default_schedule(self, date_str: str, is_workday: bool) -> DailySchedule:
        """Fallback schedule if LLM fails."""
        return DailySchedule(
            date=date_str,
            is_workday=is_workday,
            time_blocks=[
                TimeBlock(period="morning", plan="还没想好"),
                TimeBlock(period="afternoon", plan="看情况"),
                TimeBlock(period="evening", plan="再说吧"),
                TimeBlock(period="night", plan="大概会睡觉"),
            ],
        )

    def _parse_json(self, text: str | None) -> dict | None:
        if not text:
            return None
        import re
        match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
        raw = match.group(1) if match else text
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            try:
                from json_repair import repair_json
                return json.loads(repair_json(raw))
            except Exception:
                self.log.error(f"[日程] JSON解析失败: {text[:200]}")
                return None
