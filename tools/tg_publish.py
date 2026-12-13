"""Публикация новых материалов в Telegram-канал.

prepare — ищет PDF, которых нет в state/published.json, рендерит обложки,
          собирает подписи и шлёт превью админу в личку.
publish — публикует подготовленные посты в канал и обновляет state/published.json.

Запускается из .github/workflows/telegram.yml.
"""
import html
import json
import os
import re
import sys
import time
import uuid
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "published.json"
OUT = ROOT / "out"
SITE = "https://leksi9.github.io/studying/"
MAX_PER_RUN = 5
CAPTION_LIMIT = 1024

SUBJECTS = {
    "геометрия": ["#математика", "#геометрия"],
    "алгебра": ["#математика", "#алгебра"],
    "физика": ["#физика"],
    "информатика": ["#информатика"],
}


# ---------- каталог ----------

def clean(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def parse_catalog():
    """Конспекты и карточки из index.html, ДЗ из dz/index.html."""
    items = {}
    s = (ROOT / "index.html").read_text(encoding="utf-8")
    subject, grade = "", ""
    token = re.compile(
        r'<h2[^>]*class="subj"[^>]*>(?P<subj>.*?)</h2>'
        r'|<h3>(?P<grade>.*?)</h3>'
        r'|<a class="tile[^"]*"[^>]*href="(?P<href>[^"]+)"[^>]*>(?P<body>.*?)</a>',
        re.S,
    )
    for m in token.finditer(s):
        if m.group("subj") is not None:
            subject = clean(m.group("subj")).lower()
        elif m.group("grade") is not None:
            grade = clean(m.group("grade"))
        else:
            body = m.group("body")
            get = lambda cls: clean((re.search(rf'class="{cls}">(.*?)</div>', body, re.S) or [None, ""])[1])
            href = m.group("href")
            if href.startswith("oge/") and href.endswith(".pdf"):
                kind, pdf, page = "variant", href, None
            elif href.startswith("oge-n/") and href.endswith(".pdf"):
                kind, pdf, page = "nomer", href, None
            elif href.startswith("ege-n/") and href.endswith(".pdf"):
                kind, pdf, page = "ege-nomer", href, None
            elif href.startswith("kr/") and href.endswith(".pdf"):
                kind, pdf, page = "kr", href, None
            elif href.endswith(".pdf"):
                kind, pdf, page = "konspekt", href, None
            elif href.startswith("t/") and href.endswith("index.html"):
                kind, pdf, page = "kartochki", href.replace("index.html", "kartochki.pdf"), SITE + href.replace("index.html", "")
            else:
                continue
            items[pdf] = dict(kind=kind, pdf=pdf, page=page, subject=subject, grade=grade,
                              meta=get("kind"), title=get("tt"), desc=get("tl"))
    d = (ROOT / "dz" / "index.html").read_text(encoding="utf-8")
    for m in re.finditer(r'<div class="hw" id="([^"]+)">(.*?)<div class="btns">', d, re.S):
        hid, body = m.groups()
        tt = clean((re.search(r'class="tt">(.*?)</div>', body, re.S) or [None, ""])[1])
        tl = clean((re.search(r'class="tl">(.*?)</div>', body, re.S) or [None, ""])[1])
        pdf = f"dz/{hid}.pdf"
        items[pdf] = dict(kind="dz", pdf=pdf, page=None, subject="", grade=tl.split("·")[0].strip(),
                          meta=tl, title=tt, desc="")
    return items


# ---------- подписи ----------

def grade_numbers(text):
    nums = set()
    for a, b in re.findall(r"(\d+)\s*[–-]\s*(\d+)", text):
        nums.update(range(int(a), int(b) + 1))
    text = re.sub(r"(\d+)\s*[–-]\s*(\d+)", " ", text)
    nums.update(int(n) for n in re.findall(r"\d+", text))
    return sorted(n for n in nums if 5 <= n <= 11)


def split_grade(desc, fallback):
    """'8 и 10–11 класс: признаки, …' → ('8 и 10–11 класс', 'признаки, …')."""
    m = re.match(r"^([\d\s–\-и,]+класс)\s*:\s*(.*)$", desc)
    if m:
        return m.group(1), m.group(2)
    return fallback, desc


def tags(item, grade_text):
    t = {"konspekt": ["#конспект"], "kartochki": ["#карточки"], "dz": ["#дз"], "variant": ["#вариант"], "kr": ["#контрольная"], "nomer": ["#огэпономерам"], "ege-nomer": ["#егэпономерам"]}[item["kind"]]
    t += SUBJECTS.get(item["subject"], ["#математика"])
    nums = grade_numbers(grade_text)
    t += [f"#{n}класс" for n in nums]
    if any(n in (8, 9) for n in nums):
        t.append("#огэ")
    if any(n in (10, 11) for n in nums):
        t.append("#егэ")
    return " ".join(dict.fromkeys(t))


def sentence(text):
    text = text.strip().rstrip(".")
    return (text[:1].upper() + text[1:] + ".") if text else ""


def build_caption(item):
    pdf_line = "📎 PDF — сообщением ниже ↓"
    if item["kind"] == "konspekt":
        grade, content = split_grade(item["desc"], item["grade"])
        counts = ""
        m = re.search(r";\s*([^;]*\d+\s+пример[^;]*)$", content)
        if m:
            counts, content = m.group(1), content[: m.start()]
        pages = re.search(r"(\d+)\s*стр", item["meta"])
        inside = []
        if counts:
            inside.append("Внутри: " + counts.strip() + ".")
        if pages:
            inside.append(f"{pages.group(1)} стр.")
        parts = [f"{item['title']} — конспект", sentence(content), " ".join(inside) + f"\n{grade}".rstrip()]
    elif item["kind"] == "variant":
        grade, content = split_grade(item["desc"], item["grade"])
        pages = re.search(r"(\d+)\s*стр", item["meta"])
        parts = [f"ОГЭ по математике — {item['title'][:1].lower() + item['title'][1:]}",
                 sentence(content) + (f" {pages.group(1)} стр., можно распечатать и решать на время." if pages else ""),
                 grade]
    elif item["kind"] == "nomer":
        grade, content = split_grade(item["desc"], item["grade"])
        pages = re.search(r"(\d+)\s*стр", item["meta"])
        parts = [f"🎯 ОГЭ по номерам — {item['title']}",
                 sentence(content) + (f" {pages.group(1)} стр." if pages else ""),
                 grade]
    elif item["kind"] == "ege-nomer":
        grade, content = split_grade(item["desc"], item["grade"])
        pages = re.search(r"(\d+)\s*стр", item["meta"])
        parts = [f"🎯 ЕГЭ профиль по номерам — {item['title']}",
                 sentence(content) + (f" {pages.group(1)} стр." if pages else ""),
                 grade]
    elif item["kind"] == "kr":
        grade, content = split_grade(item["desc"], item["grade"])
        pages = re.search(r"(\d+)\s*стр", item["meta"])
        parts = [f"Контрольная работа: {item['title']}",
                 sentence(content) + (f" {pages.group(1)} стр., можно распечатать." if pages else ""),
                 grade]
    elif item["kind"] == "kartochki":
        grade = item["grade"]
        n = re.search(r"(\d+)\s*шт", item["meta"])
        head = f"{n.group(1)} карточек: " if n else ""
        desc = item["desc"]
        body = head + (desc[:1].lower() + desc[1:] if head else desc)
        parts = [f"{item['title']} — карточки", sentence(body), f"Листать онлайн: {item['page']}\n{grade}"]
    else:
        grade = item["grade"]
        pages = re.search(r"PDF,\s*([^·]+)$", item["meta"])
        size = pages.group(1).strip() if pages else ""
        parts = [f"ДЗ: {item['title']}",
                 sentence(f"{size}: шпаргалка с формулами и задачи. Можно распечатать и решать прямо на листе" if size
                          else "Шпаргалка с формулами и задачи. Можно распечатать и решать прямо на листе"),
                 grade]
    tail = [pdf_line, tags(item, grade)]
    text = "\n\n".join(p for p in parts + tail if p)
    if len(text) > CAPTION_LIMIT:  # обрезаем описание, а не теги
        extra = len(text) - CAPTION_LIMIT + 1
        parts[1] = parts[1][: max(0, len(parts[1]) - extra)].rstrip() + "…"
        text = "\n\n".join(p for p in parts + tail if p)
    return text


# ---------- обложка ----------

def render_cover(pdf_path, out_path):
    import pypdfium2 as pdfium
    page = pdfium.PdfDocument(str(pdf_path))[0]
    w, h = page.get_size()
    scale = (1300 / w) if w < h else (1600 / w)
    page.render(scale=scale).to_pil().convert("RGB").save(out_path, quality=90)


# ---------- Telegram ----------

def tg(method, fields, files=None):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    boundary = uuid.uuid4().hex
    body = bytearray()
    for k, v in fields.items():
        body += f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    for k, (name, data) in (files or {}).items():
        body += (f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"; filename="{name}"\r\n'
                 f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=bytes(body),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    # Связь с api.telegram.org иногда рвётся (Connection reset) — повторяем с паузой.
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                res = json.load(r)
            break
        except urllib.error.HTTPError as e:
            res = json.loads(e.read() or b"{}")
            wait = res.get("parameters", {}).get("retry_after")
            if e.code == 429 and wait and attempt < 5:
                time.sleep(int(wait) + 1)
                continue
            raise RuntimeError(f"{method}: {e.code} {res}")
        except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
            if attempt == 5:
                raise
            print(f"{method}: {e} — повтор через {3 * 2 ** attempt} с")
            time.sleep(3 * 2 ** attempt)
    if not res.get("ok"):
        raise RuntimeError(f"{method}: {res}")
    time.sleep(1)  # не спамим API: пауза между сообщениями
    return res


def send_post(chat_id, post):
    """Обложка с подписью + PDF. Возвращает message_id обложки (для ссылок в дайджесте)."""
    res = tg("sendPhoto", {"chat_id": chat_id, "caption": post["caption"]},
             {"photo": ("cover.jpg", (OUT / post["cover"]).read_bytes())})
    tg("sendDocument", {"chat_id": chat_id},
       {"document": (post["filename"], (OUT / post["file"]).read_bytes())})
    return res["result"]["message_id"]


# ---------- команды ----------
#
# state/published.json:
#   published — уже в канале; skipped — «Не публиковать»;
#   pending   — превью отправлено админу, ждём кнопку: {id: {"pdf", "chat", "msg"}};
#   offset    — номер следующего апдейта для getUpdates;
#   log       — что и когда вышло в канал: [{"pdf", "kind", "title", "msg", "date"}] (для дайджеста).
# Варианты ОГЭ (kind == "variant") этим ботом не предлагаются — они выходят по расписанию (tg_variants.py).

AUTO_KINDS = {"konspekt", "kartochki", "dz", "kr", "nomer", "ege-nomer"}


def load_state():
    st = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    for k, v in (("published", []), ("skipped", []), ("pending", {}), ("offset", 0), ("log", []), ("scheduled", [])):
        st.setdefault(k, v)
    return st


def save_state(st):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


def short_id(pdf):
    import hashlib
    return hashlib.sha1(pdf.encode()).hexdigest()[:10]


def post_files(item):
    """Обложка + PDF для одного материала (во временной папке out/)."""
    OUT.mkdir(exist_ok=True)
    sid = short_id(item["pdf"])
    cover, file = f"cover-{sid}.jpg", f"file-{sid}.pdf"
    render_cover(ROOT / item["pdf"], OUT / cover)
    (OUT / file).write_bytes((ROOT / item["pdf"]).read_bytes())
    filename = Path(item["pdf"]).name if item["kind"] != "kartochki" else f"kartochki-{Path(item['pdf']).parent.name}.pdf"
    return dict(pdf=item["pdf"], caption=build_caption(item), cover=cover, file=file, filename=filename)


def buttons(sid):
    return json.dumps({"inline_keyboard": [[
        {"text": "✅ Опубликовать", "callback_data": f"p:{sid}"},
        {"text": "⏭ Не публиковать", "callback_data": f"s:{sid}"},
    ]]})


def prepare():
    """Новые материалы → превью админу, под каждым кнопки."""
    st = load_state()
    seen = set(st["published"]) | set(st["skipped"]) | {v["pdf"] for v in st["pending"].values()}
    catalog = parse_catalog()
    new = [it for p, it in catalog.items()
           if it["kind"] in AUTO_KINDS and p not in seen and (ROOT / p).exists()]
    if not new:
        print("Новых материалов нет")
        return
    admin = os.environ["TELEGRAM_ADMIN_ID"]
    tg("sendMessage", {"chat_id": admin,
                       "text": f"Новые материалы: {len(new)}. Под каждым выбери, публиковать ли. "
                               "Отметка появится в течение ~10 минут."})
    for it in new:
        post = post_files(it)
        sid = short_id(it["pdf"])
        tg("sendDocument", {"chat_id": admin}, {"document": (post["filename"], (OUT / post["file"]).read_bytes())})
        res = tg("sendPhoto", {"chat_id": admin, "caption": post["caption"], "reply_markup": buttons(sid)},
                 {"photo": ("cover.jpg", (OUT / post["cover"]).read_bytes())})
        st["pending"][sid] = {"pdf": it["pdf"], "chat": admin, "msg": res["result"]["message_id"]}
        save_state(st)


def mark(entry, text):
    """Убрать кнопки у превью и дописать итог в подпись."""
    try:
        tg("editMessageReplyMarkup", {"chat_id": entry["chat"], "message_id": entry["msg"],
                                      "reply_markup": json.dumps({"inline_keyboard": []})})
        tg("sendMessage", {"chat_id": entry["chat"], "text": text,
                           "reply_parameters": json.dumps({"message_id": entry["msg"]})})
    except Exception as e:  # превью могли удалить — не страшно
        print(f"Не удалось отметить превью: {e}")


def poll():
    """Забрать нажатия кнопок и выполнить их."""
    st = load_state()
    admin = str(os.environ["TELEGRAM_ADMIN_ID"])
    channel = os.environ["TELEGRAM_CHANNEL_ID"]
    # Берём все неподтверждённые апдейты без offset: сохранённый offset мог оказаться больше
    # новых update_id (Telegram иногда начинает нумерацию заново) — тогда нажатия молча терялись.
    publish_due(st)
    res = tg("getUpdates", {"timeout": 0, "limit": 100,
                            "allowed_updates": json.dumps(["callback_query"])})
    print(f"Апдейтов получено: {len(res['result'])}")
    catalog = parse_catalog()
    for upd in res["result"]:
        st["offset"] = upd["update_id"] + 1
        cq = upd.get("callback_query")
        if not cq:
            continue
        try:
            tg("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "Принято"})
        except Exception:
            pass  # запрос мог устареть — это нормально
        if str(cq["from"]["id"]) != admin:
            continue
        action, _, sid = cq.get("data", "").partition(":")
        entry = st["pending"].pop(sid, None)
        if not entry:
            continue
        pdf = entry["pdf"]
        if action == "p" and pdf in catalog and (ROOT / pdf).exists():
            it = catalog[pdf]
            msg = send_post(channel, post_files(it))
            st["published"].append(pdf)
            st["log"].append({"pdf": pdf, "kind": it["kind"], "title": it["title"], "msg": msg,
                              "date": time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3 * 3600))})
            mark(entry, "✅ Опубликовано в канале")
            print(f"Опубликовано: {pdf}")
        elif action == "p":
            mark(entry, "⚠️ Файла больше нет в репозитории — не опубликовано")
        else:
            st["skipped"].append(pdf)
            mark(entry, "⏭ Не публикуем")
            print(f"Пропущено: {pdf}")
    if res["result"]:
        try:  # подтверждаем обработанные, чтобы Telegram их больше не отдавал
            tg("getUpdates", {"offset": res["result"][-1]["update_id"] + 1, "timeout": 0, "limit": 1})
        except Exception as e:
            print("Не удалось подтвердить апдейты:", e)
    save_state(st)


def init_state():
    """Отметить всё, что уже есть в каталоге, как опубликованное."""
    save_state({"published": sorted(parse_catalog())})


def preview():
    """Локальная проверка: печатает подписи для всего каталога."""
    for it in parse_catalog().values():
        print(build_caption(it), "\n" + "-" * 40)


def publish_pdf(st, pdf, catalog=None):
    """Опубликовать PDF в канал, отметить в состоянии и убрать кнопки у его превью."""
    catalog = catalog or parse_catalog()
    if pdf not in catalog or not (ROOT / pdf).exists():
        raise RuntimeError(f"Нет в каталоге сайта: {pdf}")
    it = catalog[pdf]
    msg = send_post(os.environ["TELEGRAM_CHANNEL_ID"], post_files(it))
    if pdf not in st["published"]:
        st["published"].append(pdf)
    st["log"].append({"pdf": pdf, "kind": it["kind"], "title": it["title"], "msg": msg,
                      "date": time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3 * 3600))})
    for sid in [k for k, e in st["pending"].items() if e["pdf"] == pdf]:
        mark(st["pending"].pop(sid), "✅ Опубликовано в канале")
    print(f"Опубликовано: {pdf}")


