"""Подбор имени ребёнка. Данные семьи не сохраняются в базе."""
import asyncio
import logging
from datetime import date, datetime, timedelta

from aiogram import F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message,
                           ReplyKeyboardRemove)

import astro
import compat
import limits
import natal
import reports_texts as T
import stats
from baby_names import NAME_DAYS, TRADITIONS, parse

LABEL = "👶 Имя для ребёнка"
PAGE = 8
MAX_MORE = 2
SKIP = "Пропустить"
TITLES = [t[0] for t in TRADITIONS]
# условное соответствие числа имени стихии (своё правило бота): 0 огонь, 1 земля, 2 воздух, 3 вода
NUMBER_ELEMENT = {1: 0, 2: 3, 3: 0, 4: 1, 5: 2, 6: 3, 7: 3, 8: 1, 9: 0}
VOWELS = "аеёиоуыэюяії"
sessions: dict[int, dict] = {}  # показанные подборки, только в памяти


def child_profile(data: dict) -> dict:
    day = datetime.strptime(f"{data['date']} {data['time']}", "%d.%m.%Y %H:%M")
    c = natal.chart(astro.Birth(day, data["city"]["lat"], data["city"]["lon"], data["city"]["tz"], data["known"]))
    lons = [c["lon"][p] for p in natal.PLANETS] + ([c["asc"]] if c["known"] else [])
    counts = [sum(natal.sign(x) % 4 == e for x in lons) for e in range(4)]
    path = lambda d: compat.reduce(sum(map(int, d.strftime("%d%m%Y"))))
    return {"sun": natal.sign(c["lon"]["Солнце"]), "moon": natal.sign(c["lon"]["Луна"]), "known": c["known"],
            "weak": counts.index(min(counts)), "path": path(day),
            "parents": [path(datetime.strptime(data[k], "%d.%m.%Y")) for k in ("mother", "father")],
            "date": day.date()}


def sound(name: str, patronymic: str, surname: str) -> float:
    """1 — звучит плавно, 0 — неудобно произносить."""
    words = [w.lower() for w in (name, patronymic, surname) if w]
    if len(words) == 1:
        return 0.5
    value = 1.0
    for a, b in zip(words, words[1:]):
        end = a.rstrip("ь")[-1]
        if end == b[0]:
            value -= 0.4  # одинаковые звуки на стыке
        elif end in VOWELS and b[0] in VOWELS:
            value -= 0.2  # две гласные подряд
        elif end not in VOWELS and len(b) > 1 and b[0] not in VOWELS and b[1] not in VOWELS:
            value -= 0.2  # скопление согласных
    return max(0.0, value)


def score(name: str, child: dict, patronymic: str, surname: str) -> tuple[float, list[str]]:
    number = compat.name_number(name.replace("і", "и"))  # украинское написание
    element = NUMBER_ELEMENT[number]
    fit = 1.0 if element == child["weak"] else 0.7 if element in (child["sun"] % 4, child["moon"] % 4) else 0.3
    number_fit = (compat.by_numbers(number, child["path"]) + 1) / 2
    parents = sum((compat.by_numbers(number, p) + 1) / 2 for p in child["parents"]) / 2
    voice = sound(name, patronymic, surname)
    why = []
    if element == child["weak"]:
        why.append(f"поддерживает стихию «{T.ELEMENTS[element]}», которой мало в карте")
    elif fit == 0.7:
        why.append(f"созвучно стихии «{T.ELEMENTS[element]}» Солнца или Луны")
    if number_fit >= 0.8:
        why.append(f"число имени {number} хорошо сочетается с числом пути ребёнка {child['path']}")
    if parents >= 0.7:
        why.append("гармонирует с числами родителей")
    if voice >= 0.9 and (patronymic or surname):
        why.append("плавно звучит вместе с отчеством и фамилией")
    return 0.35 * fit + 0.25 * number_fit + 0.15 * parents + 0.25 * voice, why


