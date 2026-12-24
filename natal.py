"""Натальные расчёты: карта, аспекты, синастрия, композит, Дэвисон, прогрессии, Луна, матрица."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import swisseph as swe

import astro

EPHE = str(Path(__file__).with_name("ephe"))
PLANETS = list(astro.PLANETS)
# угол: (название, орбис, характер)
ASPECTS = {0: ("соединение", 8, "join"), 60: ("секстиль", 5, "easy"), 90: ("квадрат", 7, "hard"),
           120: ("трин", 7, "easy"), 180: ("оппозиция", 8, "hard")}


def chiron(jd: float):
    swe.set_ephe_path(EPHE)  # путь свой у каждого потока, а расчёт идёт в отдельном
    try:
        xx = swe.calc_ut(jd, swe.CHIRON, swe.FLG_SWIEPH | swe.FLG_SPEED)[0]
        return xx[0], xx[3]
    except swe.Error:  # нет файла ephe/seas_18.se1
        return None


def positions(jd: float) -> dict:
    """{имя: (долгота, скорость)}"""
    result = {p: astro.position(jd, p) for p in PLANETS}
    node = swe.calc_ut(jd, swe.MEAN_NODE, astro.FLAGS)[0]
    result["Северный узел"] = (node[0], node[3])
    if (c := chiron(jd)) is not None:
        result["Хирон"] = c
    return result


def chart_at(jd: float, lat: float, lon: float, time_known: bool = True) -> dict:
    pos = positions(jd)
    chart = {"jd": jd, "lon": {k: v[0] for k, v in pos.items()},
             "retro": [k for k, v in pos.items() if v[1] < 0 and k != "Северный узел"],
             "known": time_known, "cusps": None, "asc": None, "mc": None,
             "moon_uncertain": False}
    if time_known:
        chart["cusps"], chart["asc"], chart["mc"] = astro.houses(jd, lat, lon)
    else:
        a, b = astro.position(jd - 0.5, "Луна")[0], astro.position(jd + 0.5, "Луна")[0]
        chart["moon_uncertain"] = int(a // 30) != int(b // 30)
    return chart


def chart(birth: astro.Birth) -> dict:
    jd = astro.to_jd(birth.date.replace(tzinfo=ZoneInfo(birth.tz)))
    return chart_at(jd, birth.lat, birth.lon, birth.time_known)


def sign(lon: float) -> int:
    return int(lon % 360 // 30)


def house(c: dict, lon: float):
    return astro.house_of(lon, c["cusps"]) if c["cusps"] else None


def aspect(a: float, b: float, max_orb: float = 99):
    sep = abs((a - b + 180) % 360 - 180)
    for angle, (name, orb, kind) in ASPECTS.items():
        if abs(sep - angle) <= min(orb, max_orb):
            return name, kind, abs(sep - angle)
    return None


def aspects(a: dict, b: dict | None = None, names=PLANETS) -> list[tuple]:
    """Аспекты внутри карты a или между картами a и b, от самых точных."""
    found = []
    for i, p in enumerate(names):
        for q in (names if b else names[i + 1:]):
            hit = aspect(a["lon"][p], (b or a)["lon"][q])
            if hit:
                found.append((p, q, *hit))
    if not a["known"] or (b and not b["known"]):  # Луна без времени неточна
        found = [f for f in found if "Луна" not in f[:2]]
    return sorted(found, key=lambda f: f[4])


def midpoint(a: float, b: float) -> float:
    return (a + ((b - a + 180) % 360 - 180) / 2) % 360


def composite(a: dict, b: dict) -> dict:
    return {"lon": {k: midpoint(a["lon"][k], b["lon"][k]) for k in PLANETS}, "known": a["known"] and b["known"]}


def davison(a: dict, b: dict, p1: astro.Birth, p2: astro.Birth) -> dict:
    lon = (midpoint(p1.lon % 360, p2.lon % 360) + 180) % 360 - 180
    return chart_at((a["jd"] + b["jd"]) / 2, (p1.lat + p2.lat) / 2, lon, a["known"] and b["known"])


def progressed(c: dict, on: datetime) -> dict:
    """Вторичные прогрессии: один день после рождения = один год жизни."""
    age = (astro.to_jd(on) - c["jd"]) / 365.2422
    return {p: astro.position(c["jd"] + age, p) for p in ("Венера", "Марс")}


def moon_days(start: datetime, tz: str, days: int = 30) -> list[dict]:
    """Фаза и знак Луны на местный полдень каждого дня."""
    first = start.astimezone(ZoneInfo(tz)).replace(hour=12, minute=0, second=0, microsecond=0)
    result = []
    for i in range(days):
        day = first + timedelta(days=i)
        jd = astro.to_jd(day)
        moon = astro.position(jd, "Луна")[0]
        angle = (moon - astro.position(jd, "Солнце")[0]) % 360
        # новолуние и полнолуние: дни, когда Луна в пределах половины суточного хода
        if angle < 6.1 or angle > 353.9:
            phase = "новолуние"
        elif abs(angle - 180) < 6.1:
            phase = "полнолуние"
        else:
            phase = "растущая" if angle < 180 else "убывающая"
        result.append({"date": day, "sign": sign(moon), "phase": phase})
    return result


def arcana(n: int) -> int:
    while n > 22:
        n = sum(map(int, str(n)))
    return n


def matrix(date: datetime) -> dict:
    a, b = arcana(date.day), arcana(date.month)
    c = arcana(sum(map(int, str(date.year))))
    d = arcana(a + b + c)
    e = arcana(a + b + c + d)
    f, g, h, i = arcana(a + b), arcana(b + c), arcana(c + d), arcana(d + a)
    sky, earth = arcana(b + d), arcana(a + c)
    father, mother = arcana(f + h), arcana(g + i)
    personal, social = arcana(sky + earth), arcana(father + mother)
    return {"A": a, "B": b, "C": c, "D": d, "E": e, "F": f, "G": g, "H": h, "I": i,
            "money": arcana(d + e), "personal": personal, "social": social,
            "spiritual": arcana(personal + social)}
