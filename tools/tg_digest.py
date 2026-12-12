"""Еженедельный дайджест: что вышло в канале за неделю — одним постом со ссылками.

Берёт записи из state/published.json → log (их пишет tg_publish.py poll при публикации).
Запускается по воскресеньям из .github/workflows/digest.yml. Если за неделю
ничего не вышло — в канал не пишет, только сообщает админу.
"""
import datetime as dt
import html
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import SITE, STATE, parse_catalog, tg  # noqa: E402

CHANNEL_LINK = "https://t.me/oge_ege_konspekty"
MSK = dt.timezone(dt.timedelta(hours=3))
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря"]
SECTIONS = [  # порядок и заголовки разделов
    ("konspekt", "📘 Конспекты"),
    ("ege-nomer", "🎯 ЕГЭ по номерам"),
    ("nomer", "🎯 ОГЭ по номерам"),
    ("kartochki", "🗂 Карточки"),
    ("dz", "✏️ Домашние задания"),
    ("kr", "📝 Контрольные"),
]


def period(start, end):
    if start.month == end.month:
        return f"{start.day}–{end.day} {MONTHS[end.month - 1]}"
    return f"{start.day} {MONTHS[start.month - 1]} – {end.day} {MONTHS[end.month - 1]}"


def build(entries, catalog, start, end):
    lines = [f"📬 <b>Дайджест недели</b> · {period(start, end)}", ""]
    for kind, head in SECTIONS:
        items = [e for e in entries if e["kind"] == kind]
        if not items:
            continue
        lines.append(f"<b>{head}</b>")
        for e in items:
            grade = catalog.get(e["pdf"], {}).get("grade", "")
            extra = f" · {html.escape(grade)}" if grade else ""
            lines.append(f'• <a href="{CHANNEL_LINK}/{e["msg"]}">{html.escape(e["title"])}</a>{extra}')
        lines.append("")
    lines.append("🧩 Квизы — по вторникам, четвергам и субботам в 17:00.")
    lines.append(f'📚 <a href="{SITE}">Все материалы на сайте</a>')
    lines.append("\n#дайджест")
    return "\n".join(lines)


def main():
    end = dt.datetime.now(MSK).date()
    if os.environ.get("DIGEST_DATE"):  # для проверки
        end = dt.date.fromisoformat(os.environ["DIGEST_DATE"])
    start = end - dt.timedelta(days=6)
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    entries = [e for e in st.get("log", []) if start.isoformat() <= e["date"] <= end.isoformat()]
    dry = os.environ.get("DIGEST_DRY") == "1"

    if not entries:
        msg = f"Дайджест ({period(start, end)}): за неделю в канале не было новых материалов — пост не публикую."
        print(msg)
        if not dry:
            tg("sendMessage", {"chat_id": os.environ["TELEGRAM_ADMIN_ID"], "text": msg})
        return
    text = build(entries, parse_catalog(), start, end)
    if dry:
        print(text)
        return
    tg("sendMessage", {"chat_id": os.environ["TELEGRAM_CHANNEL_ID"], "text": text,
                       "parse_mode": "HTML", "disable_web_page_preview": "true"})
    print(f"Дайджест опубликован: {len(entries)} материалов")


if __name__ == "__main__":
    main()
