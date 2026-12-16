"""Raise the bot owner's active listings to 1000 points, keeping each listing's
people count exactly as it is. Nothing else is touched: no pause, no delete, no
change to slots_total or slots_taken.

Dry by default (prints the plan). ECON_APPLY=1 runs the SQL function, which
moves the extra hold out of the owner's balance in one transaction and refuses
if the balance is short.

Run by .github/workflows/econ-raise.yml (dispatch only).
"""
import os
import sys

import bot

NEW_REWARD = int(os.environ.get("ECON_NEW_REWARD", "1000"))
APPLY = os.environ.get("ECON_APPLY", "0") in ("1", "true", "yes", "on")


def owner_profile(store):
    admin = store.admin_telegram_id() or {}
    tg_id = admin.get("telegram_id")
    if not tg_id:
        return None
    return store._one(
        "select p.id, p.display_name, p.points from public.bot_links b"
        " join public.profiles p on p.id = b.user_id where b.telegram_id = %s", (tg_id,))


def main():
    store = bot._make_store()
    owner = owner_profile(store)
    if not owner:
        print("owner profile not found")
        return 1
    print("owner:", owner["id"], owner["display_name"], "| balance:", owner["points"])

    rows = store._all(
        "select id, title, type, reward_points, slots_total, slots_taken, held_points"
        "  from public.listings where owner_id = %s and status = 'active'"
        " order by created_at", (owner["id"],))
    print("active listings:", len(rows))
    extra = 0
    for row in rows:
        left = row["slots_total"] - row["slots_taken"]
        add = max(0, NEW_REWARD - row["reward_points"]) * left
        extra += add
        print("  %-38s %-7s reward %s -> %s | left %s/%s | extra hold %s" % (
            row["id"], row["type"], row["reward_points"], max(NEW_REWARD, row["reward_points"]),
            left, row["slots_total"], add))
    print("extra points needed:", extra, "| balance covers it:", (owner["points"] or 0) >= extra)

    if not APPLY:
        print("\ndry run: nothing changed. Set ECON_APPLY=1 to apply.")
        return 0

    moved = store._all("select * from public.bot_raise_listing_reward(%s, %s)",
                       (owner["id"], NEW_REWARD))
    print("\nchanged rows:", len(moved))
    for row in moved:
        print("  %s: %s -> %s, left %s, held +%s" % (
            row["listing_id"], row["old_reward"], row["new_reward"],
            row["slots_left"], row["extra_hold"]))

    after = store._all(
        "select id, title, reward_points, slots_total, slots_taken, held_points"
        "  from public.listings where owner_id = %s and status = 'active' order by created_at",
        (owner["id"],))
    print("\nafter:")
    ok = True
    for row in after:
        left = row["slots_total"] - row["slots_taken"]
        good = row["held_points"] == left * row["reward_points"]
        ok = ok and good
        print("  %-38s reward=%s left=%s/%s held=%s %s" % (
            row["id"], row["reward_points"], left, row["slots_total"],
            row["held_points"], "OK" if good else "MISMATCH"))
    fresh = store.profile(owner["id"])
    print("balance after:", (fresh or {}).get("points"))
    print("held_points matches left x reward on every listing:", ok)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
