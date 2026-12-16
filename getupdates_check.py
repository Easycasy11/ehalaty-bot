"""Is anything actually polling the bot right now?

Calls getUpdates with offset=-1 (returns the newest update without confirming
it) and timeout=0. A running poller makes Telegram answer 409 Conflict; a
silent bot answers with updates. Read-only: nothing is confirmed or consumed.
"""
import json
import os
import urllib.parse
import urllib.request

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def api(method, **params):
    url = "https://api.telegram.org/bot%s/%s?%s" % (TOKEN, method, urllib.parse.urlencode(params))
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.load(exc)
        except Exception:
            return exc.code, {"raw": exc.read()[:200].decode("utf-8", "replace")}


def main():
    status, body = api("getUpdates", offset=-1, timeout=0, limit=1)
    ok = body.get("ok")
    err = body.get("description")
    result = body.get("result")
    print("getUpdates status:", status, "| ok:", ok, "| error:", err,
          "| updates returned:", len(result or []))
    if status == 409:
        print("VERDICT: a poller is alive right now (Telegram refuses a second getUpdates)")
    elif ok:
        print("VERDICT: nothing is polling the bot right now")
        for upd in (result or [])[:1]:
            print("  newest update id:", upd.get("update_id"),
                  "| age hint:", list(upd.keys()))
    else:
        print("VERDICT: unknown")


if __name__ == "__main__":
    main()
