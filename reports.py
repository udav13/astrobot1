"""Сборка отчётов. Каждая функция возвращает список сообщений."""
from collections import Counter
from datetime import datetime, timezone

import astro
import natal
import reports_texts as T
from texts import HOUSES

SIGN = astro.SIGNS
NOTE = "Это материал для самопознания и развлечения, а не предсказание и не заключение специалиста."
HEALTH_NOTE = ("Важно: астрология не определяет здоровье. При жалобах обращайтесь к врачу; "
               "лечение, процедуры и лекарства по Луне не планируют.")


def place(c, name):
    lon = c["lon"][name]
    h = natal.house(c, lon)
    return f"{T.IN[natal.sign(lon)]}" + (f", {h}-й дом" if h else "")


def theme(c, lon):
    h = natal.house(c, lon)
    return f" Сфера, где это заметнее всего: {HOUSES[h][0]}." if h else ""


def unknown_note(c):
    if c["known"]:
        return ""
    moon = " Луна в этот день меняла знак, поэтому её описание может быть неточным." if c["moon_uncertain"] else ""
    return "Время рождения неизвестно: без Асцендента, MC и домов." + moon


def core(c):
    sun, moon = T.SIGNS[natal.sign(c["lon"]["Солнце"])], T.SIGNS[natal.sign(c["lon"]["Луна"])]
    parts = [f"☀️ Солнце {place(c, 'Солнце')}\nВоля и «я»: проявляетесь {sun[0]}. "
             f"Сила: {sun[1]}. Тень: {sun[2]}." + theme(c, c["lon"]["Солнце"]),
             f"🌙 Луна {place(c, 'Луна')}\nЭмоции и потребности: вам нужны {moon[3]}. "
             f"Переживаете {moon[0]}. В стрессе возможны {moon[2]}." + theme(c, c["lon"]["Луна"])]
    if c["known"]:
        asc = T.SIGNS[natal.sign(c["asc"])]
        parts.append(f"🎭 Асцендент {T.IN[natal.sign(c['asc'])]}\nМаска и способ входить в мир: производите впечатление "
                     f"{asc[4]}. Новое начинаете {asc[0]}.")
    return "\n\n".join(parts)


def balance(c):
    lons = [c["lon"][p] for p in natal.PLANETS] + ([c["asc"]] if c["known"] else [])
    elements, modes = Counter(natal.sign(x) % 4 for x in lons), Counter(natal.sign(x) % 3 for x in lons)
    out = ["🔥 Стихии: " + ", ".join(f"{T.ELEMENTS[i]} {elements[i]}" for i in range(4))]
    top = max(range(4), key=lambda i: elements[i])
    low = min(range(4), key=lambda i: elements[i])
    out.append(f"Преобладает {T.ELEMENTS[top]}: {T.ELEMENT_HIGH[top]}.")
    if elements[low] <= 1:
        out.append(f"Мало стихии «{T.ELEMENTS[low]}»: {T.ELEMENT_LOW[low]}.")
    out.append("\n♻️ Кресты: " + ", ".join(f"{T.MODES[i]} {modes[i]}" for i in range(3)))
    top = max(range(3), key=lambda i: modes[i])
    low = min(range(3), key=lambda i: modes[i])
    out.append(f"Преобладает {T.MODES[top]}: {T.MODE_HIGH[top]}.")
    if modes[low] <= 2:
        out.append(f"Слабее представлена {T.MODES[low]}: {T.MODE_LOW[low]}.")
    return "\n".join(out), elements


def aspect_line(p, q, name, kind):
    special = T.SPECIAL.get((p, q)) or T.SPECIAL.get((q, p))
    if special:
        meaning = special[1] if kind == "hard" else special[0]
    else:
        meaning = f"качества «{T.FUNCTION[p]}» и «{T.FUNCTION[q]}» {T.ASPECT_TEXT[kind]}"
    return f"• {p} и {q}, {name}: {meaning}."


