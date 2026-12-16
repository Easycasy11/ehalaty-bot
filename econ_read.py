"""Read-only: the bot owner's active listings and balance, plus what raising
their reward to 1000 would cost. Prints numbers only, changes nothing.

Run by .github/workflows/live-probe.yml (dispatch only).
"""
import bot

NEW_REWARD = 1000


def main():
    store = bot._make_store()
    admin = store.admin_telegram_id() or {}
    tg_id = admin.get("telegram_id")
    print("admin telegram id:", tg_id)

    owner = None
    if tg_id:
        owner = store._one(
            "select p.id, p.display_name, p.points from public.bot_links b"
            " join public.profiles p on p.id = b.user_id where b.telegram_id = %s", (tg_id,))
    print("owner profile:", owner)

    rows = store._all(
        "select l.id, l.title, l.type, l.status, l.reward_points, l.slots_total, l.slots_taken,"
        "       l.held_points, l.owner_id, p.display_name as owner_name"
        "  from public.listings l left join public.profiles p on p.id = l.owner_id"
        " where l.status = 'active'"
        " order by p.display_name, l.created_at")
    print("\nactive listings in total:", len(rows))
    for row in rows:
        print("  %-38s %-7s %-22s reward=%-6s slots=%s/%s held=%-7s owner=%s" % (
            row["id"], row["type"], (row["title"] or "")[:22], row["reward_points"],
            row["slots_taken"], row["slots_total"], row["held_points"],
            row["owner_name"] or row["owner_id"]))

    if owner:
        mine = [r for r in rows if r["owner_id"] == owner["id"]]
        extra = sum(max(0, r["slots_total"] - r["slots_taken"]) * (NEW_REWARD - r["reward_points"])
                    for r in mine if r["reward_points"] < NEW_REWARD)
        print("\nowner active listings:", len(mine))
        for r in mine:
            print("  %-38s reward=%s -> %s  left=%s  extra hold=%s" % (
                r["id"], r["reward_points"], max(NEW_REWARD, r["reward_points"]),
                r["slots_total"] - r["slots_taken"],
                max(0, r["slots_total"] - r["slots_taken"]) * max(0, NEW_REWARD - r["reward_points"])))
        print("owner balance:", owner["points"])
        print("extra points needed to raise them to %s: %s" % (NEW_REWARD, extra))
        print("balance covers it:", (owner["points"] or 0) >= extra)

    try:
        poller = store._all(
            "select a.pid, a.backend_start, now() - a.backend_start as age, a.state"
            "  from pg_stat_activity a"
            " where a.datname = current_database() and a.application_name = 'ehalaty-bot'"
            " order by a.backend_start")
    except Exception as exc:
        poller = ["FAILED: %s" % exc]
    print("\npoller sessions (application_name=ehalaty-bot):", poller)
    try:
        holders = store._all(
            "select l.pid, a.backend_start from pg_locks l"
            " join pg_stat_activity a on a.pid = l.pid"
            " where l.locktype = 'advisory' and l.objid = 918273645 and l.granted")
    except Exception as exc:
        holders = ["FAILED: %s" % exc]
    print("advisory lock holders:", holders)

    try:
        pay = store._all(
            "select p.created_at, p.package, p.points, p.stars, p.telegram_payment_charge_id,"
            "       coalesce(pr.display_name, p.user_id::text) as buyer"
            "  from public.bot_payments p left join public.profiles pr on pr.id = p.user_id"
            " order by p.created_at desc limit 5")
        stats = store._one("select count(*) as n, coalesce(sum(stars),0) as stars,"
                           "       coalesce(sum(points),0) as points from public.bot_payments")
    except Exception as exc:
        pay, stats = ["FAILED: %s" % exc], None
    print("\nstars payments:", stats)
    for row in pay:
        print("  ", row)

    members = store._one("select count(*) as n from public.bot_links where telegram_id is not null")
    print("\nbot members:", members["n"])
    langs = store._all(
        "select coalesce(p.language, 'ar') as lang, count(*) as n from public.bot_links b"
        " join public.profiles p on p.id = b.user_id where b.telegram_id is not null"
        " group by 1 order by 2 desc")
    print("languages:", [(r["lang"], r["n"]) for r in langs])


if __name__ == "__main__":
    main()
