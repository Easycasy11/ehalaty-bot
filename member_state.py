"""Read-only look at one member, found by their Telegram id.

Prints the linked profile, their claims with status and times, their last
points movements, and any Stars payment. Nothing is written.

Run by .github/workflows/member-state.yml (dispatch only):
    TG_ID=8126933830 python3 member_state.py
"""
import os
import sys

import bot

TG_ID = int(os.environ.get("TG_ID", "0") or 0)


def show(title, rows):
    print("-- %s" % title)
    if not rows:
        print("   (nothing)")
    for row in rows:
        print("  ", dict(row))


def main():
    if not TG_ID:
        print("TG_ID is required")
        return 1
    store = bot.store
    print("tg_id: %s" % TG_ID)
    profile = store.linked_profile(TG_ID)
    if not profile:
        print("no profile is linked to this Telegram id")
        return 0
    print("profile:", dict(profile))

    show("claims", store.my_claims(profile["id"], 20))

    for title, sql in (
        ("points ledger", "select delta, reason, kind, created_at from public.points_ledger"
                          " where user_id = %s order by created_at desc limit 10"),
        ("stars payments", "select telegram_payment_charge_id, package, points, stars, currency,"
                           " created_at from public.bot_payments where user_id = %s"
                           " order by created_at desc limit 5"),
        ("listings owned", "select id, title, status, reward_points, slots_taken, slots_total"
                           " from public.listings where owner_id = %s order by created_at desc limit 10"),
    ):
        try:
            show(title, store._all(sql, (profile["id"],)))
        except Exception as exc:  # a table that is not there should not hide the rest
            print("-- %s: could not read (%s)" % (title, exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
