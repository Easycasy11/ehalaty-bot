"""One post a day, rotating through the approved posts.

It reads the rotation index from app_settings, sends the next post (image +
caption exactly as approved) to the channel named by app_settings
promo_daily_channel, then moves the index on. Nothing here starts on its own:
the workflow has no cron until Mohamed confirms, and a dispatch is the only way
to run it.

    promo_rotation_index    which post is next (0, 1, 2, ...)
    promo_daily_channels    the list of chats one run posts to (bot_kv, a JSON list)

The channel list lives in bot_kv, so a channel is added or removed without
touching this file:

    python promo_rotation.py --set-channels "@Easycash26,@Arabesque20"

which only stores the list and prints it; it posts nothing.
"""
import sys
from datetime import datetime, timezone

import requests

import bot

POSTS = [
    ("assets/promo/ehalaty-post-1.png",
     "🤖 إيه هو بوت إحالاتي؟\n"
     "🔄 سوق مهام وتبادل على تليجرام: انت تنشر مهمتك، وناس تدخل بوتك أو قناتك أو جروبك.\n"
     "🎯 وانت كمان تعمل مهام غيرك وتاخد نقاط على كل مهمة.\n"
     "📊 الإعلان والإثبات والرصيد كلهم في مكان واحد.\n"
     "💡 النقاط بتتصرف على إعلاناتك جوه البوت.\n"
     "👉 t.me/EhalatyaiBot"),
    ("assets/promo/ehalaty-post-2.png",
     "💰 إزاي تكسب نقاط وتستخدمها؟\n"
     "1️⃣ افتح البوت وشوف المهام المتاحة.\n"
     "2️⃣ اختار مهمة، وادخل البوت أو القناة أو الجروب المطلوب.\n"
     "3️⃣ البوت بيتأكد من المهمة، والنقاط بتنزل في رصيدك.\n"
     "✅ المكافأة من 1000 نقطة لكل مهمة.\n"
     "📢 رصيدك بيتصرف على إعلانك: أقل إعلان 10 أشخاص بـ10,010 نقطة.\n"
     "👉 t.me/EhalatyaiBot"),
    ("assets/promo/ehalaty-post-3.png",
     "🎁 1000 نقطة لكل دعوة\n"
     "بتتحسب بعد أول مهمة لللي بتدعوه، وكل ما تدعي ناس جادة رصيدك يزيد.\n"
     "👉 t.me/EhalatyaiBot"),
]


DEFAULT_CHANNELS = ["@Easycash26"]   # used only when no list has been saved


def claim_day(store, key, day):
    """Take the day atomically: exactly one caller gets a row back."""
    row = store._one(
        "insert into public.bot_kv (key, value, updated_at)"
        " values (%s, to_jsonb(%s::text), now())"
        " on conflict (key) do update set value = excluded.value, updated_at = now()"
        " where public.bot_kv.value <> to_jsonb(%s::text)"
        " returning value", (key, day, day))
    return bool(row)


def release_day(store, key):
    store._exec("update public.bot_kv set value = to_jsonb(''::text), updated_at = now() where key = %s", (key,))


# The hours the workflow fires (UTC): 10:00, 14:00, 18:00, 21:00 in Cairo.
SLOT_HOURS = (8, 12, 16, 19)

# Which of the four daily slots a chat posts in, by how many posts a day it gets.
# Two posts a day land at 10:00 and 18:00 Cairo: morning and evening, not the
# late one. A chat saved with no ":n" suffix posts in all four slots.
SLOTS_FOR_COUNT = {1: (0,), 2: (0, 2), 3: (0, 1, 2), 4: (0, 1, 2, 3)}

def channels(store):
    stored = store.kv_get("promo_daily_channels")
    if isinstance(stored, list) and stored:
        return [str(c).strip() for c in stored if str(c).strip()]
    return list(DEFAULT_CHANNELS)

