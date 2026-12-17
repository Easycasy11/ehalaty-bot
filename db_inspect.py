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


def main():
    if not NAME:
        print("FUNC is required")
        return 1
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
