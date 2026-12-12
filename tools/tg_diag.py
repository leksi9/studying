"""Разовая диагностика: токен рабочий? есть ли ожидающие нажатия (без подтверждения)."""
import json, os, urllib.request, urllib.parse
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
def call(method, **params):
    with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}",
                                urllib.parse.urlencode(params).encode(), timeout=30) as r:
        return json.load(r)
print("bot:", call("getMe")["result"]["username"])
print("pending:", call("getWebhookInfo")["result"].get("pending_update_count"))
