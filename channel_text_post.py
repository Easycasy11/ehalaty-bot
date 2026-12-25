"""One text post to the owner's channel, exactly as given.

Resolves the handle first and refuses if it lands anywhere else, so a post can
never go to the wrong channel. The text is taken verbatim from TEXT, with the
two characters \n standing for a line break (so it survives a workflow input).
It prints the message id and the chat the post landed in.

Run by .github/workflows/channel-post-text.yml (dispatch only):

    CHANNEL=@Easycash26 TEXT='line one\\nline two' python3 channel_text_post.py
"""
import os
import sys

import requests

import bot

CHANNEL = (os.environ.get("CHANNEL") or "@Easycash26").strip()


def main():
    text = (os.environ.get("TEXT") or "").replace("\\n", "\n").strip()
    if not text:
        print("TEXT is required")
        return 1
    chat = bot.call("getChat", chat_id=CHANNEL) or {}
    if not chat.get("id"):
        print("could not resolve %s: %s" % (CHANNEL, chat))
        return 1
    username = (chat.get("username") or "").lower()
    print("resolved: id=%s type=%s title=%r username=@%s"
          % (chat.get("id"), chat.get("type"), chat.get("title"), username))
    if CHANNEL.startswith("@") and username != CHANNEL.lstrip("@").lower():
        print("refusing: that handle resolved to a different chat")
        return 1
    print("----- text (%d chars) -----\n%s\n---------------------------" % (len(text), text))
    response = requests.post(bot.API + "sendMessage",
                             data={"chat_id": chat["id"], "text": text,
                                   "disable_web_page_preview": "true"},
                             timeout=60)
    data = response.json()
    print("telegram ok:", data.get("ok"), data.get("description") or "")
    if not data.get("ok"):
        return 1
    result = data.get("result") or {}
    landed = result.get("chat") or {}
    print("message_id:", result.get("message_id"))
    print("landed in: id=%s title=%r username=@%s"
          % (landed.get("id"), landed.get("title"), landed.get("username")))
    print("text length as stored:", len(result.get("text") or ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
