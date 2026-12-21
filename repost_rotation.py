"""One post every half hour: the next post of the channel's own rotation.

Every run copies exactly one saved post into @Easycash26 with copyMessage, so
the text and the media go out exactly as they were published. The rotation list
lives in bot_kv (repost_rotation_list), so it is changed without touching this
file:

    python repost_rotation.py --set-list "4104,4105@2026-12-30,4107,4117"

Each entry is a message id in the channel; an id may carry the last day it may
be posted as id@YYYY-MM-DD, and from the next day it is skipped (a contest
announcement that has finished must not go out again).

    repost_rotation_list    the rotation, oldest first (bot_kv)
    repost_rotation_index   which entry is next (bot_kv)
    repost_last_slot        the UTC half hour already used (bot_kv)
    repost_dead_ids         ids copyMessage refused, so they are not retried
    repost_last_result      what the last run posted, for a quick look

One post per slot whatever runs and whenever they run: the half-hour slot is
claimed with a single conditional upsert, so two runs in the same slot can
never both post. A post the API refuses (deleted, or no longer copyable) is
skipped and logged, and the next one is tried in the same run.

A missed slot is dropped, never caught up: before anything is claimed, the
channel's own last post time is read (its public preview page, and the time the
last run posted). If a post went out less than 25 minutes ago this run posts
nothing and the slot is logged as cancelled, so a late run and the next one
cannot land two posts on top of each other.

Run by .github/workflows/repost-rotation.yml (cron every 30 minutes).
"""
import re
import sys
from datetime import datetime, timezone

import requests

import bot

CHANNEL = "@Easycash26"
CHANNEL_ID = -1002081061708

LIST_KEY = "repost_rotation_list"
INDEX_KEY = "repost_rotation_index"
SLOT_KEY = "repost_last_slot"
DEAD_KEY = "repost_dead_ids"
LAST_KEY = "repost_last_result"
GAP_KEY = "repost_last_post_at"
MIN_GAP_MINUTES = 25


def claim(store, key, value):
    """Take the slot atomically: exactly one caller gets a row back."""
    row = store._one(
        "insert into public.bot_kv (key, value, updated_at)"
        " values (%s, to_jsonb(%s::text), now())"
        " on conflict (key) do update set value = excluded.value, updated_at = now()"
        " where public.bot_kv.value <> to_jsonb(%s::text)"
        " returning value", (key, value, value))
    return bool(row)


def release(store, key):
    store._exec("update public.bot_kv set value = to_jsonb(''::text), updated_at = now()"
                " where key = %s", (key,))


def last_channel_post_at():
    """When the channel last got a post, from its public preview page.

    This counts every post in the channel, including ones written by hand, so a
    run never stacks a repost on top of something that just went out."""
    try:
        response = requests.get("https://t.me/s/" + CHANNEL.lstrip("@"), timeout=30,
                                headers={"User-Agent": "Mozilla/5.0"})
        stamps = re.findall(r'datetime="([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]+\+[0-9:]+)"',
                            response.text)
        if not stamps:
            print("could not find a post time on the channel page")
            return None
        return max(datetime.fromisoformat(stamp) for stamp in stamps)
    except (requests.RequestException, ValueError) as exc:
        print("could not read the channel page for its last post time: %s" % exc)
        return None


def parse_entry(raw):
    """'4105@2026-12-30' -> (4105, '2026-12-30'); '4105' -> (4105, None)."""
    text = str(raw).strip()
    if not text:
        return None
    until = None
    if "@" in text:
        text, until = text.split("@", 1)
        until = until.strip()
        if len(until) != 10 or until[4] != "-" or until[7] != "-":
            return None
    try:
        return (int(text.strip()), until)
    except ValueError:
        return None


def entries(store):
    stored = store.kv_get(LIST_KEY)
    if not isinstance(stored, list):
        return []
    out = []
    for raw in stored:
        item = parse_entry(raw)
        if item:
            out.append(item)
    return out


