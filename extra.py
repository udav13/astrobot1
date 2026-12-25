"""Диалоги новых разделов."""
import asyncio
import logging
from datetime import datetime

from aiogram import F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardRemove

import astro
import forecast
import limits
import natal
import reports
import stats

# команда: (подпись кнопки, сколько людей, нужно ли время и город)
KINDS = {
    "1day": ("☀️ Прогноз на день", 1, True),
    "1week": ("📆 Прогноз на неделю", 1, True),
    "1month": ("🗓 Прогноз на месяц", 1, True),
    "portret_natal": ("🧠 Психологический портрет", 1, True),
    "karma": ("🔮 Кармические темы", 1, True),
    "money": ("💼 Карьера и деньги", 1, True),
    "love": ("💕 Отношения пары", 2, True),
    "health_life": ("🌿 Здоровье и быт", 1, True),
    "matrix": ("🔢 Матрица судьбы", 1, False),
    "talant": ("🌟 Мой талант", 1, True),
}


# описания в сообщении /start и в меню команд Telegram
DESCRIPTIONS = {
    "1day": "Прогноз на сегодня",
    "1week": "Прогноз на 7 дней",
    "1month": "Прогноз на 30 дней по неделям",
    "portret_natal": "Натальная карта как «психологический портрет». Описание характера и потенциала",
    "karma": "Кармические и «эволюционные» темы",
    "money": "Карьера и предназначение",
    "love": "Отношения (кроме простой совместимости)",
    "health_life": "Здоровье и быт",
    "matrix": "Матрица судьбы — современный популярный метод по дате рождения (22 аркана)",
    "talant": "«Кто я и в чём мой талант»: нат. карта, узлы и матрица с общим итогом",
}


class Natal(StatesGroup):
    date = State()
    time = State()
    city = State()


def build(kind: str, people: list[dict]) -> list[str]:
    dates = [datetime.strptime(f"{p['date']} {p.get('time', '12:00')}", "%d.%m.%Y %H:%M") for p in people]
    if kind == "matrix":
        return reports.matrix(dates[0])
    births = [astro.Birth(d, p["city"]["lat"], p["city"]["lon"], p["city"]["tz"], p["known"])
              for d, p in zip(dates, people)]
    charts = [natal.chart(b) for b in births]
    periods = {"1day": forecast.one_day, "1week": forecast.one_week, "1month": forecast.one_month}
    if kind in periods:
        return periods[kind](charts[0])
    if kind == "love":
        return reports.love(*charts, *births)
    if kind == "health_life":
        return reports.health(charts[0], births[0].tz)
    if kind == "talant":
        return reports.talent(charts[0], dates[0])
    single = {"portret_natal": reports.portrait, "karma": reports.karma, "money": reports.money}
    return single[kind](charts[0])


def register(dp, *, allowed, keyboard, menu_keyboard, ask_city, split, unknown):
    async def ask_date(message: Message, state: FSMContext):
        data = await state.get_data()
        who = ""
        if KINDS[data["kind"]][1] == 2:
            who = ("Первый" if not data["people"] else "Второй") + " человек. "
        await state.set_state(Natal.date)
        await message.answer(who + "Дата рождения: ДД.ММ.ГГГГ", reply_markup=ReplyKeyboardRemove())

    async def start(message: Message, state: FSMContext, kind: str):
        if not await allowed(message, state):
            return
        await state.update_data(kind=kind, people=[], person={})
        await message.answer(KINDS[kind][0])
        await ask_date(message, state)

    starters = {}
    for kind, (label, _, _) in KINDS.items():
        def make(kind):
            async def handler(message: Message, state: FSMContext):
                await start(message, state, kind)
            return handler
        dp.message.register(make(kind), Command(kind))
        dp.message.register(make(kind), F.text == label)
        starters[kind] = make(kind)

    async def finish_person(message: Message, state: FSMContext, person: dict):
        data = await state.get_data()
        kind, people = data["kind"], data["people"] + [person]
        if len(people) < KINDS[kind][1]:
            await state.update_data(people=people, person={})
            return await ask_date(message, state)
        await state.clear()
        uid = message.from_user.id
        ticket = limits.take(uid)
        if ticket is None:
            return await message.answer(limits.notice(uid), reply_markup=menu_keyboard())
        try:
            pages = await asyncio.to_thread(build, kind, people)
            for page in pages:
                for part in split(page.strip()):
                    await message.answer(part)
                await asyncio.sleep(0.7)
        except Exception:
            stats.refund_usage(ticket)  # неудачный расчёт не тратит запрос
            logging.exception("Ошибка расчёта %s", kind)
            return await message.answer("Не получилось посчитать, запрос не списан. Попробуйте ещё раз: /start")
        try:
            stats.register_report(uid, kind)
        except Exception:
            logging.exception("Не удалось записать расчёт в статистику")
        await message.answer("Что дальше?", reply_markup=menu_keyboard())
        if note := limits.notice(uid):
            await message.answer(note)

    @dp.message(Natal.date, F.text)
    async def got_date(message: Message, state: FSMContext):
        try:
            date = datetime.strptime(message.text.strip(), "%d.%m.%Y")
            assert 1900 <= date.year and date <= datetime.now()
        except (ValueError, AssertionError):
            return await message.answer("Не понял дату. Пример: 07.03.1990")
        person = {"date": date.strftime("%d.%m.%Y")}
        data = await state.get_data()
        if not KINDS[data["kind"]][2]:
            return await finish_person(message, state, person)
        await state.update_data(person=person)
        await state.set_state(Natal.time)
        await message.answer("Время рождения (ЧЧ:ММ, местное)?", reply_markup=keyboard(unknown))

    @dp.message(Natal.time, F.text)
    async def got_time(message: Message, state: FSMContext):
        text = message.text.strip()
        known = text != unknown
        if known:
            try:
                datetime.strptime(text, "%H:%M")
            except ValueError:
                return await message.answer("Формат ЧЧ:ММ, например 14:35")
        data = await state.get_data()
        await state.update_data(person=data["person"] | {"time": text if known else "12:00", "known": known})
        await state.set_state(Natal.city)
        await message.answer("Город рождения?", reply_markup=ReplyKeyboardRemove())

    @dp.message(Natal.city, F.text)
    async def got_city(message: Message, state: FSMContext):
        city = await ask_city(message)
        if not city:
            return
        data = await state.get_data()
        await message.answer(f"Нашёл: {city['name']}")
        await finish_person(message, state, data["person"] | {"city": city})

    return starters  # для кнопок меню
