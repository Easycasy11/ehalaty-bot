"""Upload the four channel-post images once and remember their file_ids.

Telegram keeps the file: after one upload the bot can post the same picture by
file_id, which is all the daily post needs. Nothing is posted to any channel
here, and no message is sent anywhere.

Run by .github/workflows/growth-setup.yml (dispatch only).
"""
import os
import sys

import requests

import bot

IMAGES = {
    "offer": "assets/growth/offer.png",
    "tip": "assets/growth/tip.png",
    "top": "assets/growth/top.png",
    "contest": "assets/growth/contest.png",
}


def upload(path):
    """sendPhoto to the admin's own chat, which returns the file_id."""
    admin = bot.store.admin_telegram_id()
    chat_id = admin.get("telegram_id") if isinstance(admin, dict) else admin
    if not chat_id:
        print("no admin chat to upload through")
        return None
    with open(path, "rb") as handle:
        response = requests.post(
            bot.API + "sendPhoto",
            data={"chat_id": chat_id, "caption": ""},
            files={"photo": handle},
            timeout=60,
        )
    data = response.json()
    if not data.get("ok"):
        print("upload failed for %s: %s" % (path, data))
        return None
    sizes = (data.get("result") or {}).get("photo") or []
    return sizes[-1].get("file_id") if sizes else None


def main():
    stored = bot.store.kv_get("growth_images") or {}
    changed = False
    for kind, path in IMAGES.items():
        if stored.get(kind):
            print("%s already uploaded: %s" % (kind, stored[kind]))
            continue
        file_id = upload(path)
        if file_id:
            stored[kind] = file_id
            changed = True
            print("%s uploaded: %s" % (kind, file_id))
    if changed:
        bot.store.kv_set("growth_images", stored)
        print("saved the file_ids in bot_kv.growth_images")
    print("images known:", sorted(stored))
    return 0


if __name__ == "__main__":
    sys.exit(main())
