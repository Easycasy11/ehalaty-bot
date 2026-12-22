"""Read-only audit of the groups the bot can post in.

For every chat id the bot knows about (groups in the listings, plus the group
settings table), ask Telegram what that chat is, how many members it has, and
what the bot itself is allowed to do there. Nothing is sent or changed.

Run by .github/workflows/group-audit.yml (dispatch only).
"""
import sys

import bot

BOT_ID = None


def bot_id():
    global BOT_ID
    if BOT_ID is None:
        me = bot.call("getMe") or {}
        BOT_ID = me.get("id")
    return BOT_ID


def candidate_chats():
    """Every group chat id the bot has on record, plus any given in EXTRA.

    EXTRA is a comma separated list of @handles or chat ids, for a group the bot
    was added to but has never written to the database.
    """
    import os

    rows = bot.store._all(
        "select distinct chat_id::text as chat_id from ("
        "  select chat_id from public.listings where type = 'group' and chat_id is not null"
        "  union all select chat_id from public.bot_group_settings"
        ") t order by 1") or []
    ids = [row["chat_id"] for row in rows if row.get("chat_id")]
    for raw in (os.environ.get("EXTRA") or "").split(","):
        item = raw.strip()
        if not item:
            continue
        if item.startswith("@") or not item.lstrip("-").isdigit():
            chat = bot.call("getChat", chat_id=item if item.startswith("@") else "@" + item)
            if chat and chat.get("id"):
                print("resolved %s -> %s (%s)" % (item, chat.get("id"), chat.get("title")))
                ids.append(str(chat.get("id")))
            else:
                print("could not resolve %s: %s" % (item, bot.LAST_ERROR.get("value") or "no answer"))
        else:
            ids.append(item)
    seen, out = set(), []
    for chat_id in ids:
        if chat_id not in seen:
            seen.add(chat_id)
            out.append(chat_id)
    return out


def audit(chat_id):
    chat = bot.call("getChat", chat_id=chat_id)
    if not chat:
        return {"chat_id": chat_id, "error": bot.LAST_ERROR.get("value") or "cannot read chat"}
    count = bot.call("getChatMemberCount", chat_id=chat_id)
    admins = bot.call("getChatAdministrators", chat_id=chat_id) or []
    me = None
    for row in admins:
        user = row.get("user") or {}
        if user.get("id") == bot_id():
            me = row
            break
    status = (me or {}).get("status")
    return {
        "chat_id": chat.get("id"),
        "title": chat.get("title"),
        "type": chat.get("type"),
        "username": chat.get("username"),
        "invite": chat.get("invite_link"),
        "members": count,
        "bot_status": status or "not an administrator",
        "can_post": (me or {}).get("can_post_messages"),
        "can_delete": (me or {}).get("can_delete_messages"),
        "can_pin": (me or {}).get("can_pin_messages"),
    }


def main():
    ids = candidate_chats()
    print("groups on record:", len(ids))
    if not ids:
        print("VERDICT: no group chat ids on record at all")
        return 0
    usable = 0
    for chat_id in ids:
        info = audit(chat_id)
        if info.get("error"):
            print("- %s -> error: %s" % (chat_id, info["error"]))
            continue
        link = ("https://t.me/" + info["username"]) if info.get("username") else (info.get("invite") or "(private, no link)")
        print("- %s | %s | %s | members=%s | bot=%s | can_post=%s | %s" % (
            info["chat_id"], info.get("title"), info.get("type"), info.get("members"),
            info.get("bot_status"), info.get("can_post"), link))
        if info.get("bot_status") in ("administrator", "creator") and info.get("can_post") is not False:
            usable += 1
    print("VERDICT: %s of %s can be posted in by the bot" % (usable, len(ids)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
