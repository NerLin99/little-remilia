"""Companionship timing and message logic (no Qt dependency)."""
from __future__ import annotations

import random
from datetime import date

from remilia.content.dialogue import HOVER_CHAT, format_minutes


def check_day_rollover(
    today_date: str,
    today_seconds: float,
    *,
    current_day: date | None = None,
) -> tuple[str, float]:
    """Reset today's counter when the calendar day changes."""
    today = (current_day or date.today()).isoformat()
    if today_date != today:
        return today, 0.0
    return today_date, today_seconds


def companion_message(today_seconds: float, total_seconds: float) -> str:
    today_m = format_minutes(today_seconds)
    total_m = format_minutes(total_seconds)
    if random.random() < 0.45:
        return f"今天 {today_m} 分钟，累计 {total_m} 分钟。绳匠还真有耐心呢。"
    template = random.choice(HOVER_CHAT)
    try:
        return template.format(today=today_m, total=total_m)
    except Exception:
        return f"今天 {today_m} 分钟，累计 {total_m} 分钟。绳匠还真有耐心呢。"
