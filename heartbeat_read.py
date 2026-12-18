"""Is a poller alive right now? Reads the beats the worker writes every minute.

Exit code 0 and VERDICT: ALIVE when the newest beat is fresh. Anything else is
silence: no worker is serving members.
"""
import os
import sys

STALE_SECONDS = 180


def main():
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        print("DATABASE_URL is missing")
        return 1
    import psycopg2
    conn = psycopg2.connect(dsn, connect_timeout=15, application_name="ehalaty-heartbeat-read")
    conn.autocommit = True
    cur = conn.cursor()
    cur.execute("select id, started_at, last_beat,"
                " extract(epoch from (now() - last_beat))::int as age_seconds"
                " from bot_heartbeat order by last_beat desc limit 5")
    rows = cur.fetchall()
    if not rows:
        print("no beats at all: no worker has written a heartbeat yet")
        print("VERDICT: SILENT")
        return 1
    for run_id, started, beat, age in rows:
        print("run %s | started %s | last beat %s | %ss ago" % (run_id, started, beat, age))
    age = rows[0][3]
    if age is not None and age <= STALE_SECONDS:
        print("VERDICT: ALIVE (newest beat %ss old, limit %ss)" % (age, STALE_SECONDS))
        return 0
    print("VERDICT: SILENT (newest beat %ss old, limit %ss)" % (age, STALE_SECONDS))
    return 1


if __name__ == "__main__":
    sys.exit(main())
