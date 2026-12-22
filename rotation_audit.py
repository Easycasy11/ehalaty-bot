"""Which entries of the rotation still exist in the channel?

Telegram gives a bot no way to list a channel's pinned posts, so the rotation
list (bot_kv repost_rotation_list) is the record of them. This checks every id
in it against the channel: a probe is setMessageReaction with an empty list,
which changes nothing and answers "message not found" for a deleted post.

    APPLY=0 python3 rotation_audit.py   # report only
    APPLY=1 python3 rotation_audit.py   # also drop the ids that no longer exist

Entries that still exist are never touched, including the six the owner was
still deciding about: they are named below and reported, not removed.

Run by .github/workflows/rotation-audit.yml (dispatch only).
"""
import os
import sys

import bot
import repost_rotation

WATCHED = {1266: "Gmail Farmer", 2869: "بوت بيانات", 1231: "mCrypto",
           1634: "10$ مضمون", 2618: "zulti", 3865: "MinerGo"}


def exists(message_id):
    return bool(bot.call("setMessageReaction", chat_id=repost_rotation.CHANNEL_ID,
                         message_id=message_id, reaction=[]))


def main():
    stored = bot.store.kv_get(repost_rotation.LIST_KEY)
    if not isinstance(stored, list):
        print("no rotation saved in bot_kv")
        return 1
    print("rotation entries saved:", len(stored))

    alive, missing = [], []
    for raw in stored:
        parsed = repost_rotation.parse_entry(raw)
        if not parsed:
            print("  %r is not a message id, dropped from the count" % raw)
            continue
        mid = parsed[0]
        ok = exists(mid)
        (alive if ok else missing).append((raw, mid))
        if mid in WATCHED:
            print("  watched %s (%s): %s" % (mid, WATCHED[mid], "still there" if ok else "deleted"))

    print("still there:", len(alive))
    print("deleted:", len(missing), "->", [mid for _raw, mid in missing])

    if (os.environ.get("APPLY") or "0").strip() != "1":
        print("APPLY is off: nothing was written")
        return 0
    if not missing:
        print("nothing to prune")
        return 0
    kept = [raw for raw, _mid in alive]
    bot.store.kv_set(repost_rotation.LIST_KEY, kept)
    print("rotation list now has %s entries (was %s)" % (len(kept), len(stored)))
    print("kept:", kept)
    return 0


if __name__ == "__main__":
    sys.exit(main())
