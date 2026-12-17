"""Add points to a member by their short number, for support.

Read-only unless APPLY=yes: the default run prints the member before and after
and the row it would write, and changes nothing.

Run by .github/workflows/add-points.yml (dispatch only):
    CODE=1042 POINTS=500 APPLY=yes python3 add_points.py
"""
import os
import sys

import bot


def main():
    code = (os.environ.get("CODE") or "").strip()
    points = (os.environ.get("POINTS") or "").strip()
    reason = (os.environ.get("REASON") or "منحة من الأدمن").strip()
    apply_ = (os.environ.get("APPLY") or "").strip().lower() in ("yes", "true", "1")
    if not code.isdigit():
        print("CODE must be the member's number, like 1042")
        return 1
    if not points.lstrip("-").isdigit() or int(points) == 0:
        print("POINTS must be a non-zero whole number")
        return 1
    store = bot.store
    row = store.member_by_code(int(code))
    if not row:
        print("no member with number %s" % code)
        return 1
    print("member: %s · %s · %s points" % (row.get("member_code"), row.get("display_name"), row.get("points")))
    print("plan: %+d points, reason %r" % (int(points), reason))
    if not apply_:
        print("dry run: nothing changed. Set APPLY=yes to move the points.")
        return 0
    store.add_points(row["id"], int(points), reason, "grant")
    fresh = store.profile(row["id"]) or row
    print("after: %s points" % fresh.get("points"))
    ledger = store._all(
        "select delta, reason, kind, created_at from public.points_ledger"
        " where user_id = %s order by created_at desc limit 1", (row["id"],))
    print("ledger row:", dict(ledger[0]) if ledger else "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
