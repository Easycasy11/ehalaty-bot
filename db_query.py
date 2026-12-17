"""Read-only SQL for support: runs one SELECT and prints the rows.

Refuses anything that is not a single SELECT or WITH statement, so it can never
change data. Used when a question needs a few rows and no screen shows them.

Run by .github/workflows/db-query.yml (dispatch only):
    SQL="select 1" python3 db_query.py
"""
import os
import sys

import bot


def main():
    sql = (os.environ.get("SQL") or "").strip()
    if not sql:
        print("SQL is required")
        return 1
    lowered = sql.lower().lstrip()
    if not (lowered.startswith("select") or lowered.startswith("with")):
        print("only select or with is allowed")
        return 1
    for word in ("insert ", "update ", "delete ", "drop ", "alter ", "create ",
                 "grant ", "revoke ", "truncate ", "call ", "perform "):
        if word in lowered:
            print("refusing: the statement contains %r" % word.strip())
            return 1
    try:
        # psycopg2 reads a bare % as a placeholder even with no parameters, so a
        # literal % in the query (like ilike '%point%') has to be doubled
        rows = bot.store._all(sql.replace("%", "%%"), None)
    except Exception as exc:
        print("query failed: %s" % exc)
        return 1
    print("rows: %d" % len(rows or []))
    for row in rows or []:
        print("  ", dict(row))
    return 0


if __name__ == "__main__":
    sys.exit(main())
