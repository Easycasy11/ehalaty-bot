"""One post every half hour: the next post of the channel's own rotation.

Every post copies one saved message into @Easycash26 with copyMessage, so the
text and the media go out exactly as they were published. The rotation list
lives in bot_kv (repost_rotation_list), so it is changed without touching this
file:

    python repost_rotation.py --set-list "1231,1264,1265@2026-12-30,1270"

Each entry is a message id in the channel; an id may carry the last day it may
be posted as id@YYYY-MM-DD, and from the next day it is skipped.

    repost_rotation_list    the rotation, oldest first (bot_kv)
    repost_rotation_index   which entry is next (bot_kv)
    repost_last_post_at     when the last repost went out (bot_kv)
    repost_dead_ids         ids copyMessage refused, so they are not retried
    repost_last_result      what the last run posted, for a quick look
    repost_history          the last 20 posts this rotation made (entry id, new
                            message id, time), so a post seen in the channel can
                            be traced back to the rotation or ruled out

The half hour is claimed on repost_last_post_at with one conditional upsert, so
the poller (worker.py, once a minute) and the GitHub workflow (every 30 minutes,
the fallback) can both call sweep() and still never post twice. A post the API
refuses (deleted, or no longer copyable) is skipped and logged, and the next
entry is tried in the same call.

One call posts one entry, and a window that was missed is never replayed: the
next call after the gap simply posts the next entry.

Run by the poller (repost_forever in worker.py) and by
.github/workflows/repost-rotation.yml as a fallback.
"""
import sys
from datetime import datetime, timedelta, timezone

import bot

CHANNEL = "@Easycash26"
CHANNEL_ID = -1002081061708
INTERVAL_MINUTES = 30

LIST_KEY = "repost_rotation_list"
INDEX_KEY = "repost_rotation_index"
LAST_KEY = "repost_last_post_at"
DEAD_KEY = "repost_dead_ids"
RESULT_KEY = "repost_last_result"
HISTORY_KEY = "repost_history"
HISTORY_KEPT = 20


def claim_slot(store, minutes=INTERVAL_MINUTES):
    """Take the next half hour atomically: exactly one caller gets True back.

    The insert and the guarded update sit inside a CTE that an outer select always
    reads, so the statement always answers with one row. A bare
    "insert ... on conflict ... where ... returning" answers with no result set at
    all when the window has not passed, and psycopg2 turns that into
    "no results to fetch" instead of a quiet False."""
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(minutes=minutes)).isoformat()
    row = store._one(
        "with claimed as ("
        " insert into public.bot_kv (key, value, updated_at)"
        " values (%s, to_jsonb(%s::text), now())"
        " on conflict (key) do update set value = excluded.value, updated_at = now()"
        " where (public.bot_kv.value #>> '{}')::timestamptz < %s::timestamptz"
        " returning value)"
        " select exists(select 1 from claimed) as claimed",
        (LAST_KEY, now.isoformat(), cutoff))
    return bool(row and row.get("claimed"))


def release_slot(store):
    """Give the half hour back after nothing could be posted."""
    store._exec("update public.bot_kv set value = to_jsonb(%s::text), updated_at = now()"
                " where key = %s", ("1970-01-01T00:00:00+00:00", LAST_KEY))


def parse_entry(raw):
    """'1265@2026-12-30' -> (1265, '2026-12-30'); '1265' -> (1265, None)."""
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


def sweep(store=None, now=None):
    """Post the next entry if the half hour has passed. Returns its message id."""
    store = store or bot.store
    rotation = entries(store)
    if not rotation:
        print("no rotation saved in bot_kv (%s): nothing to post" % LIST_KEY)
        return None

    chat = bot.call("getChat", chat_id=CHANNEL) or {}
    chat_id = chat.get("id")
    if chat_id != CHANNEL_ID:
        print("refusing: %s resolved to id=%s title=%r username=@%s, expected id=%s"
              % (CHANNEL, chat_id, chat.get("title"), chat.get("username"), CHANNEL_ID))
        return None

    if not claim_slot(store):
        return None

    index = int(store.kv_get(INDEX_KEY) or 0) % len(rotation)
    dead = store.kv_get(DEAD_KEY) or []
    if not isinstance(dead, list):
        dead = []
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print("repost: index %s of %s, channel id=%s" % (index, len(rotation), chat_id))

    for step in range(len(rotation)):
        position = (index + step) % len(rotation)
        mid, until = rotation[position]
        if until and today > until:
            print("repost: skip %s, its last day was %s" % (mid, until))
            continue
        if mid in dead:
            print("repost: skip %s, copyMessage refused it before" % mid)
            continue
        print("repost: copying %s (position %s)" % (mid, position))
        result = bot.call("copyMessage", chat_id=chat_id, from_chat_id=chat_id, message_id=mid)
        new_id = (result or {}).get("message_id")
        if not new_id:
            print("repost: copyMessage failed for %s: %s"
                  % (mid, bot.LAST_ERROR.get("value") or "no result"))
            dead.append(mid)
            store.kv_set(DEAD_KEY, dead)
            continue
        landed = (result or {}).get("chat") or {}
        url = "https://t.me/Easycash26/%s" % new_id
        print("repost: posted message_id=%s in id=%s @%s" % (new_id, landed.get("id"), landed.get("username")))
        print("repost: %s" % url)
        store.kv_set(INDEX_KEY, (position + 1) % len(rotation))
        stamp = datetime.now(timezone.utc).isoformat()
        store.kv_set(RESULT_KEY, {"from": mid, "message_id": new_id, "at": stamp, "url": url})
        history = store.kv_get(HISTORY_KEY)
        if not isinstance(history, list):
            history = []
        history.append({"from": mid, "message_id": new_id, "at": stamp})
        store.kv_set(HISTORY_KEY, history[-HISTORY_KEPT:])
        # Telegram does not send a bot its own channel post, so the heart that
        # on_channel_post puts on a new post has to be put here as well.
        try:
            bot.react_to_post({"id": CHANNEL_ID, "type": "channel"}, new_id)
        except Exception as exc:  # a reaction must never break the posting
            print("repost: reaction failed: %s" % exc)
        return new_id

    print("repost: nothing could be posted, every entry is skipped, expired or refused")
    release_slot(store)
    return None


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

    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        index = int(store.kv_get(INDEX_KEY) or 0) % len(rotation)
        print("rotation (%s entries):" % len(rotation))
        for position, (mid, until) in enumerate(rotation):
            mark = "->" if position == index else "  "
            print("  %s %s%s" % (mark, mid, (" until %s" % until) if until else ""))
        print("last post:", store.kv_get(LAST_KEY))
        print("dead ids:", store.kv_get(DEAD_KEY) or [])
        print("last result:", store.kv_get(RESULT_KEY) or {})
        for row in (store.kv_get(HISTORY_KEY) or []):
            print("  posted %(message_id)s from %(from)s at %(at)s" % row)
        return 0

    sweep(store)
    return 0


if __name__ == "__main__":
    sys.exit(main())
