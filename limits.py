"""Дневной лимит прогнозов: общий для всех разделов, сутки по московскому времени.

Первый день: 2 прогноза, дальше по 1 в сутки. Администратор без ограничений.
"""
from datetime import datetime, timedelta

import stats

ADMIN_ID = 954199052
FIRST_DAY = 2
NEXT_DAYS = 1


def plural(n: int) -> str:
    return "запрос" if n % 10 == 1 and n % 100 != 11 else \
        "запроса" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "запросов"


def state(uid: int) -> tuple[int, int]:
    """(дневной лимит, сколько осталось сегодня)"""
    today = stats.now().date().isoformat()
    limit = FIRST_DAY if stats.first_day(uid) == today else NEXT_DAYS
    return limit, max(0, limit - stats.used_today(uid))


def _reset_text() -> str:
    now = stats.now()
    reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    minutes = int((reset - now).total_seconds() // 60) + 1
    return (f"Сейчас {now:%H:%M} по Москве. Новый запрос будет доступен {reset:%d.%m} в 00:00 "
            f"(через {minutes // 60} ч {minutes % 60} мин).")


def notice(uid: int) -> str:
    """Что сказать пользователю о его лимите. Для администратора пустая строка."""
    if uid == ADMIN_ID:
        return ""
    _, left = state(uid)
    if not left:
        return "⏳ На сегодня запросы закончились.\n" + _reset_text()
    now = stats.now()
    return (f"⏳ У вас на сегодня {left} {plural(left)} (до 00:00 по Москве, сейчас {now:%H:%M}).\n"
            "Хорошо подумайте, что вам сейчас важнее посчитать.")


def take(uid: int):
    """Списывает запрос. Возвращает номер списания (для возврата) или None, если лимит исчерпан."""
    if uid != ADMIN_ID and not state(uid)[1]:
        return None
    return stats.add_usage(uid)
