"""Цветное меню по разделам (кнопки под сообщением)."""
from aiogram import F
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import extra
import icons

# цвета Telegram: "primary" синий, "success" зелёный, "danger" красный, None обычный
SECTIONS = {
    "forecast": ("🔮 Прогнозы", "primary", ["1day", "1week", "1month", "solar"]),
    "relations": ("💞 Отношения", "danger", ["dvoe", "partner"]),
    "self": ("🧠 Узнать себя", None, ["portret_natal", "karma", "money", "matrix", "talant", "health_life"]),
    "family": ("👨‍👩‍👧 Семья", "success", ["love", "baby"]),
}
# команда: (подпись кнопки, описание)
ITEMS = {command: (label, extra.DESCRIPTIONS[command]) for command, (label, _, _) in extra.KINDS.items()}
ITEMS |= {
    "solar": ("☀️ Соляр на год", "Прогноз по соляру на год по месяцам"),
    "dvoe": ("💞 Совместимость двоих", "Совместимость двух людей по полу, ФИО и дате рождения"),
    "partner": ("🔍 Идеальный партнёр", "Портрет партнёра и лучшие даты его рождения"),
    "baby": ("👶 Имя для ребёнка", "Подбор имени ребёнка"),
}


def button(text: str, data: str, style: str | None = None) -> InlineKeyboardButton:
    extras = {"style": style} if style else {}
    if emoji_id := icons.load().get(data):
        extras["icon_custom_emoji_id"] = emoji_id
        text = text.split(" ", 1)[1]  # обычный эмодзи в подписи заменяется анимированным
    return InlineKeyboardButton(text=text, callback_data=data, **extras)


def all_buttons() -> list[tuple[str, str]]:
    """Все кнопки меню: (callback_data, подпись) — для выбора значков."""
    sections = [(f"sec:{key}", title) for key, (title, _, _) in SECTIONS.items()]
    items = [(f"run:{c}", ITEMS[c][0]) for _, _, commands in SECTIONS.values() for c in commands]
    return sections + items + [("sec:home", "⬅️ Все разделы")]


def sections_keyboard() -> InlineKeyboardMarkup:
    buttons = [button(title, f"sec:{key}", style) for key, (title, style, _) in SECTIONS.items()]
    return InlineKeyboardMarkup(inline_keyboard=[buttons[:2], buttons[2:]])


def section_view(key: str) -> tuple[str, InlineKeyboardMarkup]:
    title, style, commands = SECTIONS[key]
    text = title + "\n\n" + "\n".join(f"/{c} — {ITEMS[c][1]}" for c in commands)
    rows = [[button(ITEMS[c][0], f"run:{c}", style)] for c in commands]
    rows.append([button("⬅️ Все разделы", "sec:home")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def register(dp, starters: dict):
    @dp.callback_query(F.data.startswith("sec:"))
    async def open_section(callback: CallbackQuery):
        await callback.answer()
        key = callback.data.split(":", 1)[1]
        if not isinstance(callback.message, Message):  # очень старое сообщение изменить нельзя
            return await callback.bot.send_message(callback.from_user.id, "Выберите раздел:",
                                                   reply_markup=sections_keyboard())
        if key in SECTIONS:
            text, markup = section_view(key)
        else:
            text, markup = "Выберите раздел:", sections_keyboard()
        await callback.message.edit_text(text, reply_markup=markup)

    @dp.callback_query(F.data.startswith("run:"))
    async def run(callback: CallbackQuery, state: FSMContext):
        await callback.answer()
        command = callback.data.split(":", 1)[1]
        if command not in starters or not isinstance(callback.message, Message):
            return await callback.bot.send_message(callback.from_user.id, "Отправьте /start, чтобы открыть меню.")
        # запускаем расчёт от имени нажавшего, а не бота, отправившего сообщение с кнопками
        message = callback.message.model_copy(update={"from_user": callback.from_user}).as_(callback.bot)
        await starters[command](message, state)
