"""One post per slot to every group where the bot is an admin.

The texts are the ones the channel rotation already uses (promo_rotation.POSTS,
image + caption exactly as approved), plus the contest announcement while the
contest runs. A group therefore gets the same four posts a day as a channel,
and the same text never repeats inside one day.

The group list lives in bot_kv (group_daily_chats), so a group is added or
removed without touching this file:

    python group_daily.py --set-groups "-1001234,@somegroup"   # saves, posts nothing
    python group_daily.py --check "-1001234,@somegroup"        # read-only look
    python group_daily.py --audit                              # check the saved list
    python group_daily.py                                      # post this slot

A group that kicked the bot or took its admin away is dropped from the list on
the spot and written to bot_kv (group_daily_removed), so nothing is sent there
again. A flood wait (429) or a restriction is printed and that group is skipped
for this slot only.

Run by .github/workflows/group-daily.yml (four times a day, and on dispatch).
"""
import json
import sys
from datetime import date, datetime, timezone

import requests

import bot
import contest_post
import promo_rotation

LIST_KEY = "group_daily_chats"
REMOVED_KEY = "group_daily_removed"
INDEX_KEY = "group_rotation_index"

CONTEST_START = date(2026, 12, 20)   # the announcement goes out the evening before too
CONTEST_END = date(2026, 12, 30)

ADMIN = ("administrator", "creator")


# --------------------------------------------------------------- the list

def saved(store):
    stored = store.kv_get(LIST_KEY)
    if isinstance(stored, list):
        return [str(c).strip() for c in stored if str(c).strip()]
    return []


def save(store, targets):
    store.kv_set(LIST_KEY, targets)
    return targets


def drop(store, target, chat, status, why):
    """Take a group out of the list and leave a record of why."""
    current = saved(store)
    left = [c for c in current if str(c) != str(target)]
    if len(left) != len(current):
        save(store, left)
    removed = store.kv_get(REMOVED_KEY)
    if not isinstance(removed, list):
        removed = []
    removed.append({"chat_id": chat.get("id") if isinstance(chat, dict) else None,
                    "target": str(target),
                    "title": (chat or {}).get("title") if isinstance(chat, dict) else None,
                    "username": (chat or {}).get("username") if isinstance(chat, dict) else None,
                    "status": status,
                    "why": why,
                    "at": bot.local_now().isoformat()})
    store.kv_set(REMOVED_KEY, removed[-200:])
    print("REMOVED %s (%s): %s" % (target, (chat or {}).get("title"), why))


# --------------------------------------------------------------- rotation

def rotation():
    """Today's posts, in order: the contest announcement first while it runs."""
    posts = list(promo_rotation.POSTS)
    today = bot.local_now().date()
    if CONTEST_START <= today <= CONTEST_END:
        return [(None, contest_post.CAPTION)] + posts
    return posts


def next_post(store):
    posts = rotation()
    index = int(store.kv_get(INDEX_KEY) or 0)
    image, caption = posts[index % len(posts)]
    return index, index % len(posts), len(posts), image, caption


# --------------------------------------------------------------- telegram

def me():
    return bot.call("getMe") or {}


def look(target):
    """The chat and the bot's own membership in it, as Telegram sees it now.

    The fourth value says the lookup itself failed, so a network hiccup is
    never mistaken for the bot having been kicked out of a good group.
    """
    chat = bot.call("getChat", chat_id=target) or {}
    if not chat.get("id"):
        return {}, {}, "getChat failed: %s" % (bot.LAST_ERROR.get("value") or "unknown"), True
    member = bot.call("getChatMember", chat_id=chat["id"], user_id=me().get("id")) or {}
    status = member.get("status") or member.get("description") or "unknown"
    return chat, member, status, False


def send_post(chat_id, image, caption):
    """Returns (ok, result_or_None, error_code, description)."""
    if image:
        with open(image, "rb") as handle:
            response = requests.post(
                bot.API + "sendPhoto",
                data={"chat_id": chat_id, "caption": caption},
                files={"photo": handle},
                timeout=120,
            )
    else:
        response = requests.post(
            bot.API + "sendMessage",
            data={"chat_id": chat_id, "text": caption, "disable_web_page_preview": "true"},
            timeout=60,
        )
    try:
        data = response.json()
    except ValueError:
        return False, None, response.status_code, "not json: %s" % response.text[:200]
    if not data.get("ok"):
        return False, None, data.get("error_code"), data.get("description") or ""
    return True, data.get("result") or {}, 200, ""


