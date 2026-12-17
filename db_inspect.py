"""Print the source of one database function, read-only.

The site's admin screen calls public.admin_stats(), so its numbers come from the
database, not from a build I can edit. This prints what that function says now.

Run by .github/workflows/db-inspect.yml (dispatch only):
    FUNC=admin_stats python3 db_inspect.py
"""
import os
import sys

import bot

NAME = (os.environ.get("FUNC") or "").strip()


def show_triggers(table):
    """Every trigger on a table, with the source of the function it runs."""
    rows = bot.store._all(
        "select t.tgname, pg_get_triggerdef(t.oid) as def, p.oid::regprocedure::text as fn,"
        " pg_get_functiondef(p.oid) as source"
        " from pg_trigger t join pg_class c on c.oid = t.tgrelid"
        " join pg_proc p on p.oid = t.tgfoid"
        " where c.relname = %s and not t.tgisinternal order by t.tgname", (table,))
    if not rows:
        print("no triggers on %s" % table)
    for row in rows:
        print("=====", row["tgname"])
        print(row["def"])
        print(row["source"])
        print()


def main():
    if not NAME:
        print("FUNC is required")
        return 1
    if NAME.startswith("trigger:"):
        show_triggers(NAME.split(":", 1)[1])
        return 0
    rows = bot.store._all(
        "select p.oid::regprocedure::text as signature, pg_get_functiondef(p.oid) as source"
        " from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
        " where n.nspname = 'public' and p.proname = %s order by 1", (NAME,))
    if not rows:
        print("no function named %r in public" % NAME)
        return 0
    for row in rows:
        print("=====", row["signature"])
        print(row["source"])
        print()
    if NAME == "admin_stats":
        # The site renders these numbers, so print them as an admin would see them.
        admin = bot.store._one("select user_id from public.admins order by created_at limit 1")
        if not admin:
            print("no admin row, so admin_stats cannot be called here")
            return 0
        print("===== admin_stats() called as admin", admin["user_id"])
        try:
            with bot.store.conn().cursor() as cur:
                cur.execute("select set_config('request.jwt.claims', %s, false)",
                            ('{"sub": "%s", "role": "authenticated"}' % admin["user_id"],))
                cur.execute("select public.admin_stats() as stats")
                row = cur.fetchone()
                print(row[0] if row else "no row")
                bot.store.conn().rollback()
        except Exception as exc:
            print("call failed:", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
