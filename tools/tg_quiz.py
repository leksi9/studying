"""Викторины в Telegram-канал по расписанию.

Банк лежит в ветке tg-state (state/quiz-bank.json), а не в main: main — это сайт,
а ответы на сайт не выкладываются. Опубликованные id — в state/quiz-posted.json.
Запускается из .github/workflows/quiz.yml.
"""
import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import tg  # noqa: E402  (тот же клиент с повторами)

STATE = Path(__file__).resolve().parent.parent / "state"
BANK = STATE / "quiz-bank.json"
POSTED = STATE / "quiz-posted.json"
WARN_LEFT = 3


def main():
    bank = json.loads(BANK.read_text(encoding="utf-8"))
    posted = json.loads(POSTED.read_text(encoding="utf-8")) if POSTED.exists() else []
    left = [q for q in bank if q["id"] not in posted]
    admin = os.environ["TELEGRAM_ADMIN_ID"]
    if not left:
        tg("sendMessage", {"chat_id": admin, "text": "Банк викторин закончился — пора пополнить."})
        return
    q = left[0]
    # Перемешиваем варианты, чтобы верный ответ не стоял всегда первым.
    order = list(range(len(q["options"])))
    random.Random(q["id"]).shuffle(order)
    options = [q["options"][i] for i in order]
    tg("sendPoll", {
        "chat_id": os.environ["TELEGRAM_CHANNEL_ID"],
        "question": q["question"],
        "options": json.dumps(options, ensure_ascii=False),
        "type": "quiz",
        "is_anonymous": "true",
        "correct_option_id": str(order.index(q["correct"])),
        "explanation": q["explanation"],
    })
    posted.append(q["id"])
    POSTED.write_text(json.dumps(posted), encoding="utf-8")
    print(f"Опубликована викторина {q['id']}: {q['topic']}")
    if len(left) - 1 <= WARN_LEFT:
        tg("sendMessage", {"chat_id": admin,
                           "text": f"В банке викторин осталось {len(left) - 1}. Пора пополнить."})


if __name__ == "__main__":
    main()
