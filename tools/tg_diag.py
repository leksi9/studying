"""Разово: выбросить накопившиеся нажатия (подтвердить без выполнения)."""
import json, os, urllib.request, urllib.parse
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
def call(method, **params):
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                urllib.parse.urlencode(params).encode(), timeout=30) as r:
        return json.load(r)
r = call("getUpdates", timeout=0, limit=100)
ups = r["result"]
print("в очереди:", len(ups), [(u["update_id"], u.get("callback_query", {}).get("data")) for u in ups])
if ups:
    call("getUpdates", offset=ups[-1]["update_id"] + 1, timeout=0, limit=1)
print("после очистки:", len(call("getUpdates", timeout=0, limit=100)["result"]))
