"""Проверка статистики: 10 выдуманных пользователей.
python test_stats.py          создать и прислать уведомления
python test_stats.py clean    удалить тестовые записи
"""
import asyncio
import os
import sys
from contextlib import closing
from types import SimpleNamespace

from aiogram import Bot

import bot as solar
import stats

# у настоящих пользователей ID положительные, поэтому отрицательные не пересекутся с ними
TEST_IDS = [-n for n in range(1, 11)]


def clean():
    with closing(stats._connect()) as db, db:
        db.execute("DELETE FROM users WHERE id < 0")
        db.execute("DELETE FROM forecasts WHERE user_id < 0")
        db.execute("DELETE FROM compat WHERE user_id < 0")
        db.execute("DELETE FROM reports WHERE user_id < 0")
        db.execute("DELETE FROM usage WHERE user_id < 0")
    print("Тестовые записи удалены.")


async def main():
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("Сначала задайте BOT_TOKEN, как при запуске бота")
    clean()
    async with Bot(token) as tg:
        for n, uid in enumerate(TEST_IDS, 1):
            user = SimpleNamespace(id=uid, full_name=f"ТЕСТ {n}", username=None)
            await solar.notify_admin(SimpleNamespace(from_user=user, bot=tg))
            if n <= 3:
                stats.register_forecast(uid)  # только счётчик, прогноз не считается
            print(f"{n}/10")
            await asyncio.sleep(1.2)
    print(stats.summary())


if __name__ == "__main__":
    if sys.argv[1:] == ["clean"]:
        clean()
    else:
        asyncio.run(main())