def candidates(gender: str, mom: int, dad: int, child: dict, patronymic: str, surname: str) -> list[dict]:
    """Имена в порядке показа: по PAGE штук, группы «общие / мамы / папы» чередуются."""
    column = 1 if gender == "м" else 2
    lists = [parse(TRADITIONS[i][column]) for i in (mom, dad)]
    groups: dict[str, list] = {}
    for name, meaning in (lists[0] | lists[1]).items():
        if mom == dad:
            group = f"{TITLES[mom]} традиция"
        elif name in lists[0] and name in lists[1]:
            group = "Привычно в обеих традициях"
        elif name in lists[0]:
            group = f"Традиция мамы ({TITLES[mom].lower()})"
        else:
            group = f"Традиция папы ({TITLES[dad].lower()})"
        value, why = score(name, child, patronymic, surname)
        groups.setdefault(group, []).append(
            {"name": name, "meaning": meaning, "group": group, "score": value, "why": why, "gender": gender})
    queues = [sorted(g, key=lambda x: -x["score"]) for g in groups.values()]
    ordered = []
    while any(queues):
        ordered += [q.pop(0) for q in queues if q]
    return ordered


def page(session: dict, number: int) -> str:
    """Одна страница имён; при неизвестном поле пополам мальчики и девочки."""
    out = []
    lists = session["lists"]
    size = PAGE // len(lists)
    for items in lists:
        chunk = items[number * size:(number + 1) * size]
        if len(lists) > 1 and chunk:
            out.append("👦 Для мальчика" if chunk[0]["gender"] == "м" else "👧 Для девочки")
        for group in dict.fromkeys(x["group"] for x in chunk):
            out.append(f"▫️ {group}")
            for x in (x for x in chunk if x["group"] == group):
                full = " ".join(w for w in (x["name"], session["patronymic"], session["surname"]) if w)
                why = "; ".join(x["why"]) or "благозвучный запасной вариант"
                out.append(f"{full}\nЗначение: {x['meaning']}.\nПочему: {why}.")
    return "\n\n".join(out)


def saints_page(born: date, genders: list[str]) -> str:
    lines = ["⛪ По святцам: ближайшие именины в 40 дней после рождения"]
    for gender in genders:
        names = parse(TRADITIONS[0][1 if gender == "м" else 2])
        found = []
        for name, days in NAME_DAYS.items():
            if name not in names:
                continue
            upcoming = [date(y, m, d) for y in (born.year, born.year + 1) for m, d in days]
            nearest = min(x for x in upcoming if x >= born)
            if nearest - born <= timedelta(days=40):
                found.append((nearest, name, names[name]))
        rows = [f"• {d:%d.%m} {name}: {meaning}" for d, name, meaning in sorted(found)[:10]]
        lines.append(("Мальчики" if gender == "м" else "Девочки") + ":\n" + ("\n".join(rows) or "в списке бота нет"))
    lines.append("Список неполный, дни памяти сверьте с церковным календарём или со священником.")
    return "\n\n".join(lines)


def more_button(used: int):
    left = MAX_MORE - used
    if left <= 0:
        return None
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text=f"Показать ещё имена (осталось {left})", callback_data="baby_more")]])


class Baby(StatesGroup):
    gender = State()
    date = State()
    time = State()
    city = State()
    mother = State()
    father = State()
    mom_tradition = State()
    dad_tradition = State()
    patronymic = State()
    surname = State()
    saints = State()


