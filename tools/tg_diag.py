"""Живой тест кнопки: шлёт админу сообщение с кнопкой «Тест» и ~3 мин ждёт нажатия (long polling)."""
import json, os, time, urllib.request, urllib.parse, urllib.error
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]; ADMIN = os.environ["TELEGRAM_ADMIN_ID"]
def call(method, http_timeout=30, **params):
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                    urllib.parse.urlencode(params).encode(), timeout=http_timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}") | {"http": e.code}
print("bot:", call("getMe")["result"]["username"])
wh = call("getWebhookInfo")["result"]; print("webhook set:", bool(wh.get("url")), "pending:", wh.get("pending_update_count"))
m = call("sendMessage", chat_id=ADMIN, text="🔧 Проверка кнопок: нажми «Тест» в течение 3 минут.",
         reply_markup=json.dumps({"inline_keyboard": [[{"text": "🔧 Тест", "callback_data": "diagtest"}]]}))
print("sent:", m.get("ok"), m.get("description"))
end = time.time() + 180; got = False
while time.time() < end and not got:
    r = call("getUpdates", 60, timeout=25, allowed_updates=json.dumps(["callback_query"]))
    print(time.strftime("%H:%M:%S"), "ok", r.get("ok"), r.get("http"), r.get("description"), "n", len(r.get("result") or []))
    for u in r.get("result") or []:
        cq = u.get("callback_query", {})
        print("   update", u["update_id"], "data", cq.get("data"))
        if cq.get("data") == "diagtest":
            got = True
            print("answer:", call("answerCallbackQuery", callback_query_id=cq["id"], text="✅ Кнопки работают").get("ok"))
            call("getUpdates", offset=u["update_id"] + 1, timeout=0, limit=1)  # подтвердить только тестовое
print("RESULT:", "нажатие дошло" if got else "нажатие НЕ дошло")
