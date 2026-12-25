"""Прогнозы на день, неделю и месяц: транзиты к натальной карте. Время московское."""
from datetime import datetime, timedelta, timezone

import astro
import natal
import reports_texts as T
from texts import HOUSES

MSK = timezone(timedelta(hours=3))
WEEKDAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
# что приносит транзитная планета
BRINGS = {"Солнце": "внимание и силы", "Луна": "настроение", "Меркурий": "новости и разговоры",
          "Венера": "симпатии и удовольствия", "Марс": "энергию и споры", "Юпитер": "возможности",
          "Сатурн": "обязательства и проверку", "Уран": "неожиданности", "Нептун": "вдохновение и туман",
          "Плутон": "глубокие перемены"}
ADVICE = {"easy": "идёт легко, используйте это", "hard": "возможно напряжение, не спешите с резкими решениями",
          "join": "тема выходит на первый план"}
TARGETS = {"Солнце": "самоощущения", "Луна": "эмоций", "Меркурий": "мыслей и общения", "Венера": "любви и денег",
           "Марс": "действий", "Юпитер": "роста", "Сатурн": "обязанностей",
           "Асцендент": "того, как вы себя проявляете", "MC": "карьеры"}
NOTE = "Прогноз для размышления и развлечения, а не основание для важных решений."


def natal_points(c):
    points = {p: c["lon"][p] for p in TARGETS if p in c["lon"]}
    if c["known"]:
        points |= {"Асцендент": c["asc"], "MC": c["mc"]}
    else:
        points.pop("Луна", None)
    return points


def cusps_of(c):
    if c["cusps"]:
        return c["cusps"]
    first = 30 * natal.sign(c["lon"]["Солнце"])
    return [(first + 30 * i) % 360 for i in range(12)]


def transits(c, start: datetime, days: int, planets, step_hours: int):
    """Самые точные моменты аспектов за период: [(когда, планета, аспект, характер, натальная точка)]"""
    points, best = natal_points(c), {}
    for k in range(days * 24 // step_hours):
        moment = start + timedelta(hours=k * step_hours)
        jd = astro.to_jd(moment)
        for p in planets:
            lon = astro.position(jd, p)[0]
            for target, nlon in points.items():
                hit = natal.aspect(lon, nlon, 1.0)
                if hit and hit[2] < best.get((p, hit[0], target), (99,))[0]:
                    best[(p, hit[0], target)] = (hit[2], moment, hit[1])
    return sorted((moment, p, name, target, kind) for (p, name, target), (_, moment, kind) in best.items())


def line(item, fmt):
    moment, p, name, target, kind = item
    return (f"• {moment.strftime(fmt)} {p}, {name} (натал: {target}): приносит {BRINGS[p]} в сфере "
            f"{TARGETS[target]}; {ADVICE[kind]}.")


def day_info(c, day: datetime):
    jd = astro.to_jd(day.replace(hour=12))
    moon = astro.position(jd, "Луна")[0]
    phase = natal.moon_days(day.replace(hour=12), "Europe/Moscow", 1)[0]["phase"]
    return natal.sign(moon), astro.house_of(moon, cusps_of(c)), phase


def header(c, title, start, end=None):
    period = start.strftime("%d.%m.%Y") + (f" — {end:%d.%m.%Y}" if end else "")
    note = "" if c["known"] else "\nВремя рождения неизвестно: дома считаются от знака Солнца."
    return f"{title}\n{period}, время московское{note}"


def midnight(now):
    return (now or datetime.now(MSK)).astimezone(MSK).replace(hour=0, minute=0, second=0, microsecond=0)


def one_day(c, now=None):
    start = midnight(now)
    sg, h, phase = day_info(c, start)
    text = (f"🌙 Луна {T.IN[sg]}, {phase}, в вашем {h}-м доме\nТема дня: {HOUSES[h][0]}.\n"
            f"Стоит {HOUSES[h][1]}.\nНастрой дня: {T.SIGNS[sg][0]}.\n"
            f"Сильная сторона: {T.SIGNS[sg][1]}. Риск: {T.SIGNS[sg][2]}.")
    found = transits(c, start, 1, natal.PLANETS[:5], 1)
    events = "\n".join(line(x, "%H:%M") for x in found) or "Точных аспектов сегодня нет: ровный день для текущих дел."
    return [header(c, "☀️ Прогноз на день", start), text, "⏰ Моменты дня\n" + events, NOTE]


def one_week(c, now=None):
    start = midnight(now)
    runs = []  # соседние дни с одной темой объединяем
    for i in range(7):
        day = start + timedelta(days=i)
        _, h, phase = day_info(c, day)
        mark = f" ({phase} {day:%d.%m})" if phase in ("новолуние", "полнолуние") else ""
        if runs and runs[-1][0] == h:
            runs[-1][2], runs[-1][3] = day, runs[-1][3] + mark
        else:
            runs.append([h, day, day, mark])
    days = []
    for h, a, b, mark in runs:
        label = f"{WEEKDAYS[a.weekday()]} {a:%d.%m}"
        if a != b:
            label += f" – {WEEKDAYS[b.weekday()]} {b:%d.%m}"
        days.append(f"{label}{mark}: {HOUSES[h][0]}. Стоит {HOUSES[h][1]}.")
    found = transits(c, start, 7, ["Солнце", "Меркурий", "Венера", "Марс"], 3)
    events = "\n".join(line(x, "%d.%m") for x in found) or "Крупных аспектов на этой неделе нет."
    return [header(c, "📆 Прогноз на неделю", start, start + timedelta(days=6)),
            "По дням\n\n" + "\n\n".join(days), "⭐ Главные события недели\n" + events, NOTE]


def one_month(c, now=None):
    start = midnight(now)
    cusps = cusps_of(c)
    mid = astro.to_jd(start + timedelta(days=15))
    focus = []
    for p, label in (("Солнце", "🎯 Главный фокус"), ("Венера", "❤️ Отношения и деньги"),
                     ("Марс", "🔥 Энергия"), ("Меркурий", "💬 Дела и переговоры")):
        h = astro.house_of(astro.position(mid, p)[0], cusps)
        focus.append(f"{label}: {HOUSES[h][0]}. Стоит {HOUSES[h][1]}.")
    pages = [header(c, "🗓 Прогноз на месяц", start, start + timedelta(days=29)), "\n\n".join(focus)]
    found = transits(c, start, 30, ["Солнце", "Меркурий", "Венера", "Марс"], 6)
    for n, (first, last) in enumerate(((0, 7), (7, 14), (14, 21), (21, 30)), 1):
        a, b = start + timedelta(days=first), start + timedelta(days=last)
        rows = "\n".join(line(x, "%d.%m") for x in found if a <= x[0] < b) or "Спокойный период для текущих дел."
        pages.append(f"Неделя {n}: {a:%d.%m} — {b - timedelta(days=1):%d.%m}\n{rows}")
    slow = transits(c, start, 30, ["Юпитер", "Сатурн", "Уран", "Нептун", "Плутон"], 24)
    if slow:
        pages.append("🪐 Долгие влияния (ощущаются неделями)\n" + "\n".join(line(x, "%d.%m") for x in slow))
    moon = natal.moon_days(start.replace(hour=12), "Europe/Moscow", 30)
    pages.append("🌙 " + "\n🌙 ".join(
        f"{p.capitalize()}: " + (", ".join(d["date"].strftime("%d.%m") for d in moon if d["phase"] == p) or "—")
        for p in ("новолуние", "полнолуние")))
    return pages + [NOTE]
