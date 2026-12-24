"""Тексты: шаблонный прогноз и (если задан ключ API) развёрнутый прогноз от Claude."""
import json
import os

HOUSES = {
    1: ("вы сами, внешность, новые начинания", "проявляться и начинать своё"),
    2: ("деньги, доходы и самооценка", "разобрать бюджет и ценить свой труд"),
    3: ("общение, учёба, документы, поездки рядом", "писать, договариваться, учиться"),
    4: ("дом, семья, жильё", "заняться домом и близкими"),
    5: ("любовь, дети, творчество, отдых", "дать себе радоваться и творить"),
    6: ("работа, рутина, самочувствие", "навести порядок в режиме и делах"),
    7: ("партнёрство, брак, договоры", "слушать партнёра и оговаривать условия"),
    8: ("перемены, общие финансы, кредиты", "закрывать долги и отпускать лишнее"),
    9: ("путешествия, образование, мировоззрение", "расширять горизонты"),
    10: ("карьера, статус, цели", "брать ответственность и заявлять о себе"),
    11: ("друзья, команды, планы на будущее", "искать единомышленников"),
    12: ("уединение, отдых, завершение циклов", "замедлиться и восстановиться"),
}
PLANET_TONE = {"Юпитер": "рост и возможности", "Сатурн": "проверка на прочность",
               "Уран": "неожиданные повороты", "Нептун": "вдохновение и туман",
               "Плутон": "глубокая трансформация", "Марс": "энергия и напор"}
ASPECT_TONE = {"соединение": "тема выходит на первый план", "секстиль": "есть шанс, если сделать шаг",
               "трин": "идёт легко, используйте это", "квадрат": "напряжение, нужны усилия",
               "оппозиция": "потребуется найти баланс с другими"}
DISCLAIMER = "Астрологический прогноз — для размышления и развлечения, не основание для медицинских, финансовых и юридических решений."


def d(x):
    return x.strftime("%d.%m.%Y")


def template_forecast(c: dict) -> str:
    out = [f"☀️ Соляр {c['year']}–{c['year'] + 1}",
           f"Момент соляра: {c['moment']:%d.%m.%Y %H:%M}" if c["time_known"]
           else "Время рождения неизвестно: прогноз упрощённый, дома считаются от знака Солнца."]
    if c["time_known"]:
        h = c["asc_in_natal_house"]
        out.append(f"Асцендент: {c['asc']}, {'во' if h == 2 else 'в'} {h}-м натальном доме. Лейтмотив года: {HOUSES[h][0]}.")
        sun = c["planets"]["Солнце"]["house"]
        moon = c["planets"]["Луна"]["house"]
        out.append(f"Солнце {'во' if sun == 2 else 'в'} {sun}-м доме: главные усилия — {HOUSES[sun][0]}.")
        out.append(f"Луна {'во' if moon == 2 else 'в'} {moon}-м доме: эмоции года — {HOUSES[moon][0]}.")
    for i, m in enumerate(c["months"], 1):
        h = m["houses"]
        lines = [f"\n📅 Месяц {i}: {d(m['from'])} — {d(m['to'])}",
                 f"Фокус: {HOUSES[h['Солнце']][0]}. Стоит {HOUSES[h['Солнце']][1]}.",
                 f"Отношения и удовольствия: {HOUSES[h['Венера']][0]}.",
                 f"Куда уходит энергия: {HOUSES[h['Марс']][0]}.",
                 f"Мысли и переговоры: {HOUSES[h['Меркурий']][0]}."]
        if m["mercury_retro"]:
            lines.append("В этом периоде есть ретроградный Меркурий: перепроверяйте документы и договорённости.")
        for a in m["aspects"][:3]:
            lines.append(f"• около {d(a['date'])}: {a['planet']}, {a['aspect']} ({a['target']}) — "
                         f"{PLANET_TONE[a['planet']]}; {ASPECT_TONE[a['aspect']]}.")
        out.append("\n".join(lines))
    out.append("\n" + DISCLAIMER)
    return "\n".join(out)


SYSTEM = """Ты астролог, пишешь прогноз по соляру на русском языке. Опирайся только на переданные расчёты, положения не выдумывай.
Структура: общая картина года (ключевые темы), затем все 12 месяцев с датами: главное, работа и деньги, отношения, самочувствие в общих чертах, совет.
Тон тёплый и конкретный, без фатализма: не предсказывай смерть, болезни, катастрофы и не советуй конкретных финансовых или медицинских действий.
Обычный текст без markdown."""


async def forecast(calc: dict) -> str:
    if not os.getenv("ANTHROPIC_API_KEY"):
        return template_forecast(calc)
    try:
        from anthropic import AsyncAnthropic
        payload = json.dumps({k: v for k, v in calc.items() if k != "moment_jd"},
                             ensure_ascii=False, default=str)
        async with AsyncAnthropic() as client:
            async with client.messages.stream(
                model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-6"),
                max_tokens=16000, system=SYSTEM,
                messages=[{"role": "user", "content": payload}],
            ) as stream:
                msg = await stream.get_final_message()
        text = "".join(b.text for b in msg.content if b.type == "text")
        if msg.stop_reason != "end_turn" or not text:
            raise RuntimeError(f"неполный ответ: {msg.stop_reason}")
        return text + "\n\n" + DISCLAIMER
    except Exception:
        import logging
        logging.exception("Claude API недоступен, отдаю шаблонный прогноз")
        return template_forecast(calc)
