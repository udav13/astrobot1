import asyncio
import logging
import os
from datetime import datetime, timezone

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import BotCommand, KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove
from timezonefinder import TimezoneFinder

import astro
import baby
import compat
import extra
import icons
import limits
import menu as menu_view
import partner
import stats
import texts

dp = Dispatcher()
tzf = TimezoneFinder()
geo_lock = asyncio.Lock()
busy: set[int] = set()
UNKNOWN = "Не знаю время"
SOLAR = "☀️ Соляр на год"
DVOE = "💞 Совместимость двоих"
ADMIN_ID = limits.ADMIN_ID


class Pair(StatesGroup):
    gender = State()
    name = State()
    date = State()


class Form(StatesGroup):
    date = State()
    time = State()
    birth_city = State()
    solar_city = State()
    year = State()


def keyboard(*labels):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=x) for x in labels]],
                               resize_keyboard=True, one_time_keyboard=True)


async def geocode(query: str):
    """Поиск города через OpenStreetMap (не чаще 1 запроса в секунду)."""
    async with geo_lock:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.get("https://nominatim.openstreetmap.org/search",
                                 params={"q": query, "format": "jsonv2", "limit": 1, "accept-language": "ru"},
                                 headers={"User-Agent": os.getenv("GEO_USER_AGENT", "solar-bot/1.0")})
        await asyncio.sleep(1)
    r.raise_for_status()
    if not r.json():
        return None
    item = r.json()[0]
    lat, lon = float(item["lat"]), float(item["lon"])
    return {"name": item["display_name"], "lat": lat, "lon": lon, "tz": tzf.timezone_at(lat=lat, lng=lon)}


async def ask_city(message: Message):
    try:
        place = await geocode(message.text or "")
    except httpx.HTTPError:
        await message.answer("Поиск городов сейчас не отвечает, попробуйте через минуту.")
        return None
    if not place:
        await message.answer("Не нашёл такой город. Напишите «Город, страна».")
    return place


@dp.message(Command("stats"), F.from_user.id == ADMIN_ID, F.chat.type == "private")
async def show_stats(message: Message):
    await message.answer(stats.summary())


async def notify_admin(message: Message):
    """Запоминает пользователя и тихо сообщает администратору. Сбой здесь не мешает боту."""
    user = message.from_user
    try:
        new = stats.register_start(user.id)
        if user.id == ADMIN_ID:
            return
        name = user.full_name + (f" (@{user.username})" if user.username else "")
        await message.bot.send_message(
            ADMIN_ID, f"{'🆕 Новый пользователь' if new else '🔁 Повторный запуск'}: {name}\nID: {user.id}",
            disable_notification=True)
    except Exception:
        logging.exception("Не удалось записать статистику или отправить уведомление")


@dp.message(Command("start"))
async def on_start(message: Message, state: FSMContext):
    await notify_admin(message)
    await menu(message, state)


@dp.message(Command("cancel"))
async def menu(message: Message, state: FSMContext):
    await state.clear()
    # первое сообщение убирает старую клавиатуру внизу, второе показывает разделы
    await message.answer("Привет! Здесь прогнозы, совместимость и расчёты для семьи.",
                         reply_markup=ReplyKeyboardRemove())
    await message.answer("Выберите раздел:", reply_markup=menu_keyboard())
    if note := limits.notice(message.from_user.id):
        await message.answer(note)


async def allowed(message: Message, state: FSMContext) -> bool:
    """Предупреждает о лимите перед вопросами. False, если запросов на сегодня нет."""
    await state.clear()
    uid = message.from_user.id
    note = limits.notice(uid)
    if uid != ADMIN_ID and not limits.state(uid)[1]:
        await message.answer(note, reply_markup=menu_keyboard())
        return False
    if note:
        await message.answer(note)
    return True


@dp.message(Command("solar"))
@dp.message(F.text == SOLAR)
async def start_solar(message: Message, state: FSMContext):
    if not await allowed(message, state):
        return
    await state.set_state(Form.date)
    await message.answer("Напишите дату рождения: ДД.ММ.ГГГГ", reply_markup=ReplyKeyboardRemove())


async def ask_gender(message: Message, state: FSMContext, number: str):
    await state.set_state(Pair.gender)
    await message.answer(f"{number} человек. Укажите пол:", reply_markup=keyboard("Мужчина", "Женщина"))


