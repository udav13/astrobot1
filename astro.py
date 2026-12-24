"""Расчёт соляра и помесячных транзитов (Swiss Ephemeris, режим Moshier)."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import swisseph as swe

FLAGS = swe.FLG_MOSEPH | swe.FLG_SPEED
SIGNS = ["Овен", "Телец", "Близнецы", "Рак", "Лев", "Дева", "Весы",
         "Скорпион", "Стрелец", "Козерог", "Водолей", "Рыбы"]
PLANETS = {"Солнце": swe.SUN, "Луна": swe.MOON, "Меркурий": swe.MERCURY,
           "Венера": swe.VENUS, "Марс": swe.MARS, "Юпитер": swe.JUPITER,
           "Сатурн": swe.SATURN, "Уран": swe.URANUS, "Нептун": swe.NEPTUNE,
           "Плутон": swe.PLUTO}
ASPECTS = {0: "соединение", 60: "секстиль", 90: "квадрат", 120: "трин", 180: "оппозиция"}
# порядок = значимость при отборе аспектов
TRANSITERS = ["Плутон", "Нептун", "Уран", "Сатурн", "Юпитер", "Марс"]


def to_jd(dt: datetime) -> float:
    u = dt.astimezone(timezone.utc)
    return swe.julday(u.year, u.month, u.day, u.hour + u.minute / 60 + u.second / 3600)


def from_jd(jd: float) -> datetime:
    y, m, d, h = swe.revjul(jd)
    return datetime(y, m, d, tzinfo=timezone.utc) + timedelta(hours=h)


def position(jd: float, name: str) -> tuple[float, float]:
    """(долгота, скорость в градусах/сутки)"""
    xx = swe.calc_ut(jd, PLANETS[name], FLAGS)[0]
    return xx[0], xx[3]


def sign_of(lon: float) -> str:
    return f"{SIGNS[int(lon // 30) % 12]} {int(lon % 30)}°"


def houses(jd: float, lat: float, lon: float):
    try:
        cusps, ascmc = swe.houses(jd, lat, lon, b"P")
    except swe.Error:  # за полярным кругом Плацидус не работает
        cusps, ascmc = swe.houses(jd, lat, lon, b"W")
    return list(cusps)[-12:], ascmc[0], ascmc[1]  # pysweph добавляет ноль в начало


def house_of(lon: float, cusps: list[float]) -> int:
    for i in range(12):
        width = (cusps[(i + 1) % 12] - cusps[i]) % 360
        if (lon - cusps[i]) % 360 < width:
            return i + 1
    return 12


def sun_crossing(target: float, jd_start: float) -> float:
    return swe.solcross_ut(target % 360, jd_start, swe.FLG_MOSEPH)


@dataclass
class Birth:
    date: datetime          # локальные дата и время (naive)
    lat: float
    lon: float
    tz: str
    time_known: bool = True


def solar_return(birth: Birth, year: int) -> float:
    local = birth.date.replace(tzinfo=ZoneInfo(birth.tz))
    natal_sun = position(to_jd(local), "Солнце")[0]
    day = min(birth.date.day, 28) if birth.date.month == 2 else birth.date.day
    start = datetime(year, birth.date.month, day, tzinfo=timezone.utc) - timedelta(days=5)
    return sun_crossing(natal_sun, to_jd(start))


def build(birth: Birth, year: int, city_lat: float, city_lon: float, city_tz: str) -> dict:
    local = birth.date.replace(tzinfo=ZoneInfo(birth.tz))
    natal_jd = to_jd(local)
    natal = {p: position(natal_jd, p)[0] for p in PLANETS}
    ret_jd = solar_return(birth, year)
    solar = {p: position(ret_jd, p)[0] for p in PLANETS}
    known = birth.time_known

    if known:
        cusps, asc, mc = houses(ret_jd, city_lat, city_lon)
        n_cusps, n_asc, n_mc = houses(natal_jd, birth.lat, birth.lon)
    else:  # без времени: целознаковые дома от натального Солнца
        first = 30 * int(natal["Солнце"] // 30)
        cusps = [(first + 30 * i) % 360 for i in range(12)]

    targets = {"натальное Солнце": natal["Солнце"], "натальный Меркурий": natal["Меркурий"],
               "натальная Венера": natal["Венера"], "натальный Марс": natal["Марс"]}
    if known:
        targets |= {"натальная Луна": natal["Луна"], "натальный Асцендент": n_asc,
                    "натальная MC": n_mc, "Асцендент соляра": asc,
                    "MC соляра": mc, "Луна соляра": solar["Луна"]}

    tz = ZoneInfo(city_tz)
    starts, jd = [ret_jd], ret_jd
    for k in range(1, 13):
        jd = sun_crossing(natal["Солнце"] + 30 * k, jd + 20)
        starts.append(jd)

    months = []
    for i in range(12):
        a, b = starts[i], starts[i + 1]
        mid = (a + b) / 2
        best: dict[tuple, tuple[float, float]] = {}
        retro = False
        d = a
        while d < b:
            retro |= position(d, "Меркурий")[1] < 0
            for tp in TRANSITERS:
                tlon = position(d, tp)[0]
                for tname, nlon in targets.items():
                    sep = abs((tlon - nlon + 180) % 360 - 180)
                    for angle in ASPECTS:
                        orb = abs(sep - angle)
                        if orb <= 1.0 and orb < best.get((tp, angle, tname), (9, 0))[0]:
                            best[(tp, angle, tname)] = (orb, d)
            d += 1
        ranked = sorted(best.items(), key=lambda kv: (TRANSITERS.index(kv[0][0]), kv[1][0]))
        months.append({
            "from": from_jd(a).astimezone(tz), "to": from_jd(b).astimezone(tz),
            "houses": {p: house_of(position(mid, p)[0], cusps)
                       for p in ["Солнце", "Меркурий", "Венера", "Марс"]},
            "mercury_retro": retro,
            "aspects": [{"planet": k[0], "aspect": ASPECTS[k[1]], "target": k[2],
                         "date": from_jd(v[1]).astimezone(tz)} for k, v in ranked[:5]],
        })

    result = {
        "year": year, "time_known": known,
        "moment": from_jd(ret_jd).astimezone(tz), "moment_jd": ret_jd,
        "planets": {p: {"sign": sign_of(v), "house": house_of(v, cusps)}
                    for p, v in solar.items() if known or p != "Луна"},
        "months": months,
    }
    if known:
        result |= {"asc": sign_of(asc), "mc": sign_of(mc),
                   "asc_in_natal_house": house_of(asc, n_cusps)}
    return result
