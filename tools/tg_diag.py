"""Разовая диагностика бота: вебхук и ожидающие апдейты (ничего не подтверждает и не публикует)."""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tg_publish import tg, load_state

me = tg("getMe", {"_": "1"})["result"]
print("bot:", me.get("username"))
wh = tg("getWebhookInfo", {"_": "1"})["result"]
print("webhook url set:", bool(wh.get("url")), "| pending_update_count:", wh.get("pending_update_count"),
      "| last_error:", wh.get("last_error_message"), "| allowed_updates:", wh.get("allowed_updates"))
st = load_state()
print("state offset:", st["offset"], "| pending previews:", len(st["pending"]))
try:
    res = tg("getUpdates", {"timeout": 0, "limit": 100})  # без offset — ничего не подтверждает
    ups = res["result"]
    print("updates waiting:", len(ups))
    for u in ups[-10:]:
        cq = u.get("callback_query")
        kind = [k for k in u if k != "update_id"]
        print(" ", u["update_id"], kind, (cq or {}).get("data"), "from_admin:",
              str((cq or {}).get("from", {}).get("id")) == str(os.environ["TELEGRAM_ADMIN_ID"]) if cq else "")
except Exception as e:
    print("getUpdates error:", e)
