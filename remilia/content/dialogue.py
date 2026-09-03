"""Dialogue lines and time-of-day helpers (no Qt dependency)."""
from __future__ import annotations

from datetime import datetime

HOVER_CHAT = [
    "今天 {today} 分钟，一共 {total} 分钟啦",
    "小蕾米今天已经陪你 {today} 分钟啦",
    "累计陪你 {total} 分钟了哦～",
    "嗯？有事找我吗～",
    "发呆也是一种陪伴呢",
    "别摸太久，我会骄傲的",
    "……你在干嘛呀",
    "工作加油，我在这儿看着",
    "渴了记得喝水哦",
    "再陪你待一会儿也没关系",
    "秘密：其实我很喜欢被盯着看",
    "今天也是可爱的一天",
]

MORNING_LINES = [
    "早上好～新的一天也要加油哦",
    "早啊，睫毛都还没醒透呢",
    "早安，今天也请多指教",
]
AFTERNOON_LINES = [
    "下午好，要不要稍微歇口气？",
    "午后容易犯困……我陪你醒着",
    "下午好～进度还顺利吗",
]
EVENING_LINES = [
    "晚上好，今天辛苦啦",
    "夜色刚好，我继续陪着你",
    "晚安前再陪一会儿？",
]
REST_LINES = [
    "坐很久了，起来走走吧～",
    "眨眨眼，看看远处？",
    "休息一下，我等你回来",
    "肩膀放松——对，就是这样",
]
SITTING_LINES = [
    "你已经好久没理我了……",
    "还在忙吗？我有点想你了",
    "久坐对身体不好哦",
]
WELCOME_LINES = [
    "欢迎回来～",
    "你回来啦，我等你好久了",
    "终于回来了呢",
]


def period_of_day(now: datetime | None = None) -> str:
    hour = (now or datetime.now()).hour
    if 5 <= hour < 11:
        return "morning"
    if 11 <= hour < 18:
        return "afternoon"
    return "evening"


def greeting_lines_for_period(period: str) -> list[str]:
    if period == "morning":
        return MORNING_LINES
    if period == "afternoon":
        return AFTERNOON_LINES
    return EVENING_LINES


def format_minutes(seconds: float) -> int:
    return max(0, int(seconds // 60))
