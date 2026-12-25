"""Анимированные значки кнопок. Администратор выбирает их командой /icons, ID хранятся в users.db.

Работают, пока у владельца бота есть Telegram Premium.
"""
import logging
from contextlib import closing

from aiogram import F
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import InlineKeyboardMarkup, KeyboardButton, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove

import limits
import stats

SKIP, REMOVE, STOP = "Пропустить", "Убрать значок", "Закончить"


def _db():
    db = stats._connect()
    db.execute("CREATE TABLE IF NOT EXISTS icons (button TEXT PRIMARY KEY, emoji_id TEXT)")
    return db


def load() -> dict:
    with closing(_db()) as db:
        return dict(db.execute("SELECT button, emoji_id FROM icons"))


def save(button: str, emoji_id: str | None) -> None:
    with closing(_db()) as db, db:
        if emoji_id:
            db.execute("INSERT OR REPLACE INTO icons VALUES (?, ?)", (button, emoji_id))
        else:
            db.execute("DELETE FROM icons WHERE button = ?", (button,))


class WithoutIconsOnError(BaseRequestMiddleware):
    """Если Telegram не принял значки (например, кончился Premium), отправляет кнопки без них."""

    async def __call__(self, make_request, bot, method):
        try:
            return await make_request(bot, method)
        except TelegramBadRequest as error:
            markup = getattr(method, "reply_markup", None)
            if not isinstance(markup, InlineKeyboardMarkup):
                raise
            rows = [[b.model_copy(update={"icon_custom_emoji_id": None}) for b in row] for row in markup.inline_keyboard]
            if rows == markup.inline_keyboard:  # значков не было, ошибка в другом
                raise
            logging.warning("Кнопки отправлены без значков: %s", error)
            return await make_request(bot, method.model_copy(
                update={"reply_markup": InlineKeyboardMarkup(inline_keyboard=rows)}))


class Icons(StatesGroup):
    pick = State()


def register(dp, buttons):
    """buttons() возвращает [(ключ, подпись)] всех кнопок меню."""
    admin = (F.from_user.id == limits.ADMIN_ID) & (F.chat.type == "private")
    keyboard = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=x) for x in (SKIP, REMOVE, STOP)]])

    async def ask(message: Message, state: FSMContext, index: int):
        items = buttons()
        if index >= len(items):
            await state.clear()
            return await message.answer("Значки сохранены. Отправьте /start, чтобы посмотреть.",
                                        reply_markup=ReplyKeyboardRemove())
        await state.set_state(Icons.pick)
        await state.update_data(index=index)
        await message.answer(f"{index + 1}/{len(items)}. Пришлите анимированный эмодзи для кнопки «{items[index][1]}»",
                             reply_markup=keyboard)

    @dp.message(Command("icons"), admin)
    async def start(message: Message, state: FSMContext):
        await state.clear()
        await ask(message, state, 0)

    @dp.message(Icons.pick, admin)
    async def pick(message: Message, state: FSMContext):
        index = (await state.get_data())["index"]
        key = buttons()[index][0]
        if message.text == STOP:
            return await ask(message, state, len(buttons()))
        if message.text == REMOVE:
            save(key, None)
        elif message.text != SKIP:
            emoji = next((e.custom_emoji_id for e in message.entities or [] if e.type == "custom_emoji"), None)
            if not emoji and message.sticker:
                emoji = message.sticker.custom_emoji_id
            if not emoji:
                return await message.answer("Это обычный эмодзи или текст. Нужен анимированный из набора "
                                            "кастомных эмодзи (вкладка эмодзи, наборы Premium).")
            save(key, emoji)
        await ask(message, state, index + 1)
