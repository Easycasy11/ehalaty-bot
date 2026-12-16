"""Free the poller advisory lock, deliberately and visibly.

Dry by default: it prints who holds the lock and the last thing that session
did. With UNLOCK_APPLY=1 it terminates that database session, which releases
the lock so the next bot run can take over.

Only run this when nothing is actually polling (getupdates_check.py says the
bot is silent): terminating the session does not kill the old process, it only
stops it from blocking a new worker.
"""
import os
import sys

import bot

LOCK_KEY = 918273645
APPLY = os.environ.get("UNLOCK_APPLY", "0") in ("1", "true", "yes", "on")


def holders(store):
    return store._all(
        "select l.pid, a.usename, a.state, a.backend_start, a.query_start,"
        "       left(a.query, 80) as last_query"
        "  from pg_locks l join pg_stat_activity a on a.pid = l.pid"
        " where l.locktype = 'advisory' and l.objid = %s and l.granted"
        " order by a.backend_start", (LOCK_KEY,))


def main():
    store = bot._make_store()
    rows = holders(store)
    print("lock holders:", [dict(r) for r in rows])
    if not rows:
        print("the lock is already free; nothing to do")
        return 0
    if not APPLY:
        print("\ndry run: nothing changed. Set UNLOCK_APPLY=1 to terminate these sessions.")
        return 0
    for row in rows:
        res = store._one("select pg_terminate_backend(%s) as ok", (row["pid"],))
        print("terminated pid %s -> %s" % (row["pid"], (res or {}).get("ok")))
    left = holders(store)
    print("holders after:", [dict(r) for r in left])
    return 0 if not left else 1


if __name__ == "__main__":
    sys.exit(main())
