"""How the member base is moving: totals, the last 24h and 48h, referral vs direct.

Read-only. Every number is printed with the exact window it came from, and a
query that cannot run says so instead of guessing.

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
    show("totals", "select (select count(*) from public.profiles) as profiles,"
                   " (select count(*) from public.bot_links) as bot_members,"
                   " (select count(*) from public.referrals) as referral_rows,"
                   " (select count(*) from public.listings) as listings")
    for hours in ("24", "48"):
        win = "(%s || ' hours')::interval"
        show("profiles created in the last %s hours" % hours,
             "select count(*) as n, min(created_at) as earliest, max(created_at) as latest"
             " from public.profiles where created_at >= now() - " + win, (hours,))
        show("  of those, with a referral row (arrived through an invite link)",
             "select count(*) as referred from public.profiles p"
             " join public.referrals r on r.invitee_id = p.id"
             " where p.created_at >= now() - " + win, (hours,))
        show("  of those, linked to Telegram (bot member)",
             "select count(*) as linked from public.profiles p"
             " join public.bot_links b on b.user_id = p.id"
             " where p.created_at >= now() - " + win, (hours,))
        show("  of those, already banned", "select count(*) as banned from public.profiles"
             " where created_at >= now() - " + win + " and is_banned", (hours,))
        show("  of those, a test/sample account (name starts with sampleuser)",
             "select count(*) as samples from public.profiles"
             " where created_at >= now() - " + win + " and display_name ilike 'sampleuser%%'", (hours,))
        show("  REAL members in that window (samples removed)",
             "select count(*) as n,"
             " count(*) filter (where r.invitee_id is not null) as via_referral,"
             " count(*) filter (where r.invitee_id is null) as direct"
             " from public.profiles p left join public.referrals r on r.invitee_id = p.id"
             " where p.created_at >= now() - " + win + " and p.display_name not ilike 'sampleuser%%'", (hours,))
    show("all sample accounts, whenever they were made",
         "select count(*) as n, min(created_at) as earliest, max(created_at) as latest"
         " from public.profiles where display_name ilike 'sampleuser%%'")
    show("newest 15 profiles", "select p.display_name, p.created_at,"
                               " (r.invitee_id is not null) as via_referral,"
                               " (b.user_id is not null) as on_telegram"
                               " from public.profiles p"
                               " left join public.referrals r on r.invitee_id = p.id"
                               " left join public.bot_links b on b.user_id = p.id"
                               " order by p.created_at desc limit 15")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
