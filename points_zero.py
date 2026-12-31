"""Zero one member's balance, on the owner's decision, and nothing else.

The deduction goes through the bot's own bot_add_points, so the ledger row says
why in Arabic and the balance moves exactly once. No ban, no delete, no ad, no
other member: the script touches one profile and writes one ledger row.

Dry by default: prints the balance and the plan and moves nothing. --apply does
it, then prints the ledger row and the balances of the neighbours the owner
named, so "nothing else moved" is visible in the same output.

Run by .github/workflows/points-zero.yml (dispatch only).
"""
import sys

import bot


def balance_of(store, code):
    row = store.member_by_code(code)
    if not row:
        return None, None
    return row.get("id"), int(row.get("points") or 0)


def main():
    args = sys.argv[1:]
    apply = "--apply" in args
    code = None
    reason = "تصفير نقاط غير مستحقة — قرار المالك"
    others = []
    for a in args:
        if a.startswith("--code="):
            code = a.split("=", 1)[1].strip()
        elif a.startswith("--reason="):
            reason = a.split("=", 1)[1]
        elif a.startswith("--others="):
            others = [c.strip() for c in a.split("=", 1)[1].split(",") if c.strip()]

    if not code:
        print("--code=<member_code> is required")
        return 2

    store = bot.store
    user_id, before = balance_of(store, code)
    if not user_id:
        print("no member with code", code)
        return 2
    print("member:", code, "| id:", user_id, "| balance before:", before)
    print("reason:", reason)

    neighbours = {c: balance_of(store, c)[1] for c in others}
    print("neighbours before:", neighbours)

    if before == 0:
        print("balance is already zero: nothing to do")
        return 0
    if not apply:
        print("dry run: would deduct", -before, "-> 0")
        return 0

    store.add_points(user_id, -before, reason, "owner")
    _, after = balance_of(store, code)
    print("balance after:", after)

    row = store._one(
        "select id, delta, reason, kind, created_at from public.points_ledger"
        " where user_id = %s order by id desc limit 1", (user_id,))
    print("ledger row:", row)

    after_neighbours = {c: balance_of(store, c)[1] for c in others}
    print("neighbours after:", after_neighbours)
    moved = [c for c in neighbours if neighbours[c] != after_neighbours.get(c)]
    print("neighbours that moved:", moved or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