@dp.message(Command("dvoe"))
@dp.message(F.text == DVOE)
async def start_pair(message: Message, state: FSMContext):
    if not await allowed(message, state):
        return
    await state.update_data(people=[])
    await ask_gender(message, state, "Первый")


# до обработчиков состояний, чтобы команды работали посреди любого диалога
# раньше обработчиков состояний, чтобы /icons работала посреди диалога
icons.register(dp, menu_view.all_buttons)
starters = extra.register(dp, allowed=lambda message, state: allowed(message, state), keyboard=keyboard, menu_keyboard=lambda: menu_keyboard(),
               ask_city=lambda message: ask_city(message), split=lambda text: split(text),
               unknown=UNKNOWN)


starters["baby"] = baby.register(dp, allowed=lambda message, state: allowed(message, state), keyboard=keyboard,
              menu_keyboard=lambda: menu_keyboard(), ask_city=lambda message: ask_city(message),
              split=lambda text: split(text), unknown=UNKNOWN)


starters["partner"] = partner.register(dp, allowed=lambda message, state: allowed(message, state), keyboard=keyboard,
                 menu_keyboard=lambda: menu_keyboard(), ask_city=lambda message: ask_city(message),
                 split=lambda text: split(text), unknown=UNKNOWN)
starters |= {"solar": start_solar, "dvoe": start_pair}
menu_view.register(dp, starters)


@dp.message(Pair.gender, F.text)
async def pair_gender(message: Message, state: FSMContext):
    genders = {"Мужчина": "м", "Женщина": "ж"}
    if message.text not in genders:
        return await message.answer("Нажмите кнопку «Мужчина» или «Женщина».")
    await state.update_data(gender=genders[message.text])
    await state.set_state(Pair.name)
    await message.answer("Фамилия, имя, отчество (отчество, если есть):", reply_markup=ReplyKeyboardRemove())


@dp.message(Pair.name, F.text)
async def pair_name(message: Message, state: FSMContext):
    name = " ".join(message.text.split())
    words = name.split()
    if len(name) > 100 or len(words) < 2 or not all(w.replace("-", "").isalpha() for w in words):
        return await message.answer("Напишите хотя бы фамилию и имя, только буквы. Пример: Иванова Анна Сергеевна")
    await state.update_data(name=name)
    await state.set_state(Pair.date)
    await message.answer("Дата рождения: ДД.ММ.ГГГГ")


@dp.message(Pair.date, F.text)
async def pair_date(message: Message, state: FSMContext):
    try:
        date = datetime.strptime(message.text.strip(), "%d.%m.%Y")
        assert 1900 <= date.year and date <= datetime.now()
    except (ValueError, AssertionError):
        return await message.answer("Не понял дату. Пример: 07.03.1990")
    data = await state.get_data()
    people = data["people"] + [[data["gender"], data["name"], date.strftime("%d.%m.%Y")]]
    if len(people) == 1:
        await state.update_data(people=people)
        return await ask_gender(message, state, "Второй")
    uid = message.from_user.id
    await state.clear()
    ticket = limits.take(uid)
    if ticket is None:
        return await message.answer(limits.notice(uid), reply_markup=menu_keyboard())
    pair = [compat.Person(g, n, datetime.strptime(d, "%d.%m.%Y")) for g, n, d in people]
    try:
        await message.answer("Считаю…")
        for page in await compat.report(*pair):
            for part in split(page):
                await message.answer(part)
            await asyncio.sleep(1)  # чтобы не упереться в лимиты Telegram
    except Exception:
        stats.refund_usage(ticket)  # неудачный расчёт не тратит запрос
        raise
    try:
        stats.register_compat(uid)
    except Exception:
        logging.exception("Не удалось записать расчёт в статистику")
    await message.answer("Что дальше?", reply_markup=menu_keyboard())
    if note := limits.notice(uid):
        await message.answer(note)


@dp.message(Form.date, F.text)
async def got_date(message: Message, state: FSMContext):
    try:
        date = datetime.strptime(message.text.strip(), "%d.%m.%Y")
        assert 1900 <= date.year and date <= datetime.now()
    except (ValueError, AssertionError):
        return await message.answer("Не понял дату. Пример: 07.03.1990")
    await state.update_data(date=date.strftime("%d.%m.%Y"))
    await state.set_state(Form.time)
    await message.answer("Время рождения (ЧЧ:ММ, местное)?", reply_markup=keyboard(UNKNOWN))