def register(dp, *, allowed, keyboard, menu_keyboard, ask_city, split, unknown):
    genders = {"Мальчик": ["м"], "Девочка": ["ж"], "Пока не знаем": ["м", "ж"]}

    def traditions_keyboard():
        from aiogram.types import KeyboardButton, ReplyKeyboardMarkup
        return ReplyKeyboardMarkup(resize_keyboard=True, one_time_keyboard=True, keyboard=[
            [KeyboardButton(text=x) for x in TITLES[i:i + 3]] for i in range(0, len(TITLES), 3)])

    async def step(message, state, next_state, text, markup=None):
        await state.set_state(next_state)
        await message.answer(text, reply_markup=markup or ReplyKeyboardRemove())

    async def start(message: Message, state: FSMContext):
        if not await allowed(message, state):
            return
        await step(message, state, Baby.gender, "Кого ждёте или кто родился?",
                   keyboard("Мальчик", "Девочка", "Пока не знаем"))

    dp.message.register(start, Command("baby"))
    dp.message.register(start, F.text == LABEL)

    @dp.message(Baby.gender, F.text)
    async def got_gender(message: Message, state: FSMContext):
        if message.text not in genders:
            return await message.answer("Нажмите одну из кнопок.")
        await state.update_data(gender=genders[message.text])
        await step(message, state, Baby.date, "Дата рождения ребёнка или предполагаемая: ДД.ММ.ГГГГ")

    def read_date(text: str, latest: datetime):
        try:
            value = datetime.strptime(text.strip(), "%d.%m.%Y")
        except ValueError:
            return None
        return value.strftime("%d.%m.%Y") if 1900 <= value.year and value <= latest else None

    @dp.message(Baby.date, F.text)
    async def got_date(message: Message, state: FSMContext):
        value = read_date(message.text, datetime.now() + timedelta(days=366))
        if not value:
            return await message.answer("Не понял дату. Пример: 07.03.2027")
        await state.update_data(date=value)
        await step(message, state, Baby.time, "Время рождения (ЧЧ:ММ)?", keyboard(unknown))

    @dp.message(Baby.time, F.text)
    async def got_time(message: Message, state: FSMContext):
        text = message.text.strip()
        known = text != unknown
        if known:
            try:
                datetime.strptime(text, "%H:%M")
            except ValueError:
                return await message.answer("Формат ЧЧ:ММ, например 14:35")
        await state.update_data(time=text if known else "12:00", known=known)
        await step(message, state, Baby.city, "Город рождения ребёнка (или где планируете рожать)?")

    @dp.message(Baby.city, F.text)
    async def got_city(message: Message, state: FSMContext):
        city = await ask_city(message)
        if city:
            await state.update_data(city=city)
            await step(message, state, Baby.mother, f"Нашёл: {city['name']}\nДата рождения мамы: ДД.ММ.ГГГГ")

    for current, key, following, question in (
            (Baby.mother, "mother", Baby.father, "Дата рождения папы: ДД.ММ.ГГГГ"),
            (Baby.father, "father", Baby.mom_tradition, "Национальная или культурная традиция мамы:")):
        def make(key, following, question):
            async def handler(message: Message, state: FSMContext):
                value = read_date(message.text, datetime.now())
                if not value:
                    return await message.answer("Не понял дату. Пример: 07.03.1990")
                await state.update_data({key: value})
                markup = traditions_keyboard() if following == Baby.mom_tradition else None
                await step(message, state, following, question, markup)
            return handler
        dp.message.register(make(key, following, question), current, F.text)

    @dp.message(Baby.mom_tradition, F.text)
    async def got_mom(message: Message, state: FSMContext):
        if message.text not in TITLES:
            return await message.answer("Выберите традицию кнопкой.", reply_markup=traditions_keyboard())
        await state.update_data(mom=TITLES.index(message.text))
        await step(message, state, Baby.dad_tradition, "Традиция папы:", traditions_keyboard())

    @dp.message(Baby.dad_tradition, F.text)
    async def got_dad(message: Message, state: FSMContext):
        if message.text not in TITLES:
            return await message.answer("Выберите традицию кнопкой.", reply_markup=traditions_keyboard())
        await state.update_data(dad=TITLES.index(message.text))
        await step(message, state, Baby.patronymic,
                   "Какое будет отчество? Например: Альбертович / Альбертовна", keyboard(SKIP))

    def word(text: str):
        text = " ".join(text.split())
        ok = 0 < len(text) <= 40 and text.replace("-", "").replace(" ", "").isalpha()
        return text if ok else None

    @dp.message(Baby.patronymic, F.text)
    async def got_patronymic(message: Message, state: FSMContext):
        value = "" if message.text == SKIP else word(message.text)
        if value is None:
            return await message.answer("Напишите отчество буквами или нажмите «Пропустить».")
        await state.update_data(patronymic=value)
        await step(message, state, Baby.surname, "Фамилия ребёнка?", keyboard(SKIP))

    @dp.message(Baby.surname, F.text)
    async def got_surname(message: Message, state: FSMContext):
        value = "" if message.text == SKIP else word(message.text)
        if value is None:
            return await message.answer("Напишите фамилию буквами или нажмите «Пропустить».")
        await state.update_data(surname=value)
        await step(message, state, Baby.saints, "Добавить имена по церковному календарю (святцам)?",
                   keyboard("Да", "Нет"))

    @dp.message(Baby.saints, F.text)
    async def got_saints(message: Message, state: FSMContext):
        if message.text not in ("Да", "Нет"):
            return await message.answer("Нажмите «Да» или «Нет».")
        data = await state.get_data()
        await state.clear()
        uid = message.from_user.id
        ticket = limits.take(uid)
        if ticket is None:
            return await message.answer(limits.notice(uid), reply_markup=menu_keyboard())
        try:
            child = await asyncio.to_thread(child_profile, data)
            # пол «пока не знаем»: отчество и фамилия не подставляются в чужом роде
            both = len(data["gender"]) > 1
            session = {"patronymic": "" if both else data["patronymic"], "surname": "" if both else data["surname"],
                       "used": 0, "lists": [candidates(g, data["mom"], data["dad"], child,
                                                       "" if both else data["patronymic"],
                                                       "" if both else data["surname"]) for g in data["gender"]]}
            intro = (f"👶 Подбор имени\nСолнце {T.IN[child['sun']]}, Луна {T.IN[child['moon']]}"
                     + ("" if child["known"] else " (без времени рождения неточно)")
                     + f". Число пути {child['path']}. Меньше всего стихии «{T.ELEMENTS[child['weak']]}».")
            if both:
                intro += "\nПол пока неизвестен, поэтому имена показаны без отчества и фамилии."
            if child["date"] > date.today():
                intro += "\nДата предполагаемая: после рождения расчёт может измениться."
            await message.answer(intro, reply_markup=ReplyKeyboardRemove())
            if message.text == "Да":
                await message.answer(saints_page(child["date"], data["gender"]))
            for part in split(page(session, 0)):
                await message.answer(part)
            sessions[uid] = session
            await message.answer("Окончательный выбор за вами. Подбор по числам и знакам носит "
                                 "развлекательный характер.", reply_markup=more_button(0))
        except Exception:
            stats.refund_usage(ticket)
            logging.exception("Ошибка подбора имени")
            return await message.answer("Не получилось подобрать, запрос не списан. Попробуйте ещё раз: /baby")
        try:
            stats.register_report(uid, "baby")
        except Exception:
            logging.exception("Не удалось записать расчёт в статистику")
        if note := limits.notice(uid):
            await message.answer(note)

    @dp.callback_query(F.data == "baby_more")
    async def more(callback: CallbackQuery):
        session = sessions.get(callback.from_user.id)
        if not session or session["used"] >= MAX_MORE:
            return await callback.answer("Эта подборка закончилась. Новая: /baby", show_alert=True)
        session["used"] += 1  # не расходует дневной лимит
        await callback.answer()
        if hasattr(callback.message, "edit_reply_markup"):  # у старых сообщений кнопку не убрать
            await callback.message.edit_reply_markup(reply_markup=None)
        text = page(session, session["used"]) or "Больше имён в этих списках нет."
        for part in split(text):
            await callback.message.answer(part)
        if markup := more_button(session["used"]):
            await callback.message.answer("Нужны ещё варианты?", reply_markup=markup)

    return start  # для кнопки меню
