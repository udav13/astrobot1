"""Совместимость двух людей по полу, ФИО и дате рождения.

Баллы условные: нумерология (числа имени и даты) и знаки Солнца, Венеры, Марса.
Веса сфер заданы в SPHERES, их можно менять.
"""
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime

import astro
import compat_texts as T

RU = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
EN = "abcdefghijklmnopqrstuvwxyz"


@dataclass
class Person:
    gender: str  # "м" или "ж"
    name: str
    date: datetime


def reduce(n: int) -> int:
    return (n - 1) % 9 + 1


def name_number(name: str) -> int:
    total = sum(abc.index(ch) % 9 + 1 for ch in name.lower() for abc in (RU, EN) if ch in abc)
    return reduce(total)


def profile(p: Person) -> dict:
    jd = astro.to_jd(p.date.replace(hour=12, tzinfo=astro.timezone.utc))
    signs = {k: int(astro.position(jd, k)[0] // 30) for k in ("Солнце", "Венера", "Марс")}
    return {"path": reduce(sum(map(int, p.date.strftime("%d%m%Y")))),
            "name": name_number(p.name), **signs}


def by_signs(a: int, b: int) -> float:
    distance = min((a - b) % 12, (b - a) % 12)
    return [0.6, -0.2, 0.5, -0.7, 1.0, -0.4, 0.2][distance]


def by_numbers(a: int, b: int) -> float:
    if a == b:
        return 0.7
    for group in ({1, 5, 7}, {2, 4, 8}, {3, 6, 9}):
        if a in group and b in group:
            return 1.0
    return 0.1 if a % 2 == b % 2 else -0.5


def factors(p1: Person, p2: Person) -> dict:
    a, b = profile(p1), profile(p2)
    cross1 = by_signs(a["Венера"], b["Марс"])
    cross2 = by_signs(b["Венера"], a["Марс"])
    if {p1.gender, p2.gender} == {"м", "ж"}:  # в паре м+ж важнее Венера женщины и Марс мужчины
        main, other = (cross1, cross2) if p1.gender == "ж" else (cross2, cross1)
        attraction = 0.7 * main + 0.3 * other
    else:
        attraction = (cross1 + cross2) / 2
    return {"sun": by_signs(a["Солнце"], b["Солнце"]), "venus": by_signs(a["Венера"], b["Венера"]),
            "mars": by_signs(a["Марс"], b["Марс"]), "attraction": attraction,
            "path": by_numbers(a["path"], b["path"]), "name": by_numbers(a["name"], b["name"])}


# название и веса факторов; тексты лежат в compat_texts.py в том же порядке
SPHERES = [
    ("❤️ Любовь и притяжение", {"attraction": 5, "venus": 3, "sun": 2}),
    ("💍 Отношения и брак", {"sun": 3, "venus": 3, "path": 3, "name": 1}),
    ("🏠 Совместный быт", {"sun": 3, "path": 4, "name": 3}),
    ("🤝 Постоянство в паре", {"venus": 4, "path": 4, "sun": 2}),
    ("💼 Работа", {"path": 4, "mars": 3, "sun": 3}),
    ("💰 Деловое партнёрство", {"path": 5, "name": 3, "mars": 2}),
    ("🫂 Дружба", {"sun": 4, "name": 4, "venus": 2}),
    # ниже чем выше процент, тем больше трения
    ("⚔️ Риск вражды", {"sun": 4, "mars": 3, "name": 3}),
    ("🏆 Соперничество", {"mars": 6, "path": 4}),
]
FRICTION_FROM = 7


def scores(p1: Person, p2: Person) -> list[tuple[str, int]]:
    f = factors(p1, p2)
    result = []
    for i, (title, weights) in enumerate(SPHERES):
        value = sum(f[k] * w for k, w in weights.items()) / sum(weights.values())
        sign = -1 if i >= FRICTION_FROM else 1
        result.append((title, max(10, min(95, round(50 + sign * 40 * value)))))
    return result


def first_name(p: Person) -> str:
    words = p.name.split()  # ожидаем «Фамилия Имя Отчество»
    return words[1] if len(words) > 1 else words[0]


def template_report(p1: Person, p2: Person) -> list[str]:
    f = factors(p1, p2)
    names = [first_name(p1), first_name(p2)]
    if names[0] == names[1]:
        names = [f"{names[0]} (первый)", f"{names[1]} (второй)"]
    profiles = [profile(p1), profile(p2)]
    elements = [pr["Солнце"] % 4 for pr in profiles]

    intro = ["👥 Кто в паре"]
    for p, pr, el in zip((p1, p2), profiles, elements):
        intro.append(f"{p.name}: {astro.SIGNS[pr['Солнце']]}, стихия {T.ELEMENTS[el]}. "
                     f"Число пути {pr['path']}, {T.PORTRAIT[pr['path']]}.")
    pages = ["\n\n".join(intro)]

    for i, ((title, pct), (_, weights)) in enumerate(zip(scores(p1, p2), SPHERES)):
        text = T.SPHERES[i]
        friction = i >= FRICTION_FROM
        how, plus, minus = text["high" if pct >= 67 else "mid" if pct >= 45 else "low"]
        best = max(weights, key=lambda k: f[k])
        worst = min(weights, key=lambda k: f[k])
        pluses = [plus] + ([T.PLUS[best].capitalize() + "."] if f[best] >= 0.5 else [])
        minuses = [minus] + ([T.MINUS[worst].capitalize() + "."] if f[worst] < 0.2 else [])
        second = text["tips"][elements[1]] if elements[0] != elements[1] else text["second"]
        note = " (чем выше, тем больше трения)" if friction else ""
        pages.append(f"{title}: {pct}%{note}\n\n{how}\n\n"
                     "➕ Плюсы\n" + "\n".join(f"• {x}" for x in pluses) + "\n\n"
                     "➖ Минусы\n" + "\n".join(f"• {x}" for x in minuses) + "\n\n"
                     f"👉 {names[0]}: {text['tips'][elements[0]]}.\n"
                     f"👉 {names[1]}: {second}.")
    return pages


DISCLAIMER = "Расчёт для развлечения: проценты условные и не определяют, как сложатся отношения."
SYSTEM = """Ты пишешь на русском подробный разбор совместимости двух людей (астрология и нумерология).
Используй только переданные данные и проценты, не меняй их. У вражды и соперничества высокий процент означает больше трения.
По каждой сфере: как она будет складываться, плюсы, минусы, отдельный совет первому и второму.
Не утверждай, что кто-то изменит или предаст, не советуй расставаться. Называй людей «первый» и «второй» с учётом пола.
Обычный текст без markdown."""


async def report(p1: Person, p2: Person) -> list[str]:
    """Список сообщений для отправки."""
    pages = None
    if os.getenv("ANTHROPIC_API_KEY"):
        try:
            from anthropic import AsyncAnthropic
            # имена и даты в API не отправляются
            people = [{"пол": p.gender, "знак": astro.SIGNS[pr["Солнце"]], "число пути": pr["path"]}
                      for p, pr in ((p, profile(p)) for p in (p1, p2))]
            payload = json.dumps({"первый и второй": people, "сферы": scores(p1, p2)}, ensure_ascii=False)
            async with AsyncAnthropic() as client:
                async with client.messages.stream(
                    model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-6"), max_tokens=16000,
                    system=SYSTEM, messages=[{"role": "user", "content": payload}]) as stream:
                    msg = await stream.get_final_message()
            answer = "".join(b.text for b in msg.content if b.type == "text")
            if msg.stop_reason == "end_turn" and answer:
                pages = [answer]
        except Exception:
            logging.exception("Claude API недоступен, отдаю шаблонный разбор")
    pages = pages or template_report(p1, p2)
    return [f"💞 Совместимость: {p1.name} и {p2.name}", *pages, DISCLAIMER]
