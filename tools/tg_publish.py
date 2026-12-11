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
    t = {"konspekt": ["#конспект"], "kartochki": ["#карточки"], "dz": ["#дз"], "variant": ["#вариант"], "kr": ["#контрольная"]}[item["kind"]]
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
    tg("sendPhoto", {"chat_id": chat_id, "caption": post["caption"]},
       {"photo": ("cover.jpg", (OUT / post["cover"]).read_bytes())})
    tg("sendDocument", {"chat_id": chat_id},
       {"document": (post["filename"], (OUT / post["file"]).read_bytes())})


# ---------- команды ----------

def load_state():
    return json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"published": []}


def set_output(key, value):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as f:
            f.write(f"{key}={value}\n")
    print(f"{key}={value}")


def prepare():
    published = set(load_state()["published"])
    catalog = parse_catalog()
    new = [it for p, it in catalog.items() if p not in published and (ROOT / p).exists()]
    for p in sorted(set(str(x.relative_to(ROOT)) for x in list((ROOT / "docs").glob("*.pdf"))
                        + list((ROOT / "dz").glob("*.pdf")) + list((ROOT / "t").glob("*/kartochki.pdf"))
                        + list((ROOT / "oge").glob("*.pdf")))):
        if p not in published and p not in catalog:
            print(f"Пропускаю {p}: нет описания в каталоге (index.html / dz/index.html)")
    if not new:
        set_output("count", 0)
        return
    batch, rest = new[:MAX_PER_RUN], new[MAX_PER_RUN:]
    OUT.mkdir(exist_ok=True)
    posts = []
    for i, it in enumerate(batch):
        cover, file = f"cover-{i}.jpg", f"file-{i}.pdf"
        render_cover(ROOT / it["pdf"], OUT / cover)
        (OUT / file).write_bytes((ROOT / it["pdf"]).read_bytes())
        filename = Path(it["pdf"]).name if it["kind"] != "kartochki" else f"kartochki-{Path(it['pdf']).parent.name}.pdf"
        posts.append(dict(pdf=it["pdf"], caption=build_caption(it), cover=cover, file=file, filename=filename))
    (OUT / "manifest.json").write_text(json.dumps(posts, ensure_ascii=False, indent=1), encoding="utf-8")

    admin = os.environ["TELEGRAM_ADMIN_ID"]
    tg("sendMessage", {"chat_id": admin, "text": f"Новые материалы для канала: {len(posts)}. Превью ниже ↓"})
    for post in posts:
        send_post(admin, post)
    note = f"\n\nЕщё {len(rest)} материалов будут в следующей пачке." if rest else ""
    tg("sendMessage", {"chat_id": admin,
                       "text": "Всё верно? Открой ссылку → Review deployments → Approve, и посты уйдут в канал. "
                               "Reject — ничего не публиковать." + note + "\n\n" + os.environ.get("RUN_URL", "")})
    set_output("count", len(posts))


def publish():
    posts = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
    state = load_state()
    channel = os.environ["TELEGRAM_CHANNEL_ID"]
    for post in posts:
        send_post(channel, post)
        state["published"].append(post["pdf"])
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Опубликовано: {post['pdf']}")


def init_state():
    """Отметить всё, что уже есть в каталоге, как опубликованное."""
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps({"published": sorted(parse_catalog())}, ensure_ascii=False, indent=1), encoding="utf-8")


def preview():
    """Локальная проверка: печатает подписи для всего каталога."""
    for it in parse_catalog().values():
        print(build_caption(it), "\n" + "-" * 40)


if __name__ == "__main__":
    {"prepare": prepare, "publish": publish, "init-state": init_state, "preview": preview}[sys.argv[1]]()
