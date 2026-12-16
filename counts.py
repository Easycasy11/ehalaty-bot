"""Read-only member counts for the bot. Numbers only, no personal data."""
import bot


def main():
    store = bot._make_store()

    def one(sql):
        try:
            rows = store._all(sql)
            return rows[0]["n"] if rows else "?"
        except Exception as exc:
            return "FAILED: %s" % exc

    print("bot_members (bot_links with a telegram_id):",
          one("select count(*) as n from public.bot_links where telegram_id is not null"))
    print("profiles_total:", one("select count(*) as n from public.profiles"))
    try:
        cols = [c["column_name"] for c in store._all(
            "select column_name from information_schema.columns"
            " where table_schema = 'public' and table_name = 'bot_links' order by 1")]
    except Exception as exc:
        cols = ["FAILED: %s" % exc]
    print("bot_links columns:", cols)
    if "created_at" in cols:
        print("joined_bot_last_7d (bot_links.created_at):",
              one("select count(*) as n from public.bot_links"
                  " where telegram_id is not null and created_at >= now() - interval '7 days'"))
    else:
        print("joined_bot_last_7d (profiles.created_at of linked users):",
              one("select count(*) as n from public.bot_links b join public.profiles p on p.id = b.user_id"
                  " where b.telegram_id is not null and p.created_at >= now() - interval '7 days'"))
    if "created_at" in cols:
        print("joined_bot_last_24h (bot_links.created_at):",
              one("select count(*) as n from public.bot_links"
                  " where telegram_id is not null and created_at >= now() - interval '24 hours'"))
    print("profiles_with_points:", one("select count(*) as n from public.profiles where coalesce(points, 0) > 0"))
    print("bot_members_with_points:",
          one("select count(distinct b.user_id) as n from public.bot_links b"
              " join public.profiles p on p.id = b.user_id"
              " where b.telegram_id is not null and coalesce(p.points, 0) > 0"))


if __name__ == "__main__":
    main()
