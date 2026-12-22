"""One Telegram Bot API call, printed. Read-only by design.

Used to check a channel the bot was just made admin of: getChat to read its id
and title, getChatMember to prove the bot is really an administrator there.
Run by .github/workflows/tg-call.yml (dispatch only):

    METHOD=getChat PARAMS='{"chat_id": "@Easycash26"}' python3 tg_call.py

Read-only methods are allowed; anything that could send or change something is
refused, so a mistyped dispatch cannot message a member.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
READ_ONLY = {
    "getchat", "getchatmember", "getchatmembercount", "getchatadministrators",
    "getme", "getwebhookinfo", "getupdates", "getuserprofilephotos",
}


def api(method, params):
    url = "https://api.telegram.org/bot%s/%s?%s" % (TOKEN, method, urllib.parse.urlencode(params))
    try:
        with urllib.request.urlopen(url, timeout=25) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.load(exc)
        except Exception:
            return exc.code, {"raw": exc.read()[:400].decode("utf-8", "replace")}


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing")
        return 1
    method = (os.environ.get("METHOD") or "").strip()
    if method.lower() not in READ_ONLY:
        print("refused: %r is not a read-only method" % method)
        return 1
    raw = (os.environ.get("PARAMS") or "").strip() or "{}"
    try:
        params = json.loads(raw)
    except Exception as exc:
        print("PARAMS is not JSON: %s" % exc)
        return 1
    status, body = api(method, params)
    print("method:", method, "| params:", json.dumps(params, ensure_ascii=False))
    print("http:", status, "| ok:", body.get("ok"), "| description:", body.get("description"))
    print(json.dumps(body.get("result"), ensure_ascii=False, indent=2)[:4000])
    return 0 if body.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