def portrait(c):
    pages = ["🧠 Психологический портрет\n" + unknown_note(c), core(c), balance(c)[0]]
    if c["known"]:
        filled = Counter(natal.house(c, c["lon"][p]) for p in natal.PLANETS)
        lines = ["🏠 Где вы проявляетесь сильнее всего"]
        for h, n in filled.most_common(3):
            who = ", ".join(p for p in natal.PLANETS if natal.house(c, c["lon"][p]) == h)
            lines.append(f"• {h}-й дом ({who}): {HOUSES[h][0]}. Вам полезно {HOUSES[h][1]}.")
        pages.append("\n".join(lines))
    found = natal.aspects(c)
    for title, kinds in (("✨ Таланты", ("easy", "join")), ("⚡ Внутренние конфликты и точки роста", ("hard",))):
        rows = [aspect_line(*f[:4]) for f in found if f[3] in kinds][:5]
        pages.append(title + "\n" + ("\n".join(rows) or "Ярко выраженных аспектов этого типа нет."))
    return pages + [NOTE]


def karma(c):
    north = c["lon"]["Северный узел"]
    south = (north + 180) % 360
    n, s = natal.sign(north), natal.sign(south)
    house_n = natal.house(c, north)
    text = (f"☊ Северный узел (Раху) {T.IN[n]}" + (f", {house_n}-й дом" if house_n else "")
            + f"\nЗадача роста: {T.NODE[n]}." + theme(c, north)
            + f"\n\n☋ Южный узел (Кету) {T.IN[s]}\nЗона комфорта: вы уже умеете действовать {T.SIGNS[s][0]}, "
              f"сильная сторона здесь {T.SIGNS[s][1]}. Если застрять в этом, проявляются {T.SIGNS[s][2]}."
            + "\n\nКак идти дальше: опирайтесь на привычное умение, но каждую неделю делайте один шаг в сторону задачи роста.")
    retro = [f"• {p}: {T.RETRO[p]}." for p in c["retro"] if p in T.RETRO]
    pages = ["🔮 Кармические и эволюционные темы\n" + unknown_note(c), text,
             "↩️ Ретроградные планеты: внутренние сценарии\n"
             + ("\n".join(retro) or "Ретроградных планет нет: переживания легче выходят наружу.")]
    if "Хирон" in c["lon"]:
        sg = natal.sign(c["lon"]["Хирон"])
        pages.append(f"🩹 Хирон {place(c, 'Хирон')}\nУязвимое место: {T.CHIRON[sg]}." + theme(c, c["lon"]["Хирон"])
                     + "\nИсцеление: замечать это без самоосуждения. Пережитое помогает понимать тех, кому сейчас так же.")
    else:
        pages.append("🩹 Хирон не рассчитан: в папке бота нет файла ephe/seas_18.se1.")
    sat = natal.sign(c["lon"]["Сатурн"])
    pages.append(f"🪐 Сатурн {place(c, 'Сатурн')}\nУрок взросления: {T.SATURN[sat]}." + theme(c, c["lon"]["Сатурн"])
                 + "\nОсобенно заметным это обычно считают около 29 и 58 лет, когда Сатурн возвращается на своё место.")
    return pages + [NOTE]


def house_block(c, number, title):
    cusp = c["cusps"][number - 1]
    inside = [p for p in natal.PLANETS if natal.house(c, c["lon"][p]) == number]
    s = natal.sign(cusp)
    who = "Планеты здесь: " + ", ".join(f"{p} ({T.FUNCTION[p]})" for p in inside) + "." if inside else \
        "Планет здесь нет: тема идёт спокойнее, её стиль задаёт знак."
    return f"{title}\n{number}-й дом начинается {T.IN[s]}: подход {T.SIGNS[s][0]}, сильная сторона: {T.SIGNS[s][1]}.\n{who}"


def money(c):
    pages = ["💼 Карьера и предназначение\n" + unknown_note(c)]
    if c["known"]:
        mc = natal.sign(c["mc"])
        pages.append(f"🏔 MC (Середина неба) {T.IN[mc]}\nКем вы хотите стать в глазах общества: реализуетесь {T.SIGNS[mc][0]}.\n"
                     f"Подходящие сферы: {T.FIELDS[mc]}.\n\n" + house_block(c, 10, "🎯 10-й дом: социальная реализация"))
        pages.append(house_block(c, 6, "🛠 6-й дом: работа и рутина") + "\n\n"
                     + house_block(c, 2, "💰 2-й дом: деньги и самооценка"))
    else:
        sun = natal.sign(c["lon"]["Солнце"])
        pages.append(f"Подходящие сферы по Солнцу {T.IN[sun]}: {T.FIELDS[sun]}.")
    lines = ["⚙️ Стиль работы"]
    for p, verb in T.STYLE.items():
        s = natal.sign(c["lon"][p])
        lines.append(f"• {p} {place(c, p)}: вы {verb} {T.SIGNS[s][0]}. Плюс: {T.SIGNS[s][1]}. Риск: {T.SIGNS[s][2]}.")
    pages.append("\n".join(lines))
    return pages + [NOTE + " Решения о работе и деньгах принимайте по фактам."]


