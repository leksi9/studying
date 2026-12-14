"""Решающий тест кнопок: шлёт кнопку «Тест», 5 минут каждые 3 с смотрит очередь двумя способами,
ничего не подтверждая. Пишет время, n, id апдейтов и ошибки."""
import json, os, sys, time, urllib.request, urllib.parse, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import tg
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]; ADMIN = os.environ["TELEGRAM_ADMIN_ID"]
def plain(method, **params):
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                    urllib.parse.urlencode(params).encode(), timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}") | {"http": e.code}
    except Exception as e:
        return {"err": repr(e)}
def ids(r):
    return [(u["update_id"], u.get("callback_query", {}).get("data")) for u in (r.get("result") or [])]
print("bot:", plain("getMe").get("result", {}).get("username"))
print("webhook:", plain("getWebhookInfo").get("result"))
print("до теста в очереди:", ids(plain("getUpdates", timeout=0, limit=100)))
m = plain("sendMessage", chat_id=ADMIN, text="🔧 Проверка кнопок: нажми «Тест» (один раз).",
          reply_markup=json.dumps({"inline_keyboard": [[{"text": "🔧 Тест", "callback_data": "diagtest"}]]}))
print("sent:", m.get("ok"), m.get("description"))
last = None
end = time.time() + 720
while time.time() < end:
    a = plain("getUpdates", timeout=0, limit=100, allowed_updates=json.dumps(["callback_query"]))
    try:
        b = tg("getUpdates", {"timeout": 0, "limit": 100, "allowed_updates": json.dumps(["callback_query"])})
    except Exception as e:
        b = {"err": repr(e)}
    line = f"plain ok={a.get('ok')} http={a.get('http')} err={a.get('err')} ids={ids(a)} | как_poll ok={b.get('ok')} err={b.get('err')} ids={ids(b)}"
    if line != last:
        print(time.strftime("%H:%M:%S"), line, flush=True)
        last = line
        for u in a.get("result") or []:
            cq = u.get("callback_query", {})
            if cq.get("data") == "diagtest":
                plain("answerCallbackQuery", callback_query_id=cq["id"], text="✅ Нажатие дошло до бота")
    time.sleep(3)
print("конец", time.strftime("%H:%M:%S"))