@dp.message(Form.time, F.text)
async def got_time(message: Message, state: FSMContext):
    text = message.text.strip()
    known = text != UNKNOWN
    if known:
        try:
            datetime.strptime(text, "%H:%M")
        except ValueError:
            return await message.answer("Формат ЧЧ:ММ, например 14:35")
    await state.update_data(time=text if known else "12:00", time_known=known)
    await state.set_state(Form.birth_city)
    await message.answer("В каком городе вы родились?", reply_markup=ReplyKeyboardRemove())


@dp.message(Form.birth_city, F.text)
async def got_birth_city(message: Message, state: FSMContext):
    place = await ask_city(message)
    if not place:
        return
    await state.update_data(birth=place)
    await state.set_state(Form.solar_city)
    await message.answer(f"Нашёл: {place['name']}\n(если не то, /solar)\n\n"
                         "Где вы встречаете (или встретили) этот день рождения?")


@dp.message(Form.solar_city, F.text)
async def got_solar_city(message: Message, state: FSMContext):
    place = await ask_city(message)
    if not place:
        return
    data = await state.update_data(solar=place)
    # какой соляр идёт сейчас
    birth = make_birth(data)
    now = datetime.now(timezone.utc)
    year = now.year
    if astro.from_jd(astro.solar_return(birth, year)) > now:
        year -= 1
    await state.set_state(Form.year)
    await message.answer(f"Нашёл: {place['name']}\nКакой соляр посчитать? (год дня рождения)",
                         reply_markup=keyboard(str(year), str(year + 1)))


def make_birth(data: dict) -> astro.Birth:
    date = datetime.strptime(f"{data['date']} {data['time']}", "%d.%m.%Y %H:%M")
    b = data["birth"]
    return astro.Birth(date, b["lat"], b["lon"], b["tz"], data["time_known"])


def menu_keyboard():
    return menu_view.sections_keyboard()


def split(text: str, limit: int = 3500):
    """Telegram принимает до 4096 символов (эмодзи считаются за два), режем по абзацам."""
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        cut = cut if cut > 0 else limit
        yield text[:cut]
        text = text[cut:].lstrip("\n")
    yield text


@dp.message(Form.year, F.text)
async def got_year(message: Message, state: FSMContext):
    data = await state.get_data()
    try:
        year = int(message.text)
        assert int(data["date"][-4:]) <= year <= datetime.now().year + 2
    except (ValueError, AssertionError):
        return await message.answer("Нажмите кнопку или напишите год, например 2027")
    uid = message.from_user.id
    if uid in busy:
        return await message.answer("Уже считаю, подождите.")
    ticket = limits.take(uid)
    if ticket is None:
        await state.clear()
        return await message.answer(limits.notice(uid), reply_markup=menu_keyboard())
    busy.add(uid)
    try:
        await message.answer("Считаю… это может занять несколько минут.", reply_markup=ReplyKeyboardRemove())
        s = data["solar"]
        calc = await asyncio.to_thread(astro.build, make_birth(data), year, s["lat"], s["lon"], s["tz"])
        for part in split(await texts.forecast(calc)):
            await message.answer(part)
            await asyncio.sleep(0.5)
        try:
            stats.register_forecast(uid)
        except Exception:
            logging.exception("Не удалось записать расчёт в статистику")
        await state.clear()
        await message.answer("Что дальше?", reply_markup=menu_keyboard())
        if note := limits.notice(uid):
            await message.answer(note)
    except Exception:
        stats.refund_usage(ticket)
        raise
    finally:
        busy.discard(uid)


@dp.message()
async def fallback(message: Message):
    await message.answer("Напишите /start, чтобы открыть меню.")


async def main():
    logging.basicConfig(level=logging.INFO)
    token = os.getenv("BOT_TOKEN")
    if not token:
        raise SystemExit("Задайте переменную BOT_TOKEN (токен от @BotFather)")
    bot = Bot(token)
    bot.session.middleware(icons.WithoutIconsOnError())
    await bot.set_my_commands([BotCommand(command="start", description="Меню"),
                               BotCommand(command="solar", description="Соляр на год"),
                               BotCommand(command="dvoe", description="Совместимость двоих")]
                              + [BotCommand(command=c, description=d) for c, d in extra.DESCRIPTIONS.items()]
                              + [BotCommand(command="baby", description="Подбор имени ребёнка"),
                                 BotCommand(command="partner", description="Идеальный партнёр")])
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
