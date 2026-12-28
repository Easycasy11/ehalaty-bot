"""Read-only look at «مهام النهاردة» for one member, through the real code.

Prints, in order: today's Cairo day, the stored picks row, what bot.today_picks
returns, every stored pick with the reason it would be dropped (or kept), what
bot.today_rows returns, and finally the exact text the member sees.

Nothing is written: the picks row already exists for anyone who opened the
screen today, and today_picks only saves when there is none.

Run by .github/workflows/daily-probe.yml (dispatch only):
    MEMBER_CODE=1025 python3 daily_probe.py
"""
import os
import sys

import bot


def main():
    code = (os.environ.get("MEMBER_CODE") or "").strip()
    if not code.isdigit():
        print("MEMBER_CODE is required")
        return 1
    store = bot.store
    profile = store.profile_by_code(int(code))
    if not profile:
        print("no member with code %s" % code)
        return 1
    user_id = profile["id"]
    print("member: %s · %s · %s points" % (profile.get("member_code"),
                                           profile.get("display_name"), profile.get("points")))
    day = bot.today_key()
    print("cairo day: %s" % day)
    print("TODAY_LIMIT: %s" % bot.TODAY_LIMIT)

    stored = store.daily_picks(user_id, day)
    print("stored picks row: %s" % (stored or "(none)"))

    picks = bot.today_picks(profile)
    print("today_picks: %s" % (picks or "(empty)"))

    print("-- every pick, with the filter that would drop it")
    for listing_id in picks:
        try:
            row = store.listing(listing_id)
        except Exception as exc:
            print("   %s  store.listing raised: %s" % (listing_id, exc))
            continue
        if not row:
            print("   %s  dropped: the ad is gone" % listing_id)
            continue
        left, total = bot.slots_left(row)
        mine = row.get("owner_id") == user_id
        try:
            claimed = store.has_claim(user_id, listing_id)
        except Exception as exc:
            print("   %s  has_claim raised: %s" % (listing_id, exc))
            claimed = None
        reasons = []
        if row.get("status") != "active":
            reasons.append("status=%s" % row.get("status"))
        if left <= 0:
            reasons.append("no slots left (%s/%s)" % (left, total))
        if mine:
            reasons.append("his own ad")
        if claimed:
            reasons.append("already claimed by him")
        print("   %s  %-28s kept=%s  %s" % (
            listing_id, (row.get("title") or "")[:28], not reasons,
            " · ".join(reasons) or "passes every filter"))

    rows = bot.today_rows(profile, picks)
    print("today_rows: %s row(s)" % len(rows))
    for row in rows:
        print("   %s  %s" % (row.get("id"), row.get("title")))
    print("-- the text he sees")
    print(bot.today_text(rows, user_id))
    return 0


if __name__ == "__main__":
    sys.exit(main())
