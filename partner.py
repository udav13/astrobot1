"""Идеальный партнёр: портрет по карте пользователя и лучшие даты рождения в заданном возрасте."""
import asyncio
import logging
from collections import Counter
from datetime import date, datetime, timedelta

from aiogram import F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardRemove

import astro
import compat
import limits
import natal
import reports_texts as T
import stats

LABEL = "🔍 Идеальный партнёр"
WEIGHTS = {"attraction": 30, "moon": 25, "sun": 20, "path": 15, "house7": 10}
SLOW = ("attraction", "sun", "house7")  # меняются неделями: по ним находим периоды
MONTHS_PERIODS = 8


def path_number(d) -> int:
    return compat.reduce(sum(map(int, d.strftime("%d%m%Y"))))


def years_ago(day: date, years: int) -> date:
    return date(day.year - years, day.month, min(day.day, 28))


def average(factors: dict, keys) -> float:
    keys = [k for k in keys if k in factors]
    return sum(factors[k] * WEIGHTS[k] for k in keys) / sum(WEIGHTS[k] for k in keys)


def percent(value: float) -> int:
    return max(10, min(95, round(50 + 40 * value)))


def candidate_factors(me: dict, my_gender: str, gender: str, day: date) -> dict:
    jd = astro.to_jd(datetime(day.year, day.month, day.day, 12, tzinfo=astro.timezone.utc))
    sign = {p: natal.sign(astro.position(jd, p)[0]) for p in ("Солнце", "Луна", "Венера", "Марс")}
    mine = {p: natal.sign(me["lon"][p]) for p in ("Солнце", "Луна", "Венера", "Марс")}
    my_venus = compat.by_signs(mine["Венера"], sign["Марс"])
    my_mars = compat.by_signs(sign["Венера"], mine["Марс"])
    if {my_gender, gender} == {"м", "ж"}:  # как в /dvoe: важнее Венера женщины и Марс мужчины
        main, other = (my_venus, my_mars) if my_gender == "ж" else (my_mars, my_venus)
        attraction = 0.7 * main + 0.3 * other
    else:
        attraction = (my_venus + my_mars) / 2
    factors = {"attraction": attraction, "sun": compat.by_signs(mine["Солнце"], sign["Солнце"]),
               "path": compat.by_numbers(me["path"], path_number(day))}
    if me["known"] or not me["moon_uncertain"]:
        factors["moon"] = compat.by_signs(mine["Луна"], sign["Луна"])
    if me["known"]:
        desc = natal.sign(me["cusps"][6])
        if sign["Солнце"] == desc:
            factors["house7"] = 1.0
        elif desc in (sign["Венера"], sign["Луна"]):
            factors["house7"] = 0.6
        else:
            factors["house7"] = compat.by_signs(desc, sign["Солнце"])
    return factors


def search(me: dict, my_gender: str, gender: str, age_from: int, age_to: int, today: date | None = None):
    """Лучшие периоды рождения: [(процент, начало, конец, [(дата, процент)], знак Солнца)]"""
    today = today or date.today()
    day, last = years_ago(today, age_to + 1) + timedelta(days=1), years_ago(today, age_from)
    days = []
    while day <= last:
        f = candidate_factors(me, my_gender, gender, day)
        sun = natal.sign(astro.position(astro.to_jd(datetime(day.year, day.month, day.day, 12,
                                                             tzinfo=astro.timezone.utc)), "Солнце")[0])
        days.append((day, average(f, SLOW), average(f, WEIGHTS), sun))
        day += timedelta(days=1)
    # берём верхние по медленным факторам дни и склеиваем соседние в периоды
    threshold = sorted(d[1] for d in days)[int(len(days) * 0.9)]
    runs, current = [], []
    for d in days:
        if d[1] >= threshold:
            current.append(d)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)

    def rate(run):
        top = sorted((d[2] for d in run), reverse=True)[:3]
        return sum(top) / len(top)

    chosen, per_year = [], Counter()
    for run in sorted((r for r in runs if len(r) >= 3), key=rate, reverse=True):
        year = run[0][0].year
        if per_year[year] < 2:
            per_year[year] += 1
            chosen.append(run)
        if len(chosen) == MONTHS_PERIODS:
            break
    result = []
    for run in sorted(chosen, key=rate, reverse=True):
        best = sorted(run, key=lambda d: -d[2])[:4]
        result.append((percent(rate(run)), run[0][0], run[-1][0],
                       [(d[0], percent(d[2])) for d in sorted(best)], Counter(d[3] for d in run).most_common(1)[0][0]))
    return result