def claim_slot(store, chat_id, slot):
    """Exactly one caller gets this group's slot; a second run in it gets None."""
    key = "group_slot:%s" % chat_id
    row = store._one(
        "insert into public.bot_kv (key, value, updated_at)"
        " values (%s, to_jsonb(%s::text), now())"
        " on conflict (key) do update set value = excluded.value, updated_at = now()"
        " where public.bot_kv.value <> to_jsonb(%s::text)"
        " returning value", (key, slot, slot))
    return bool(row)


def release_slot(store, chat_id):
    store._exec("update public.bot_kv set value = to_jsonb(''::text), updated_at = now()"
                " where key = %s", ("group_slot:%s" % chat_id,))


# --------------------------------------------------------------- modes

def audit(targets):
    found = me()
    print("bot: @%s (id %s)" % (found.get("username"), found.get("id")))
    if not found.get("id"):
        print("could not read the bot identity")
        return 1
    rows = []
    for target in targets:
        chat, member, status, broken = look(target)
        rights = {k: v for k, v in (member or {}).items()
                  if k.startswith("can_") and v}
        row = {"target": target, "chat_id": chat.get("id"), "title": chat.get("title"),
               "type": chat.get("type"), "username": chat.get("username"),
               "status": status, "admin": status in ADMIN, "lookup_failed": broken,
               "rights": rights}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    print("admin in %s of %s" % (sum(1 for r in rows if r["admin"]), len(rows)))
    return 0


def main():
    store = bot.store
    args = sys.argv[1:]

    if args[:1] == ["--set-groups"]:
        wanted = [c.strip() for c in (args[1] if len(args) > 1 else "").replace("\n", ",").split(",") if c.strip()]
        if not wanted:
            print("refusing: an empty list would stop the rotation silently")
            return 1
        save(store, wanted)
        print("saved %s groups:" % len(wanted), wanted)
        return 0

    if args[:1] == ["--check"]:
        raw = args[1] if len(args) > 1 else ""
        return audit([c.strip() for c in raw.replace("\n", ",").split(",") if c.strip()])

    if args[:1] == ["--audit"]:
        targets = saved(store)
        print("saved groups:", targets)
        if not targets:
            print("the saved list is empty: nothing to check")
            return 0
        return audit(targets)

    targets = saved(store)
    if not targets:
        print("no groups saved yet (bot_kv %s): nothing to post" % LIST_KEY)
        return 0

    index, slot_index, total, image, caption = next_post(store)
    print("rotation: index %s -> post %s of %s (%s)" % (index, slot_index + 1, total, image or "text only"))
    if args[:1] == ["--dry"]:
        print("groups:", targets)
        print("caption:\n%s" % caption)
        return 0

    found = me()
    bot_id = found.get("id")
    if not bot_id:
        print("could not read the bot identity, refusing to post")
        return 1

    slot = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H")
    posted, skipped, failed = [], [], []
    flood = []

    for target in targets:
        chat, member, status, broken = look(target)
        if broken:
            lowered = status.lower()
            if any(word in lowered for word in ("chat not found", "not a member", "kicked")):
                drop(store, target, chat, status, status)
            else:
                print("SKIP %s: could not look it up right now (%s)" % (target, status))
            skipped.append(target)
            continue
        if status not in ADMIN:
            drop(store, target, chat, status, "the bot is not an admin there (%s)" % status)
            skipped.append(target)
            continue
        if not claim_slot(store, chat["id"], slot):
            print("already posted in slot %s for %s, skipping" % (slot, target))
            skipped.append(target)
            continue
        ok, result, code, description = send_post(chat["id"], image, caption)
        if ok:
            landed = result.get("chat") or {}
            username = landed.get("username")
            link = ("https://t.me/%s/%s" % (username, result.get("message_id"))
                    if username else "chat %s message %s" % (landed.get("id"), result.get("message_id")))
            print("POSTED %s (%s) -> %s" % (target, landed.get("title"), link))
            posted.append({"target": target, "chat_id": landed.get("id"),
                           "title": landed.get("title"), "link": link,
                           "message_id": result.get("message_id")})
            continue
        release_slot(store, chat["id"])
        lowered = (description or "").lower()
        if code == 403 and any(word in lowered for word in
                               ("kicked", "not a member", "chat not found", "bot was blocked")):
            drop(store, target, chat, status, description)
            skipped.append(target)
            continue
        if code == 429:
            print("FLOOD %s: %s" % (target, description))
            flood.append({"target": target, "description": description})
            skipped.append(target)
            continue
        print("FAILED %s: %s %s" % (target, code, description))
        failed.append({"target": target, "code": code, "description": description})

    if posted:
        store.kv_set(INDEX_KEY, index + 1)
    print("\nposted %s, skipped %s, failed %s" % (len(posted), len(skipped), len(failed)))
    if flood:
        print("flood/restrict notices: %s" % json.dumps(flood, ensure_ascii=False))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
