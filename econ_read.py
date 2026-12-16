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

    members = store._one("select count(*) as n from public.bot_links where telegram_id is not null")
    print("\nbot members:", members["n"])
    langs = store._all(
        "select coalesce(p.language, 'ar') as lang, count(*) as n from public.bot_links b"
        " join public.profiles p on p.id = b.user_id where b.telegram_id is not null"
        " group by 1 order by 2 desc")
    print("languages:", [(r["lang"], r["n"]) for r in langs])


if __name__ == "__main__":
    main()