def portrait(me: dict) -> list[str]:
    s = lambda name: natal.sign(me["lon"][name])
    venus, mars, sun = T.SIGNS[s("Венера")], T.SIGNS[s("Марс")], T.SIGNS[s("Солнце")]
    parts = ["💞 Портрет вашего идеального партнёра"]
    if me["known"]:
        desc = natal.sign(me["cusps"][6])
        inside = [p for p in natal.PLANETS if natal.house(me, me["lon"][p]) == 7]
        d = T.SIGNS[desc]
        text = (f"🤝 Десцендент {T.IN[desc]}: кто нужен для союза\nЧеловек, который действует {d[0]}. "
                f"Его сильная сторона: {d[1]}. Что может быть трудным: {d[2]}.")
        if inside:
            text += ("\nВ вашем 7-м доме " + ", ".join(inside) + ": в партнёре важны "
                     + ", ".join(T.FUNCTION[p] for p in inside) + ".")
        parts.append(text)
    else:
        parts.append("Время рождения неизвестно, поэтому 7-й дом и Десцендент не учитываются.")
    parts.append(f"❤️ Венера {T.IN[s('Венера')]}: что вам нравится\nВы любите {venus[0]} и цените, когда в человеке есть "
                 f"{venus[1]}.")
    parts.append(f"🔥 Марс {T.IN[s('Марс')]}: что притягивает\nЗажигает тот, кто умеет действовать {mars[0]}.")
    if not me["moon_uncertain"]:
        moon = T.SIGNS[s("Луна")]
        parts.append(f"🏠 Луна {T.IN[s('Луна')]}: с кем спокойно дома\nРядом нужен человек, с которым есть {moon[3]}.")
    parts.append(f"☀️ Солнце {T.IN[s('Солнце')]}: близость характеров\nВаша сила — {sun[1]}. "
                 "Партнёр, который это уважает, станет опорой.")
    same = [n for n in range(1, 10) if compat.by_numbers(me["path"], n) == 1.0 or n == me["path"]]
    parts.append(f"🔢 Ваше число пути {me['path']}. Подходящие числа партнёра: {', '.join(map(str, sorted(same)))}.")
    return parts


def report(data: dict) -> list[str]:
    day = datetime.strptime(f"{data['date']} {data['time']}", "%d.%m.%Y %H:%M")
    me = natal.chart(astro.Birth(day, data["city"]["lat"], data["city"]["lon"], data["city"]["tz"], data["known"]))
    me["path"] = path_number(day)
    periods = search(me, data["gender"], data["partner"], data["age_from"], data["age_to"])
    parts = portrait(me)
    pages = ["\n\n".join(parts[:3]), "\n\n".join(parts[3:])]
    lines = [f"📅 Лучшие периоды рождения партнёра (возраст {data['age_from']}–{data['age_to']})"]
    for i, (pct, start, end, best, sg) in enumerate(periods, 1):
        dates = ", ".join(f"{d:%d.%m.%Y} ({p}%)" for d, p in best)
        lines.append(f"{i}. {start:%d.%m.%Y} – {end:%d.%m.%Y}: {pct}%, в основном {astro.SIGNS[sg]}.\n"
                     f"Самые удачные даты: {dates}.")
    pages.append("\n\n".join(lines))
    if periods:
        signs = [sg for sg, _ in Counter(p[4] for p in periods).most_common(3)]
        pluses = "\n".join(f"• {astro.SIGNS[sg]}: {T.SIGNS[sg][1]}." for sg in signs)
        risks = "\n".join(f"• {astro.SIGNS[sg]}: {T.SIGNS[sg][2]}." for sg in signs)
        pages.append(f"➕ Что даст такая пара\n{pluses}\n\n➖ Возможные трудности\n{risks}\n\n"
                     "👉 Обсуждайте ожидания прямо: высокий процент не заменяет разговоров и уважения.")
    pages.append("Расчёт для развлечения: хороший партнёр может родиться в любой день.")
    return pages


