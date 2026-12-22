"""The same rotation, posted into the owner's groups instead of the channel.

Each group gets one post every half hour, taken from the channel's own rotation
list (repost_rotation_list) and copied straight from @Easycash26 with
copyMessage, so the post carries no "forwarded from" tag.

Every group keeps its own cycle: the ids already posted in this pass are stored
per group, so two groups never move in step, and the same post never lands twice
in one group before the whole list has been through. Removing an entry from the
rotation list is followed automatically, because the cycle only remembers what
was posted, never where the list was.

    group_rotation_chats     the groups to post in (bot_kv, list of chat ids)
    group_rotation_cycle:<chat>   ids already posted in this pass
    group_rotation_last:<chat>    when this group last got a post
    group_rotation_history:<chat> the last posts, newest last
    group_rotation_dead:<chat>    ids copyMessage refused in this group

The half hour is claimed per group with one conditional upsert, so the poller
(every minute) and any manual run can both call sweep() and still never post
twice in the same window.
"""
import sys
from datetime import datetime, timedelta, timezone

import bot
import repost_rotation

CHATS_KEY = "group_rotation_chats"
CYCLE_KEY = "group_rotation_cycle:%s"
LAST_KEY = "group_rotation_last:%s"
HISTORY_KEY = "group_rotation_history:%s"
DEAD_KEY = "group_rotation_dead:%s"
HISTORY_KEPT = 20
INTERVAL_MINUTES = 30


def chats(store):
    stored = store.kv_get(CHATS_KEY)
    if not isinstance(stored, list):
        return []
    return [str(item).strip() for item in stored if str(item).strip()]


def claim(store, key, minutes=INTERVAL_MINUTES):
    """Take this group's half hour atomically: exactly one caller gets True."""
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
        (key, now.isoformat(), cutoff))
    return bool(row and row.get("claimed"))


def release(store, key):
    """Give the half hour back after nothing could be posted in this group."""
    store._exec("update public.bot_kv set value = to_jsonb(%s::text), updated_at = now()"
                " where key = %s", ("1970-01-01T00:00:00+00:00", key))


def expired(until):
    if not until:
        return False
    return until < datetime.now(timezone.utc).date().isoformat()


def next_entry(store, chat_id, rotation):
    """The first entry this group has not had in the current pass, and the cycle."""
    cycle = store.kv_get(CYCLE_KEY % chat_id)
    if not isinstance(cycle, list):
        cycle = []
    dead = store.kv_get(DEAD_KEY % chat_id)
    if not isinstance(dead, list):
        dead = []
    usable = [(mid, until) for mid, until in rotation if not expired(until) and mid not in dead]
    if not usable:
        return None, cycle
    # Each group starts at a different place in the list, so two groups are
    # never posting the same entry in the same half hour.
    order = usable
    try:
        offset = chats(store).index(str(chat_id)) % len(usable)
    except ValueError:
        offset = 0
    order = usable[offset:] + usable[:offset]
    remaining = [(mid, until) for mid, until in order if mid not in cycle]
    if not remaining:  # the pass is finished: start a new one
        cycle = []
        remaining = order
    return remaining[0], cycle


def post_one(store, chat_id):
    """Post the next entry into one group. Returns the new message id or None."""
    rotation = repost_rotation.entries(store)
    if not rotation:
        return None
    entry, cycle = next_entry(store, chat_id, rotation)
    if not entry:
        return None
    mid = entry[0]
    result = bot.call("copyMessage", chat_id=chat_id, from_chat_id=repost_rotation.CHANNEL_ID,
                      message_id=mid)
    if not result:
        dead = store.kv_get(DEAD_KEY % chat_id)
        if not isinstance(dead, list):
            dead = []
        dead.append(mid)
        store.kv_set(DEAD_KEY % chat_id, dead)
        print("group %s: copy of %s refused (%s)" % (chat_id, mid, bot.LAST_ERROR.get("value") or "no answer"))
        return None
    new_id = result.get("message_id")
    cycle.append(mid)
    store.kv_set(CYCLE_KEY % chat_id, cycle)
    history = store.kv_get(HISTORY_KEY % chat_id)
    if not isinstance(history, list):
        history = []
    history.append({"from": mid, "message_id": new_id, "at": datetime.now(timezone.utc).isoformat()})
    store.kv_set(HISTORY_KEY % chat_id, history[-HISTORY_KEPT:])
    print("group %s: posted %s as message_id=%s" % (chat_id, mid, new_id))
    return new_id


def sweep(store=None):
    """One pass over the groups: post in whichever group's half hour has come."""
    store = store or bot.store
    posted = {}
    for chat_id in chats(store):
        key = LAST_KEY % chat_id
        if not claim(store, key):
            continue
        new_id = post_one(store, chat_id)
        if not new_id:
            release(store, key)
            continue
        posted[chat_id] = new_id
    return posted


def main():
    store = bot.store
    if len(sys.argv) > 2 and sys.argv[1] == "--set-chats":
        wanted = [item.strip() for item in sys.argv[2].split(",") if item.strip()]
        if not wanted:
            print("refusing: an empty list would stop the group posts silently")
            return 1
        store.kv_set(CHATS_KEY, wanted)
        print("saved %s: %s" % (CHATS_KEY, wanted))
        return 0
    if len(sys.argv) > 1 and sys.argv[1] == "--show":
        print("chats:", chats(store))
        for chat_id in chats(store):
            print("  %s: last=%s cycle=%s history=%s dead=%s" % (
                chat_id, store.kv_get(LAST_KEY % chat_id), store.kv_get(CYCLE_KEY % chat_id),
                len(store.kv_get(HISTORY_KEY % chat_id) or []), store.kv_get(DEAD_KEY % chat_id) or []))
        return 0
    posted = sweep(store)
    print("posted now:", posted or "nothing (no group's half hour had come)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
