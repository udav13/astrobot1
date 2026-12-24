"""Статистика в users.db (SQLite). Дни считаются по московскому времени."""
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

DB = Path(__file__).with_name("users.db")
MSK = timezone(timedelta(hours=3))


def now() -> datetime:
    return datetime.now(MSK)


def _now() -> str:
    return now().isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    db = sqlite3.connect(DB)
    db.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, first_start TEXT, last_start TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS forecasts (user_id INTEGER, created TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS compat (user_id INTEGER, created TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS reports (user_id INTEGER, kind TEXT, created TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS usage (user_id INTEGER, created TEXT)")
    return db


def register_start(user_id: int) -> bool:
    """Запоминает запуск. True, если пользователь новый."""
    now = _now()
    with closing(_connect()) as db, db:
        new = db.execute("INSERT OR IGNORE INTO users VALUES (?, ?, ?)", (user_id, now, now)).rowcount == 1
        db.execute("UPDATE users SET last_start = ? WHERE id = ?", (now, user_id))
    return new


def register_forecast(user_id: int) -> None:
    with closing(_connect()) as db, db:
        db.execute("INSERT INTO forecasts VALUES (?, ?)", (user_id, _now()))


def register_compat(user_id: int) -> None:
    with closing(_connect()) as db, db:
        db.execute("INSERT INTO compat VALUES (?, ?)", (user_id, _now()))


def register_report(user_id: int, kind: str) -> None:
    with closing(_connect()) as db, db:
        db.execute("INSERT INTO reports VALUES (?, ?, ?)", (user_id, kind, _now()))


def first_day(user_id: int) -> str:
    """Дата первого использования бота (ГГГГ-ММ-ДД)."""
    with closing(_connect()) as db:
        dates = [db.execute("SELECT first_start FROM users WHERE id = ?", (user_id,)).fetchone(),
                 db.execute("SELECT MIN(created) FROM usage WHERE user_id = ?", (user_id,)).fetchone()]
    return min([row[0][:10] for row in dates if row and row[0]], default=_now()[:10])


def used_today(user_id: int) -> int:
    with closing(_connect()) as db:
        return db.execute("SELECT COUNT(*) FROM usage WHERE user_id = ? AND created LIKE ?",
                          (user_id, _now()[:10] + "%")).fetchone()[0]


def add_usage(user_id: int) -> int:
    with closing(_connect()) as db, db:
        return db.execute("INSERT INTO usage VALUES (?, ?)", (user_id, _now())).lastrowid


def refund_usage(row_id: int) -> None:
    with closing(_connect()) as db, db:
        db.execute("DELETE FROM usage WHERE rowid = ?", (row_id,))


def summary() -> str:
    today = _now()[:10] + "%"
    with closing(_connect()) as db:
        def count(sql, *args):
            return db.execute(sql, args).fetchone()[0]
        other = "".join(f"\n/{kind}: всего {n}, сегодня {t}" for kind, n, t in db.execute(
            "SELECT kind, COUNT(*), SUM(created LIKE ?) FROM reports GROUP BY kind ORDER BY kind", (today,)))
        return ("📊 Статистика\n"
                f"Всего пользователей: {count('SELECT COUNT(*) FROM users')}\n"
                f"Новых сегодня: {count('SELECT COUNT(*) FROM users WHERE first_start LIKE ?', today)}\n"
                f"Запускали /start сегодня: {count('SELECT COUNT(*) FROM users WHERE last_start LIKE ?', today)}\n"
                f"Расчётов соляра всего: {count('SELECT COUNT(*) FROM forecasts')}\n"
                f"Расчётов соляра сегодня: {count('SELECT COUNT(*) FROM forecasts WHERE created LIKE ?', today)}\n"
                f"Расчётов совместимости всего: {count('SELECT COUNT(*) FROM compat')}\n"
                f"Расчётов совместимости сегодня: {count('SELECT COUNT(*) FROM compat WHERE created LIKE ?', today)}" + other)
