"""Read-only audit of the data behind each bot feature. Counts and settings only,
no names, no emails, no message bodies.

Run by .github/workflows/live-probe.yml.
"""
import bot


def main():
    store = bot._make_store()

    def rows(sql, params=None):
        try:
            return store._all(sql, params)
        except Exception as exc:
            print("  query failed: %s" % exc)
            return []

    def count(sql):
        out = rows(sql)
        return out[0]["n"] if out else "?"

    print("profiles:", count("select count(*) as n from public.profiles"))
    print("telegram links:", count("select count(*) as n from public.bot_links"))
    print("referrals:", count("select count(*) as n from public.referrals"))
    print("points_ledger rows:", count("select count(*) as n from public.points_ledger"))
    for row in rows("select type::text as t, status::text as s, count(*) as n"
                    " from public.listings group by 1, 2 order by 1, 2"):
        print("listings %s/%s: %s" % (row["t"], row["s"], row["n"]))
    for row in rows("select status::text as s, count(*) as n from public.claims group by 1 order by 1"):
        print("claims %s: %s" % (row["s"], row["n"]))
    for label, sql in (("newest listing", "select max(created_at) as t from public.listings"),
                       ("newest claim", "select max(created_at) as t from public.claims"),
                       ("newest ledger row", "select max(created_at) as t from public.points_ledger")):
        out = rows(sql)
        print("%s: %s" % (label, out[0]["t"] if out else "?"))
    for key in ("referral_bonus", "publish_cost", "min_reward", "starter_points"):
        print("setting %s = %s" % (key, store.setting(key)))
    for key in ("gate_channels", "gate_channel"):
        print("setting %s = %s" % (key, store.setting_text(key)))
    print("setting gate_enabled = %s" % store.setting("gate_enabled"))
    print("bot_kv keys:", [r["key"] for r in rows("select key from public.bot_kv order by key")])


if __name__ == "__main__":
    main()
