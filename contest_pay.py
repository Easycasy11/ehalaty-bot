"""Pay the referral contest prizes through the bot's own payout path.

This is the same code the bot runs when the administrator taps
«⚙️ إدارة المسابقة» → «✅ أيوه، اصرف»: the same leaderboard, the same prize for
each place, the same ledger row (bot_add_points with the contest reason), the
same payout marker in bot_kv, and the same message to the winners. Nothing is
re-implemented here, so a payout from this script and a payout from the bot
cannot disagree — and a member already paid in this contest is skipped by the
same guard (a ledger row with the contest reason).

Dry by default: it prints the board, each prize and the total, and moves
nothing. `--apply` pays. Run by .github/workflows/contest-pay.yml (dispatch
only).
"""
import sys

import bot


def main():
    apply = "--apply" in sys.argv[1:]
    store = bot.store
    key = bot.contest_key()
    reason = bot.contest_reason()
    rows = bot.contest_rows() or []
    state = bot.contest_state()
    marker = bot.contest_paid_marker()

    print("contest:", key, "| state:", state, "| rows:", len(rows))
    print("reason:", reason)
    print("payout marker:", marker)
    if not rows:
        print("the board is empty: nothing to pay")
        return 0

    total = 0
    plan = []
    for row in rows:
        amount = bot.contest_prize_for(row.get("place"))
        user_id = row.get("user_id")
        paid = bool(store.contest_prize_paid(user_id, reason)) if user_id else False
        print("  place %s · #%s · %s · invites %s · prize %s · already paid: %s"
              % (row.get("place"), row.get("member_code"), row.get("display_name"),
                 row.get("invites"), amount, paid))
        if user_id and amount > 0 and not paid:
            total += amount
        plan.append((row, amount, paid))
    print("total to pay now:", total)

    if not apply:
        print("dry run: nothing moved (pass --apply to pay)")
        return 0

    paid = failed = 0
    points = 0
    for row, amount, already in plan:
        user_id = row.get("user_id")
        if not user_id or amount <= 0 or already:
            continue
        try:
            out = store.add_points(user_id, amount, reason, "grant")
        except Exception as exc:  # noqa: BLE001 - reported, never silent
            print("FAILED to pay #%s: %s" % (row.get("member_code"), exc))
            failed += 1
            continue
        paid += 1
        points += amount
        balance = None
        if isinstance(out, dict):
            balance = out.get("points")
        print("paid %s to #%s · balance now %s" % (amount, row.get("member_code"), balance))

    at = bot.local_now().strftime("%d/%m %H:%M")
    try:
        store.kv_set("contest_payout:" + key,
                     {"paid": paid, "points": points, "failed": failed, "at": at})
        print("payout marker written:", paid, "paid,", points, "points,", failed, "failed")
    except Exception as exc:  # noqa: BLE001
        print("PROBLEM: payout marker write failed:", exc)

    # The winners hear about it the same way they hear about anything else.
    for row in rows[:3]:
        if not row.get("user_id"):
            continue
        text = (bot.tr("🎉 مبروك! انت من أعلى 3 في مسابقة الإحالات.") + "\n" +
                bot.tr("المركز %s: +%s نقطة اتضافت لرصيدك.")
                % (bot._num(row.get("place")), bot._num(bot.contest_prize_for(row.get("place")))))
        ok = bot.notify(row["user_id"], text)
        print("notified #%s: %s" % (row.get("member_code"), ok))

    print("done:", paid, "paid,", points, "points,", failed, "failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
