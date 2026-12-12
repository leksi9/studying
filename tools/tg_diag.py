"""Разовая диагностика: какие нажатия ждут бота (без подтверждения) — двумя способами запроса."""
import json, os, sys, urllib.request, urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import tg
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
def call(method, **params):
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                urllib.parse.urlencode(params).encode(), timeout=30) as r:
        return json.load(r)
def show(tag, res):
    print(tag, "n =", len(res["result"]))
    for u in res["result"]:
        cq = u.get("callback_query", {})
        print("   id", u["update_id"], "data", cq.get("data"), "admin", str(cq.get("from", {}).get("id")) == os.environ["TELEGRAM_ADMIN_ID"],
              "msg_date", cq.get("message", {}).get("date"))
print("webhook pending:", call("getWebhookInfo")["result"].get("pending_update_count"))
show("urlencoded, без allowed_updates:", call("getUpdates", timeout=0, limit=100))
show("urlencoded, allowed_updates:", call("getUpdates", timeout=0, limit=100, allowed_updates=json.dumps(["callback_query"])))
show("как в poll (multipart):", tg("getUpdates", {"timeout": 0, "limit": 100, "allowed_updates": json.dumps(["callback_query"])}))
