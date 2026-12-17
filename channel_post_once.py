"""One approved post: the promo image and one caption, to @Easycash26 only.

It resolves the handle first and refuses if it lands anywhere else, sends the
photo with the caption exactly as given, and prints the message id and the chat
it landed in so the result can be checked rather than assumed.

Run by .github/workflows/channel-post.yml (dispatch only).
"""
import sys

import requests

import bot

CHANNEL = "@Easycash26"
CAPTION = "👉 t.me/EhalatyaiBot"
IMAGE = "assets/promo/welcome-1000.jpg"


def main():
    chat = bot.call("getChat", chat_id=CHANNEL) or {}
    if not chat.get("id"):
        print("could not resolve %s: %s" % (CHANNEL, chat))
        return 1
    username = (chat.get("username") or "").lower()
    print("resolved: id=%s type=%s title=%r username=@%s"
          % (chat.get("id"), chat.get("type"), chat.get("title"), username))
    if username != CHANNEL.lstrip("@").lower():
        print("refusing: that handle resolved to a different chat")
        return 1
    with open(IMAGE, "rb") as handle:
        response = requests.post(
            bot.API + "sendPhoto",
            data={"chat_id": chat["id"], "caption": CAPTION},
            files={"photo": handle},
            timeout=90,
        )
    data = response.json()
    print("telegram ok:", data.get("ok"), data.get("description") or "")
    if not data.get("ok"):
        return 1
    result = data.get("result") or {}
    print("message_id:", result.get("message_id"))
    landed = result.get("chat") or {}
    print("landed in: id=%s type=%s title=%r username=@%s"
          % (landed.get("id"), landed.get("type"), landed.get("title"), landed.get("username")))
    print("caption sent:", repr((result.get("caption") or "")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
