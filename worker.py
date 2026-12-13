"""Single poller for a scheduled CI runner (GitHub Actions).

One process polls Telegram for RUN_MINUTES, then exits so the next scheduled
run can take over. A Postgres advisory lock makes sure two overlapping runs
never poll at the same time (Telegram rejects concurrent getUpdates).
"""
import logging
import os
import sys
import time

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ehalaty-worker")

LOCK_KEY = 918273645


def hold_lock():
    dsn = os.environ.get("DATABASE_URL", "").strip()
    if not dsn:
        log.info("no DATABASE_URL: running without a lock")
        return True
    try:
        import psycopg2
    except Exception:
        log.warning("psycopg2 missing: running without a lock")
        return True
    try:
        conn = psycopg2.connect(dsn, connect_timeout=15, application_name="ehalaty-bot")
        conn.autocommit = True
        cur = conn.cursor()
        cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,))
        got = cur.fetchone()[0]
    except Exception:
        log.exception("lock query failed")
        return False
    if not got:
        log.info("another worker holds the lock; exiting")
        return False
    log.info("advisory lock acquired")
    globals()["_LOCK_CONN"] = conn  # keep the session (and the lock) alive
    return True


def main():
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing")
    if not hold_lock():
        return
    os.environ.setdefault("RUN_MINUTES", "350")
    import bot
    bot.main()


if __name__ == "__main__":
    main()