def publish_now():
    """python tools/tg_publish.py publish <путь.pdf> — опубликовать сразу, без кнопки."""
    st = load_state()
    publish_pdf(st, sys.argv[2].strip())
    save_state(st)


def schedule():
    """python tools/tg_publish.py schedule <путь.pdf> <ГГГГ-ММ-ДДTЧЧ:ММ> — поставить в очередь (время МСК).
    Очередь разбирает poll (каждые 10 минут): файл выйдет при первой проверке после этого времени."""
    pdf, at = sys.argv[2].strip(), sys.argv[3].strip()
    time.strptime(at, "%Y-%m-%dT%H:%M")  # проверка формата
    if pdf not in parse_catalog():
        sys.exit(f"Нет в каталоге сайта: {pdf}")
    st = load_state()
    st["scheduled"] = [x for x in st["scheduled"] if x["pdf"] != pdf] + [{"pdf": pdf, "at": at}]
    save_state(st)
    print(f"Запланировано: {pdf} на {at} МСК")


def publish_due(st):
    """Выпустить из очереди всё, чьё время (МСК) уже наступило."""
    now = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(time.time() + 3 * 3600))
    for item in sorted(st["scheduled"], key=lambda x: x["at"]):
        if item["at"] <= now:
            try:
                publish_pdf(st, item["pdf"])
            except Exception as e:
                print(f"Не удалось опубликовать по расписанию {item['pdf']}: {e}")
                continue
            st["scheduled"].remove(item)
            save_state(st)


if __name__ == "__main__":
    {"prepare": prepare, "poll": poll, "init-state": init_state, "preview": preview, "publish": publish_now, "schedule": schedule}[sys.argv[1]]()
