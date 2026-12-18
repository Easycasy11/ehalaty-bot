"""Send one message from the bot to one member, by their short number.

Dry by default: it prints the member and the exact text and sends nothing.
With APPLY=1 it sends, and prints exactly what Telegram answered.

Run by .github/workflows/notify-member.yml (dispatch only):
    CODE=1003 APPLY=1 python3 notify_member.py
"""
import os
import sys

import requests

import bot

CODE = (os.environ.get("CODE") or "").strip()
APPLY = (os.environ.get("APPLY", "0") or "").lower() in ("1", "true", "yes", "on")
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API = "https://api.telegram.org/bot%s/sendMessage" % TOKEN


def member(store, code):
    return store._one(
        "select p.id, p.member_code, p.display_name, p.points,"
        "       coalesce(p.is_banned, false) as banned, b.telegram_id"
        "  from public.profiles p left join public.bot_links b on b.user_id = p.id"
        " where p.member_code = %s", (int(code),))


def main():
    if not CODE.isdigit():
        print("CODE must be a member number, like 1042")
        return 1
    store = bot._make_store()
    row = member(store, CODE)
    if not row:
        print("member %s: not found" % CODE)
        return 1
    print("member: %s · %s · %s points" % (row["member_code"], row["display_name"], row["points"]))
    if row.get("banned"):
        print("member is banned; nothing sent")
        return 1
    if not row.get("telegram_id"):
        print("member has no Telegram link; nothing sent")
        return 1
    text = (os.environ.get("TEXT") or "").strip()
    if not text:
        print("TEXT is required")
        return 1
    print("----- text -----\n%s\n----------------" % text)
    if not APPLY:
        print("dry run: nothing sent")
        return 0
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing")
        return 1
    r = requests.post(API, json={"chat_id": row["telegram_id"], "text": text,
                                 "parse_mode": "HTML", "disable_web_page_preview": True},
                      timeout=20)
    body = {}
    try:
        body = r.json()
    except Exception:
        body = {}
    if r.status_code == 200:
        print("sent: message_id %s" % (body.get("result") or {}).get("message_id"))
        return 0
    print("NOT sent: %s %s" % (r.status_code, (body.get("description") or r.text or "")[:200]))
    return 1


if __name__ == "__main__":
    sys.exit(main())
