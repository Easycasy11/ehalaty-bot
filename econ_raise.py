"""Raise every ACTIVE listing to 1000 points, keeping each listing's people
count exactly as it is. Free for every owner: nothing is taken from any
balance (the owner's decision on 2026-12-16).

Dry by default (prints the plan). ECON_APPLY=1 runs the SQL function.

Run by .github/workflows/econ-raise.yml (dispatch only).
"""
import os
import sys

import bot

NEW_REWARD = int(os.environ.get("ECON_NEW_REWARD", "1000"))
APPLY = os.environ.get("ECON_APPLY", "0") in ("1", "true", "yes", "on")


def plan(store):
    return store._all(
        "select l.id, l.title, l.type, l.reward_points, l.slots_total, l.slots_taken,"
        "       l.held_points, coalesce(p.display_name, l.owner_id::text) as owner_name"
        "  from public.listings l left join public.profiles p on p.id = l.owner_id"
        " where l.status = 'active' and l.reward_points < %s"
        " order by l.created_at", (NEW_REWARD,))


def main():
    store = bot._make_store()
    rows = plan(store)
    total = store._one("select count(*) as n from public.listings where status = 'active'")
    print("active listings:", total["n"], "| below %s points:" % NEW_REWARD, len(rows))
    extra = 0
    for row in rows:
        left = row["slots_total"] - row["slots_taken"]
        add = left * (NEW_REWARD - row["reward_points"])
        extra += add
        print("  %-38s %-7s %-18s reward %s -> %s | left %s/%s | held %s -> %s" % (
            row["id"], row["type"], (row["owner_name"] or "")[:18],
            row["reward_points"], NEW_REWARD, left, row["slots_total"],
            row["held_points"], left * NEW_REWARD))
    print("extra hold covered by the platform:", extra)

    if not APPLY:
        print("\ndry run: nothing changed. Set ECON_APPLY=1 to apply.")
        return 0

    moved = store._all("select * from public.bot_raise_all_listing_rewards(%s)", (NEW_REWARD,))
    print("\nlistings updated:", len(moved))
    by_owner = {}
    for row in moved:
        by_owner[row["owner_id"]] = by_owner.get(row["owner_id"], 0) + 1
    print("owners affected:", len(by_owner))

    after = store._all(
        "select l.id, l.reward_points, l.slots_total, l.slots_taken, l.held_points"
        "  from public.listings l where l.status = 'active' order by l.created_at")
    print("\nafter:")
    ok = True
    for row in after:
        left = row["slots_total"] - row["slots_taken"]
        good = row["held_points"] == left * row["reward_points"]
        ok = ok and good
        print("  %-38s reward=%s left=%s/%s held=%s %s" % (
            row["id"], row["reward_points"], left, row["slots_total"], row["held_points"],
            "OK" if good else "MISMATCH"))
    under = [r for r in after if r["reward_points"] < NEW_REWARD]
    print("\nactive listings still below %s: %s" % (NEW_REWARD, len(under)))
    print("held_points matches left x reward on every active listing:", ok)
    return 0 if ok and not under else 1


if __name__ == "__main__":
    sys.exit(main())
