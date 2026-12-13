"""Обратный отсчёт до ОГЭ в Telegram-канал.

Запускается каждый день из .github/workflows/countdown.yml, но пост выходит:
  • по понедельникам — «до ОГЭ осталось N дней»;
  • каждый день за последние 7 дней до экзамена;
  • в день экзамена — пожелание удачи.
После экзамена молчит. Состояние не нужно — всё считается от даты.

Пока расписание — проект (CONFIRMED = False), в первый понедельник месяца
бот пишет админу в личку: проверь, утвердили ли даты.
"""
import datetime as dt
import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import STATE, parse_catalog, tg  # noqa: E402
import json

# Проект расписания ОГЭ-2027 (Минпросвещения и Рособрнадзор, окт. 2026).
# Когда приказ утвердят — сверить дату и поставить CONFIRMED = True.
EXAM = {"name": "ОГЭ по математике", "date": dt.date(2027, 6, 2), "tags": "#огэ #математика"}
CONFIRMED = False
FINAL_DAYS = 7

MSK = dt.timezone(dt.timedelta(hours=3))


def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря"]


def human_date(d):
    return f"{d.day} {MONTHS[d.month - 1]}"


def post_text(days, today):
    name, date, tags = EXAM["name"], EXAM["date"], EXAM["tags"]
    if days == 0:
        return (f"🍀 <b>Сегодня {name}!</b>\n\n"
                "Паспорт, чёрная гелевая ручка, вода — и спокойно. "
                "Сначала решай то, в чём уверен, к сложному возвращайся потом. Удачи!\n\n" + tags)
    weeks = days // 7
    head = f"⏳ <b>До {name} — {days} {plural(days, 'день', 'дня', 'дней')}</b>"
    lines = [head, f"Экзамен — {human_date(date)}" + ("" if CONFIRMED else " (по проекту расписания)") + "."]
    if days == 1:
        lines.append("\nЗавтра! Сегодня — лёгкое повторение и нормальный сон, новые темы уже не нужны.")
    elif days <= FINAL_DAYS:
        lines.append("\nФинишная прямая: каждый день по одному варианту на время и разбор ошибок.")
    elif weeks >= 1:
        lines.append(f"\nЭто {weeks} {plural(weeks, 'неделя', 'недели', 'недель')}. "
                     "Хороший момент решить один вариант на время и посмотреть, где теряются баллы.")
    nxt = coming_next(today)
    if nxt:
        lines.append(f"\n👇 Следом — {nxt}")
    lines.append(f"\n{tags}")
    return "\n".join(lines)


def coming_next(today):
    """Что из очереди отложенных публикаций выйдет сегодня (для анонса в конце поста)."""
    try:
        st = json.loads(STATE.read_text(encoding="utf-8"))
        catalog = parse_catalog()
    except Exception:
        return None
    titles = []
    for x in sorted(st.get("scheduled", []), key=lambda x: x["at"]):
        if x["at"][:10] == today.isoformat() and x["pdf"] in catalog:
            it = catalog[x["pdf"]]
            prefix = {"nomer": "разбор ОГЭ по номерам", "ege-nomer": "разбор ЕГЭ по номерам"}.get(it["kind"], "")
            titles.append(f"{prefix}: <b>{html.escape(it['title'])}</b>" if prefix else f"<b>{html.escape(it['title'])}</b>")
    return "; ".join(titles) or None


def main():
    today = dt.datetime.now(MSK).date()
    if os.environ.get("COUNTDOWN_DATE"):  # для проверки: COUNTDOWN_DATE=2027-05-31
        today = dt.date.fromisoformat(os.environ["COUNTDOWN_DATE"])
    days = (EXAM["date"] - today).days
    is_monday = today.weekday() == 0
    force = os.environ.get("COUNTDOWN_FORCE") == "1"

    if days < 0:
        print("Экзамен прошёл — отсчёт закончен. Обнови EXAM в tools/tg_countdown.py.")
        return
    if is_monday or days <= FINAL_DAYS or force:
        text = post_text(days, today)
        if os.environ.get("COUNTDOWN_DRY") == "1":
            print(text)
        else:
            tg("sendMessage", {"chat_id": os.environ["TELEGRAM_CHANNEL_ID"], "text": text,
                               "parse_mode": "HTML", "disable_web_page_preview": "true"})
            print(f"Отсчёт опубликован: {days} дн.")
    else:
        print(f"Сегодня не день отсчёта ({days} дн. до экзамена).")

    if not CONFIRMED and is_monday and today.day <= 7 and os.environ.get("COUNTDOWN_DRY") != "1":
        tg("sendMessage", {"chat_id": os.environ["TELEGRAM_ADMIN_ID"],
                           "text": (f"Напоминание: дата «{EXAM['name']}» ({human_date(EXAM['date'])}) — "
                                    "по проекту расписания. Проверь, утвердили ли приказ, и если да — "
                                    "поставь CONFIRMED = True в tools/tg_countdown.py.")})


if __name__ == "__main__":
    main()
