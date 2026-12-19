"""Live check: which channels is the bot actually an admin in right now?

The listings table only remembers what was true when the bot last looked, so
every chat is asked again here. For each one it prints the title, the public
username (and so the link), and the bot's own member status with the posting
rights that come with it.

Run by .github/workflows/channel-audit.yml (dispatch only).
"""
import json
import sys

import bot

# every channel chat the bot has ever been pointed at, from public.listings
CHATS = [
    "-1002081061708",   # Easycash26
    "-1004320157294",
    "-1004371104188",
    "-1004418581567",   # MONEY
    "-1005865016297",
    "-1004367404165",
    "-1002954427304",
]

RIGHTS = ("can_post_messages", "can_edit_messages", "can_delete_messages",
          "can_pin_messages", "can_invite_users", "can_restrict_members")


def main():
    me = bot.call("getMe") or {}
    bot_id = me.get("id")
    print("bot: @%s (id %s)" % (me.get("username"), bot_id))
    if not bot_id:
        print("could not read the bot identity")
        return 1
    for chat_id in CHATS:
        chat = bot.call("getChat", chat_id=chat_id) or {}
        title = chat.get("title")
        username = chat.get("username")
        kind = chat.get("type")
        link = ("https://t.me/%s" % username) if username else None
        member = bot.call("getChatMember", chat_id=chat_id, user_id=bot_id) or {}
        status = member.get("status") or member.get("description") or "unknown"
        rights = {k: member.get(k) for k in RIGHTS if k in member}
        print(json.dumps({
            "chat_id": chat_id,
            "title": title,
            "type": kind,
            "username": username,
            "link": link,
            "bot_status": status,
            "rights": rights,
        }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