class Partner(StatesGroup):
    gender = State()
    date = State()
    time = State()
    city = State()
    partner = State()
    age = State()


def register(dp, *, allowed, keyboard, menu_keyboard, ask_city, split, unknown):
    genders = {"Мужчина": "м", "Женщина": "ж"}

    async def step(message, state, next_state, text, markup=None):
        await state.set_state(next_state)
        await message.answer(text, reply_markup=markup or ReplyKeyboardRemove())

    async def start(message: Message, state: FSMContext):
        if await allowed(message, state):
            await step(message, state, Partner.gender, "Ваш пол:", keyboard(*genders))

    dp.message.register(start, Command("partner"))
    dp.message.register(start, F.text == LABEL)

    @dp.message(Partner.gender, F.text)
    async def got_gender(message: Message, state: FSMContext):
        if message.text not in genders:
            return await message.answer("Нажмите одну из кнопок.")
        await state.update_data(gender=genders[message.text])
        await step(message, state, Partner.date, "Ваша дата рождения: ДД.ММ.ГГГГ")

    @dp.message(Partner.date, F.text)
    async def got_date(message: Message, state: FSMContext):
        try:
            value = datetime.strptime(message.text.strip(), "%d.%m.%Y").date()
            assert 1900 <= value.year
        except (ValueError, AssertionError):
            return await message.answer("Не понял дату. Пример: 07.03.1990")
        if value > years_ago(date.today(), 18):
            await state.clear()
            return await message.answer("Этот раздел только для тех, кому есть 18 лет.", reply_markup=menu_keyboard())
        await state.update_data(date=value.strftime("%d.%m.%Y"))
        await step(message, state, Partner.time, "Время рождения (ЧЧ:ММ)?", keyboard(unknown))

    @dp.message(Partner.time, F.text)
    async def got_time(message: Message, state: FSMContext):
        text = message.text.strip()
        known = text != unknown
        if known:
            try:
                datetime.strptime(text, "%H:%M")
            except ValueError:
                return await message.answer("Формат ЧЧ:ММ, например 14:35")
        await state.update_data(time=text if known else "12:00", known=known)
        await step(message, state, Partner.city, "Город вашего рождения?")

    @dp.message(Partner.city, F.text)
    async def got_city(message: Message, state: FSMContext):
        city = await ask_city(message)
        if city:
            await state.update_data(city=city)
            await step(message, state, Partner.partner, f"Нашёл: {city['name']}\nКого ищете?", keyboard(*genders))

    @dp.message(Partner.partner, F.text)
    async def got_partner(message: Message, state: FSMContext):
        if message.text not in genders:
            return await message.answer("Нажмите одну из кнопок.")
        await state.update_data(partner=genders[message.text])
        await step(message, state, Partner.age, "Желаемый возраст партнёра, например: 28-38")

    @dp.message(Partner.age, F.text)
    async def got_age(message: Message, state: FSMContext):
        try:
            low, high = (int(x) for x in message.text.replace("–", "-").split("-"))
            assert 18 <= low <= high <= 90 and high - low <= 20
        except (ValueError, AssertionError):
            return await message.answer("Напишите два числа через дефис: от 18 лет, разница не больше 20. Пример: 28-38")
        data = await state.update_data(age_from=low, age_to=high)
        await state.clear()
        uid = message.from_user.id
        ticket = limits.take(uid)
        if ticket is None:
            return await message.answer(limits.notice(uid), reply_markup=menu_keyboard())
        try:
            await message.answer("Ищу лучшие даты, это займёт немного времени…", reply_markup=ReplyKeyboardRemove())
            for page in await asyncio.to_thread(report, data):
                for part in split(page):
                    await message.answer(part)
                await asyncio.sleep(0.7)
        except Exception:
            stats.refund_usage(ticket)
            logging.exception("Ошибка поиска партнёра")
            return await message.answer("Не получилось посчитать, запрос не списан. Попробуйте ещё раз: /partner")
        try:
            stats.register_report(uid, "partner")
        except Exception:
            logging.exception("Не удалось записать расчёт в статистику")
        if note := limits.notice(uid):
            await message.answer(note)

    return start  # для кнопки меню
