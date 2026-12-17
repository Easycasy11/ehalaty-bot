"""How the member base is moving: totals, the last 24h and 48h, referral vs direct.

Read-only. Every count describes real members: profiles flagged is_test (the
seeded sampleuser accounts) are shown apart and left out of the rest. A query
that cannot run says so instead of guessing.

Run by .github/workflows/growth.yml (dispatch only):
    python3 growth.py
"""
import bot

store = bot.store


def show(label, sql, params=None):
    print("-- %s" % label)
    try:
        rows = store._all(sql, params)
    except Exception as exc:
        print("   not available: %s" % exc)
        return
    if not rows:
        print("   (nothing)")
    for row in rows:
        print("  ", dict(row))


def main():
    show("server time", "select now() as server_now, current_date as today")
    show("accounts (test accounts kept apart, never counted as members)", """
        select (select count(*) from public.profiles) as profiles_total,
               (select count(*) from public.profiles where not is_test) as real_members,
               (select count(*) from public.profiles where is_test) as test_accounts,
               (select count(*) from public.bot_links b join public.profiles p on p.id = b.user_id
                 where not p.is_test) as real_bot_members,
               (select count(*) from public.bot_links b join public.profiles p on p.id = b.user_id
                 where p.is_test) as test_bot_members,
               (select count(*) from public.referrals) as referral_rows,
               (select count(*) from public.listings) as listings
    """)
    for hours in ("24", "48"):
        win = "(%s || ' hours')::interval"
        show("real members created in the last %s hours" % hours,
             "select count(*) as n, min(created_at) as earliest, max(created_at) as latest"
             " from public.profiles where created_at >= now() - " + win + " and not is_test", (hours,))
        show("  of those, with a referral row (arrived through an invite link)",
             "select count(*) as via_referral from public.profiles p"
             " join public.referrals r on r.invitee_id = p.id"
             " where p.created_at >= now() - " + win + " and not p.is_test", (hours,))
        show("  of those, linked to Telegram (bot member)",
             "select count(*) as on_telegram from public.profiles p"
             " join public.bot_links b on b.user_id = p.id"
             " where p.created_at >= now() - " + win + " and not p.is_test", (hours,))
        show("  of those, already banned",
             "select count(*) as banned from public.profiles"
             " where created_at >= now() - " + win + " and not is_test and is_banned", (hours,))
        show("  test accounts created in the same window (not members)",
             "select count(*) as test_accounts from public.profiles"
             " where created_at >= now() - " + win + " and is_test", (hours,))
    show("newest 12 real members",
         "select p.display_name, p.created_at,"
         " (r.invitee_id is not null) as via_referral,"
         " (b.user_id is not null) as on_telegram"
         " from public.profiles p"
         " left join public.referrals r on r.invitee_id = p.id"
         " left join public.bot_links b on b.user_id = p.id"
         " where not p.is_test order by p.created_at desc limit 12")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