SYN = {"easy": "здесь вам легко вместе", "hard": "здесь трение, нужны договорённости", "join": "сильная связка"}


def love(c1, c2, p1, p2, now=None):
    now = now or datetime.now(timezone.utc)
    pages = ["💕 Отношения: четыре взгляда на пару"]
    personal = ["Солнце", "Луна", "Меркурий", "Венера", "Марс", "Юпитер", "Сатурн"]
    rows = [f"• {a} первого и {b} второго, {name} («{T.FUNCTION[a]}» и «{T.FUNCTION[b]}»): {SYN[kind]}."
            for a, b, name, kind, _ in natal.aspects(c1, c2, personal)[:8]]
    pages.append("1️⃣ Синастрия: как вы действуете друг на друга\n" + ("\n".join(rows) or "Тесных аспектов мало: "
                 "связь строится больше на выборе, чем на автоматическом притяжении."))
    for title, pair in (("2️⃣ Композит: характер пары как целого", natal.composite(c1, c2)),
                        ("3️⃣ Карта Дэвисона: «день рождения» ваших отношений", natal.davison(c1, c2, p1, p2))):
        lines = [title]
        for p, label in (("Солнце", "смысл пары"), ("Луна", "эмоциональный климат"),
                         ("Венера", "нежность и ценности"), ("Марс", "действия и споры")):
            if p == "Луна" and not pair["known"]:
                continue
            s = natal.sign(pair["lon"][p])
            lines.append(f"• {p} {T.IN[s]}, {label}: пара проявляется {T.SIGNS[s][0]}. "
                         f"Сила: {T.SIGNS[s][1]}. Риск: {T.SIGNS[s][2]}.")
        pages.append("\n".join(lines))
    lines = ["4️⃣ Прогрессии Венеры и Марса: как меняется стиль любви"]
    for who, c, other in (("Первый", c1, c2), ("Второй", c2, c1)):
        lines.append(f"\n{who}:")
        previous = None
        for year in range(now.year, now.year + 6):
            prog = natal.progressed(c, now.replace(year=year, day=min(now.day, 28)))
            signs = tuple(natal.sign(prog[p][0]) for p in ("Венера", "Марс"))
            contacts = tuple(f"{p} в аспекте «{hit[0]}» к планете партнёра: {q}"
                             for p in ("Венера", "Марс") for q in ("Солнце", "Венера", "Марс")
                             if (hit := natal.aspect(prog[p][0], other["lon"][q], 1.0)))
            if previous is None or signs != previous[0]:
                lines.append(f"• {year}: любит {T.SIGNS[signs[0]][0]}, добивается своего {T.SIGNS[signs[1]][0]}."
                             + "".join(f"\n  {x}" for x in contacts))
            elif contacts and contacts != previous[1]:
                lines.append(f"• {year}: " + "; ".join(contacts) + ".")
            previous = (signs, contacts)
    lines.append("\nГоды без отдельной строки проходят в том же настроении, что и предыдущий.")
    pages.append("\n".join(lines))
    return pages + [NOTE]


HAIR = "стрижка: растущая Луна для быстрого роста, убывающая, чтобы дольше держалась форма"


def calendar_page(days):
    good = {"✂️ Стрижка для роста волос": lambda d: d["phase"] == "растущая" and d["sign"] in (1, 4, 5),
            "✂️ Стрижка для сохранения формы": lambda d: d["phase"] == "убывающая" and d["sign"] in (1, 4, 9),
            "🌱 Посадки (зелень, плоды)": lambda d: d["phase"] == "растущая" and d["sign"] in (1, 3, 7, 11),
            "🥕 Посадки (корнеплоды)": lambda d: d["phase"] == "убывающая" and d["sign"] in (1, 7, 9),
            "💆 Уход и косметика": lambda d: d["phase"] == "убывающая" and d["sign"] in (1, 5, 6, 9)}
    lines = ["🗓 Лунный календарь на 30 дней (по фазе и знаку Луны, традиционные правила)"]
    for title, rule in good.items():
        dates = ", ".join(d["date"].strftime("%d.%m") for d in days if rule(d))
        lines.append(f"{title}: {dates or 'подходящих дней нет'}")
    for phase in ("новолуние", "полнолуние"):
        dates = ", ".join(d["date"].strftime("%d.%m") for d in days if d["phase"] == phase)
        lines.append(f"Без важных процедур и посадок, {phase}: {dates or '—'}")
    today = days[0]
    lines.append(f"Сегодня: Луна {T.IN[today['sign']]}, {today['phase']}.")
    return "\n".join(lines)


