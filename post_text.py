"""Post one exact text file to one channel, and print where it landed.

The text lives in the repo as a file so it goes out exactly as approved, with no
retyping and no escaping. Nothing is sent unless CHAT_ID and TEXT_FILE are both
given, and the result prints the chat, the message id and a link to the post.

Run by .github/workflows/post-text.yml (dispatch only):

    CHAT_ID=-1002842798408 TEXT_FILE=posts/egypt-osint-launch.txt python3 post_text.py
"""
import os
import sys

import bot

MAX = 4096  # Telegram's caption/message limit


def main():
    chat_id = (os.environ.get("CHAT_ID") or "").strip()
    path = (os.environ.get("TEXT_FILE") or "").strip()
    if not chat_id or not path:
        print("nothing to do: CHAT_ID and TEXT_FILE are both required")
        return 1
    if not os.path.exists(path):
        print("no such file:", path)
        return 1
    with open(path, encoding="utf-8") as handle:
        text = handle.read().strip()
    if not text:
        print("the file is empty:", path)
        return 1
    if len(text) > MAX:
        print("refused: %s characters, Telegram allows %s" % (len(text), MAX))
        return 1

    chat = bot.call("getChat", chat_id=chat_id)
    if not chat:
        print("refused: cannot read chat %s (is the bot an admin there?)" % chat_id)
        return 1
    print("target:", chat.get("id"), "|", chat.get("title"), "| type:", chat.get("type"))

    sent = bot.call("sendMessage", chat_id=chat_id, text=text, disable_web_page_preview=False)
    if not sent:
        print("send failed: %s" % (bot.LAST_ERROR.get("value") or "no answer"))
        return 1
    message_id = sent.get("message_id")
    print("sent: message_id=%s" % message_id)
    print("chat_id: %s" % chat.get("id"))
    username = chat.get("username")
    if username:
        print("link: https://t.me/%s/%s" % (username, message_id))
    else:
        short = str(chat.get("id")).replace("-100", "", 1)
        print("link: https://t.me/c/%s/%s" % (short, message_id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