def main():
    store = bot.store

    if len(sys.argv) > 2 and sys.argv[1] == "--set-list":
        wanted = []
        for raw in sys.argv[2].split(","):
            item = parse_entry(raw)
            if not item:
                print("refusing: %r is not a message id or id@YYYY-MM-DD" % raw.strip())
                return 1
            wanted.append(raw.strip())
        if not wanted:
            print("refusing: an empty rotation would stop the posting silently")
            return 1
        store.kv_set(LIST_KEY, wanted)
        store.kv_set(INDEX_KEY, 0)
        print("saved repost_rotation_list (%s entries): %s" % (len(wanted), wanted))
        print("index reset to 0, nothing was posted")
        return 0

    rotation = entries(store)
    if not rotation:
        print("no rotation saved in bot_kv (%s): nothing to post" % LIST_KEY)
        return 1

    index = int(store.kv_get(INDEX_KEY) or 0) % len(rotation)

    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        print("rotation (%s entries):" % len(rotation))
        for position, (mid, until) in enumerate(rotation):
            mark = "->" if position == index else "  "
            print("  %s %s%s" % (mark, mid, (" until %s" % until) if until else ""))
        print("dead ids:", store.kv_get(DEAD_KEY) or [])
        print("last result:", store.kv_get(LAST_KEY) or {})
        return 0

    now = datetime.now(timezone.utc)

    # A slot that was missed stays missed: nothing here catches up. The newest of
    # the channel's own last post and the last post this rotation made decides.
    last = last_channel_post_at()
    stored = store.kv_get(GAP_KEY)
    if isinstance(stored, str) and stored:
        try:
            stored_at = datetime.fromisoformat(stored)
        except ValueError:
            stored_at = None
        if stored_at and (last is None or stored_at > last):
            last = stored_at
    if last is not None:
        gap = (now - last).total_seconds() / 60.0
        if gap < MIN_GAP_MINUTES:
            print("slot cancelled: the channel's last post was %.0f minutes ago, under the %s-minute"
                  " gap, so this slot is dropped instead of caught up" % (gap, MIN_GAP_MINUTES))
            return 0

    slot = "%s-%s" % (now.strftime("%Y-%m-%dT%H"), "00" if now.minute < 30 else "30")
    if not claim(store, SLOT_KEY, slot):
        print("already posted in slot %s, nothing to do" % slot)
        return 0

    chat = bot.call("getChat", chat_id=CHANNEL) or {}
    chat_id = chat.get("id")
    if chat_id != CHANNEL_ID:
        print("refusing: %s resolved to id=%s title=%r username=@%s, expected id=%s"
              % (CHANNEL, chat_id, chat.get("title"), chat.get("username"), CHANNEL_ID))
        release(store, SLOT_KEY)
        return 1
    print("channel: id=%s title=%r username=@%s" % (chat_id, chat.get("title"), chat.get("username")))

    dead = store.kv_get(DEAD_KEY) or []
    if not isinstance(dead, list):
        dead = []
    today = now.strftime("%Y-%m-%d")
    print("slot %s, index %s of %s" % (slot, index, len(rotation)))

    for step in range(len(rotation)):
        position = (index + step) % len(rotation)
        mid, until = rotation[position]
        if until and today > until:
            print("skip %s: its last day was %s" % (mid, until))
            continue
        if mid in dead:
            print("skip %s: copyMessage refused it before" % mid)
            continue
        print("copying %s (position %s)" % (mid, position))
        result = bot.call("copyMessage", chat_id=chat_id, from_chat_id=chat_id, message_id=mid)
        new_id = (result or {}).get("message_id")
        if not new_id:
            print("  copyMessage failed: %s" % (bot.LAST_ERROR.get("value") or "no result"))
            dead.append(mid)
            store.kv_set(DEAD_KEY, dead)
            continue
        landed = (result or {}).get("chat") or {}
        print("  posted message_id=%s in id=%s @%s" % (new_id, landed.get("id"), landed.get("username")))
        print("  https://t.me/Easycash26/%s" % new_id)
        store.kv_set(INDEX_KEY, (position + 1) % len(rotation))
        store.kv_set(GAP_KEY, now.isoformat())
        store.kv_set(LAST_KEY, {"from": mid, "message_id": new_id, "slot": slot,
                                "url": "https://t.me/Easycash26/%s" % new_id})
        print("next index: %s" % ((position + 1) % len(rotation)))
        return 0

    print("nothing could be posted: every entry is skipped, expired or refused")
    release(store, SLOT_KEY)
    return 1


if __name__ == "__main__":
    sys.exit(main())