def health(c, tz, now=None):
    virgo = [p for p in natal.PLANETS if natal.sign(c["lon"][p]) == 5]
    pages = ["🌿 Здоровье и быт\n" + HEALTH_NOTE + "\n" + unknown_note(c)]
    text = []
    if c["known"]:
        s = natal.sign(c["cusps"][5])
        text.append(house_block(c, 6, "🩺 6-й дом: режим") + f"\nТрадиционно обращают внимание: {T.BODY[s]}.")
    text.append("♍ Тема Девы: " + (f"в Деве {', '.join(virgo)}, вам особенно помогают порядок и понятный режим." if virgo
                                   else "планет в Деве нет, режим лучше строить простым и гибким."))
    sun = natal.sign(c["lon"]["Солнце"])
    text.append(f"☀️ По солнечному знаку: {T.BODY[sun]}.")
    pages.append("\n\n".join(text))
    moon = natal.sign(c["lon"]["Луна"])
    pages.append(f"🌙 Ваша Луна {place(c, 'Луна')}\nЭмоциональный фон: спокойнее, когда есть {T.SIGNS[moon][3]}.\n"
                 f"Сон: за час до сна отложите споры и экран, дайте себе спокойно завершить день.\n"
                 "Пищеварение и настроение: ешьте регулярно и замечайте, как стресс влияет на аппетит.")
    pages.append(calendar_page(natal.moon_days(now or datetime.now(timezone.utc), tz)))
    return pages


def arc(n):
    name, plus, minus = T.ARCANA[n]
    return f"{n} {name}. В плюсе: {plus}. В минусе: {minus}."


def matrix(date):
    m = natal.matrix(date)
    block = lambda title, rows: title + "\n" + "\n".join(f"• {label}: {arc(m[k])}" for label, k in rows)
    return ["🔢 Матрица судьбы по дате " + date.strftime("%d.%m.%Y") + "\nШколы считают некоторые позиции по-разному.",
            block("👤 Личность", [("Портрет, первое впечатление", "A"), ("Таланты свыше", "B"), ("Зона комфорта", "E")]),
            block("💰 Деньги и жизненный урок", [("Материальная энергия", "C"), ("Урок прошлого", "D"),
                                              ("Денежный канал", "money")]),
            block("🌳 Род", [("Таланты по линии отца", "F"), ("Таланты по линии матери", "G"),
                             ("Задача по линии отца", "H"), ("Задача по линии матери", "I")]),
            block("🎯 Предназначение", [("Личное, примерно до 40 лет", "personal"), ("Социальное, 40–60 лет", "social"),
                                        ("Духовное, после 60", "spiritual")]),
            NOTE]


def talent(c, date):
    m = natal.matrix(date)
    sun, north = natal.sign(c["lon"]["Солнце"]), natal.sign(c["lon"]["Северный узел"])
    _, elements = balance(c)
    top = max(range(4), key=lambda i: elements[i])
    pages = ["🌟 Кто я и в чём мой талант\n" + unknown_note(c), core(c)]
    gifts = [aspect_line(*f[:4]) for f in natal.aspects(c) if f[3] in ("easy", "join")][:3]
    pages.append(f"🎁 Природные дары\n• Сила знака: {T.SIGNS[sun][1]}.\n• Преобладающая стихия «{T.ELEMENTS[top]}»: "
                 f"{T.ELEMENT_HIGH[top]}.\n" + "\n".join(gifts))
    pages.append(f"🧭 Куда расти\n• Северный узел {T.IN[north]}: {T.NODE[north]}.\n"
                 f"• Матрица, таланты свыше: {arc(m['B'])}\n• Матрица, личное предназначение: {arc(m['personal'])}")
    where = natal.sign(c["mc"]) if c["known"] else sun
    pages.append(f"✅ Итого\nВаши таланты: {T.SIGNS[sun][1]}; {T.ARCANA[m['B']][1]}.\n"
                 f"Где применить: {T.FIELDS[where]}.\nПервый шаг на этой неделе: выберите одно маленькое дело, "
                 f"где можно {T.NODE[north]}.")
    return pages + [NOTE]
