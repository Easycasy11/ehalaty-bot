"""Put the heart reaction on the newest posts of one channel.

Telegram has no "list the last messages" call, so the head of the channel is
found by probing: a probe is setMessageReaction with an empty list, which
removes reactions (there are none) and answers "message not found" for an id
that is not there. Once the newest id is known, the script walks down and reacts
until it has done COUNT posts, printing every id with what Telegram said.

Run by .github/workflows/react-posts.yml (dispatch only):

    CHAT_ID=@Easycash26 COUNT=20 python3 react_posts.py
"""
import os
import sys

import bot

HEART = "\u2764"  # the heart Telegram accepts from bots


def probe(chat_id, message_id):
    """True when the message exists. Sends no reaction: the list is empty."""
    return bool(bot.call("setMessageReaction", chat_id=chat_id, message_id=message_id, reaction=[]))


def react(chat_id, message_id):
    """Put the heart on one message. True when Telegram accepted it."""
    return bool(bot.call("setMessageReaction", chat_id=chat_id, message_id=message_id,
                         reaction=[{"type": "emoji", "emoji": HEART}]))


def newest_ids_from_web(username, count):
    """The newest message ids from the channel's public preview page.

    A public channel lists its latest posts at t.me/s/<username>, which is the
    only reliable list: probing upward from a guessed id stops at the first run
    of deleted posts and then reacts to the wrong window. Returns [] when the
    page cannot be read, so the caller falls back to probing.
    """
    if not username:
        return []
    import json
    import urllib.request

    url = "https://t.me/s/%s" % username.lstrip("@")
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=25) as response:
            html = response.read().decode("utf-8", "replace")
    except Exception as exc:
        print("could not read %s: %s" % (url, exc))
        return []
    import re
    ids = [int(m) for m in re.findall(r'data-post="[^"/]+/(\d+)"', html)]
    return sorted(set(ids), reverse=True)[:count]


def find_head(chat_id, start):
    """The newest message id in the chat, found by probing upward from `start`.

    Only used when the public page is not available. The run of misses has to be
    long, because a channel deletes posts and the gaps look like the end.
    """
    message_id = int(start)
    misses = 0
    while misses < 40:
        if probe(chat_id, message_id):
            misses = 0
        else:
            misses += 1
        message_id += 1
    return message_id - misses - 1


def main():
    chat_id = (os.environ.get("CHAT_ID") or "").strip()
    count = int((os.environ.get("COUNT") or "20").strip() or 20)
    start = int((os.environ.get("START") or "4100").strip() or 4100)
    if not chat_id:
        print("nothing to do: CHAT_ID is required")
        return 1

    chat = bot.call("getChat", chat_id=chat_id)
    if not chat:
        print("refused: cannot read chat %s (is the bot an admin there?)" % chat_id)
        return 1
    print("chat:", chat.get("id"), "|", chat.get("title"), "| type:", chat.get("type"))

    listed = newest_ids_from_web(chat.get("username"), count)
    if listed:
        print("newest %s ids from the public page: %s" % (len(listed), listed[0]))
        head = listed[0]
    else:
        head = find_head(chat_id, start)
        print("newest message id found by probing:", head)
    if head < start:
        print("refused: nothing found from id %s upward" % start)
        return 1

    done, failed, tried = [], [], 0
    message_id = head
    while len(done) < count and message_id > 0 and tried < count * 4:
        tried += 1
        if react(chat_id, message_id):
            done.append(message_id)
            print("  %s -> %s" % (message_id, "reacted"))
        else:
            failed.append(message_id)
            print("  %s -> refused: %s" % (message_id, bot.LAST_ERROR.get("value") or "no answer"))
        message_id -= 1

    print("reactions placed: %s" % len(done))
    print("ids: %s" % ", ".join(str(i) for i in done))
    print("refused ids: %s" % (", ".join(str(i) for i in failed) or "none"))
    username = chat.get("username")
    if username and done:
        print("example link: https://t.me/%s/%s" % (username, done[0]))
    return 0 if done else 1


if __name__ == "__main__":
    sys.exit(main())