def parse_target(entry):
    """(chat, posts a day) for one saved entry. "@name:2" means two posts a day."""
    text = str(entry).strip()
    head, sep, tail = text.rpartition(":")
    if sep and head and tail.isdigit() and 1 <= int(tail) <= len(SLOT_HOURS):
        return head.strip(), int(tail)
    return text, len(SLOT_HOURS)

def due_now(targets, hour):
    """The chats that post in this hour: one of the four slots, or every chat."""
    if hour not in SLOT_HOURS:
        return list(targets)
    slot = SLOT_HOURS.index(hour)
    return [(t, n) for t, n in targets if slot in SLOTS_FOR_COUNT[n]]


def post_one(chat_id, image, caption):
    with open(image, "rb") as handle:
        response = requests.post(
            bot.API + "sendPhoto",
            data={"chat_id": chat_id, "caption": caption},
            files={"photo": handle},
            timeout=120,
        )
    data = response.json()
    print("telegram ok:", data.get("ok"), data.get("description") or "")
    if not data.get("ok"):
        return None
    result = data.get("result") or {}
    landed = result.get("chat") or {}
    print("  message_id:", result.get("message_id"))
    print("  landed in: id=%s title=%r username=@%s"
          % (landed.get("id"), landed.get("title"), landed.get("username")))
    return result.get("message_id")


def main():
    store = bot.store
    if len(sys.argv) > 2 and sys.argv[1] == "--set-start":
        start = sys.argv[2].strip()
        if len(start) != 10 or start[4] != "-" or start[7] != "-":
            print("refusing: the start date must look like 2026-12-20")
            return 1
        store.kv_set("promo_start_date", start)
        print("saved promo_start_date:", start)
        return 0

    start = store.kv_get("promo_start_date")
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if isinstance(start, str) and start and today < start:
        print("nothing to do: the rotation starts on %s (today is %s)" % (start, today))
        return 0

    if len(sys.argv) > 2 and sys.argv[1] == "--set-channels":
        wanted = [c.strip() for c in sys.argv[2].split(",") if c.strip()]
        if not wanted:
            print("refusing: an empty channel list would stop the rotation silently")
            return 1
        store.kv_set("promo_daily_channels", wanted)
        print("saved promo_daily_channels:", wanted)
        return 0

    # One post per slot, whatever runs and whenever they run: the slot (the UTC
    # date plus the hour it runs in) is claimed in the database with a single
    # conditional upsert, so two runs in the same slot can never both post.
    # Four slots a day are allowed; a second post inside one slot is not.
    slot = "%s-%s" % (today, datetime.now(timezone.utc).strftime("%H"))
    if not claim_day(store, "promo_last_slot", slot):
        print("already posted in slot %s, nothing to do" % slot)
        return 0

    index = int(store.setting("promo_rotation_index", 0) or 0)
    image, caption = POSTS[index % len(POSTS)]
    targets = [parse_target(c) for c in channels(store)]
    due = due_now(targets, datetime.now(timezone.utc).hour)
    print("rotation index: %s -> post %s (%s)" % (index, (index % len(POSTS)) + 1, image))
    print("channels:", ["%s (%s/day)" % (t, n) for t, n in targets])
    print("due in this slot:", [t for t, n in due])
    if not due:
        print("nothing is due in this slot")
        release_day(store, "promo_last_slot")
        return 0

    failed = 0
    for target, _per_day in due:
        chat = bot.call("getChat", chat_id=target) or {}
        if not chat.get("id"):
            print("could not resolve %s: %s" % (target, chat))
            failed += 1
            continue
        print("channel: id=%s title=%r username=@%s" % (chat.get("id"), chat.get("title"), chat.get("username")))
        if not post_one(chat["id"], image, caption):
            failed += 1

    if failed == len(due):
        print("nothing was posted, so the index stays at", index)
        # nothing went out at all: give the slot back so a retry can post
        release_day(store, "promo_last_slot")
        return 1
    store._exec("insert into public.app_settings (key, value) values ('promo_rotation_index', %s)"
                " on conflict (key) do update set value = excluded.value", (index + 1,))
    print("posted to %s of %s channels, next index: %s" % (len(due) - failed, len(due), index + 1))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
