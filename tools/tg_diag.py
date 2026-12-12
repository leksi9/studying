"""Разовая диагностика: есть ли другой процесс, который держит long-polling этого бота."""
import json, os, sys, urllib.request, urllib.error, urllib.parse, time
TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
def call(method, **params):
    data = urllib.parse.urlencode(params).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/{method}", data, timeout=70) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return json.loads(e.read() or b"{}") | {"http": e.code}
print("webhook:", {k: v for k, v in call("getWebhookInfo")["result"].items() if k != "url"})
for i in range(4):
    t = time.time()
    r = call("getUpdates", timeout=25, limit=1, allowed_updates=json.dumps(["callback_query"]))
    print(f"try {i}: {time.time()-t:.1f}s ok={r.get('ok')} http={r.get('http')} desc={r.get('description')} n={len(r.get('result') or [])}")
    time.sleep(2)
