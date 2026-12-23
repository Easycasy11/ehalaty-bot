"""Top up one active listing's reward hold, covered by the platform.

Same mechanism as the 2026-12-16 free raise (sql/bot_economy_raise_all.sql): the
listing's held_points is raised so the remaining slots can be paid, and nothing
is taken from any member's balance. No ledger row is written, because no member's
points move -- the cover is the platform's.

Dry by default; APPLY=1 writes it. It only ever touches the one listing named.

Run by .github/workflows/topup-hold.yml (dispatch only):
    LISTING=200c404c ADD=1000 APPLY=1 python3 topup_hold.py
"""
import os
import sys

import bot

LISTING = (os.environ.get("LISTING") or "").strip().lower()
ADD = (os.environ.get("ADD") or "").strip()
APPLY = (os.environ.get("APPLY") or "").strip().lower() in ("1", "true", "yes", "on")


def show(store, row):
    left = max(0, int(row["slots_total"] or 0) - int(row["slots_taken"] or 0))
    need = left * int(row["reward_points"] or 0)
    print("listing %s | status=%s | reward=%s | slots=%s taken=%s left=%s | held=%s | need=%s | gap=%s"
          % (str(row["id"])[:8], row["status"], row["reward_points"], row["slots_total"],
             row["slots_taken"], left, row["held_points"], need, int(row["held_points"] or 0) - need))
    return left, need


def main():
    if not LISTING or len(LISTING) < 6:
        print("LISTING must be a listing id or its first 6+ characters")
        return 1
    if not ADD.lstrip("-").isdigit() or int(ADD) == 0:
        print("ADD must be a non-zero whole number")
        return 1
    store = bot.store
    rows = store._all(
        "select id, status, reward_points, slots_total, slots_taken, held_points"
        "  from public.listings where id::text like %s", (LISTING + "%",))
    if not rows:
        print("no listing starts with %s" % LISTING)
        return 1
    if len(rows) > 1:
        print("%d listings start with %s; give more characters" % (len(rows), LISTING))
        return 1
    row = rows[0]
    if row["status"] != "active":
        print("listing is %s, not active: refusing" % row["status"])
        return 1
    left, need = show(store, row)
    print("plan: held_points %+d, covered by the platform (no member balance is touched)" % int(ADD))
    if not APPLY:
        print("dry run: nothing changed. Set APPLY=1 to write it.")
        return 0
    store._exec(
        "update public.listings set held_points = coalesce(held_points, 0) + %s, updated_at = now()"
        " where id = %s and status = 'active'", (int(ADD), row["id"]))
    fresh = store._all(
        "select id, status, reward_points, slots_total, slots_taken, held_points"
        "  from public.listings where id = %s", (row["id"],))[0]
    left, need = show(store, fresh)
    print("verdict: %s" % ("held equals reward x remaining slots" if int(fresh["held_points"] or 0) == need
                           else "STILL SHORT by %d" % (need - int(fresh["held_points"] or 0))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
