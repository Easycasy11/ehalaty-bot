"""Single poller for a scheduled CI runner (GitHub Actions).

One process polls Telegram for RUN_MINUTES, then exits so the next scheduled
run can take over. A Postgres advisory lock makes sure two overlapping runs
never poll at the same time (Telegram rejects concurrent getUpdates).
"""
import logging
import os
import sys
import threading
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


HEARTBEAT_SECONDS = 60


def lock_watchdog():
    """Beat once a minute on the lock session, and leave the moment it is gone.

    The beat is the honest answer to "is a poller serving members right now": a log
    page can stall and a session listing can miss a pooled connection, but a row
    written a minute ago cannot. The same session check catches a worker whose
    database session died: it keeps calling Telegram without holding the lock, so
    every other run gets a 409 conflict while it serves nobody. Exiting here hands
    the poll over cleanly."""
    conn = globals().get("_LOCK_CONN")
    if conn is None:
        return
    run_id = os.environ.get("GITHUB_RUN_ID") or "local"
    while True:
        try:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
        except Exception:
            log.error("the lock session is gone; exiting so another run can poll")
            os._exit(1)
        try:
            cur.execute("insert into bot_heartbeat (id, last_beat) values (%s, now())"
                        " on conflict (id) do update set last_beat = now()", (run_id,))
            cur.close()
        except Exception:
            log.warning("heartbeat write failed", exc_info=True)
        time.sleep(HEARTBEAT_SECONDS)


SWEEP_EVERY_MINUTES = 30
REMINDER_EVERY_SECONDS = 30
GROWTH_EVERY_SECONDS = 60
REPOST_EVERY_SECONDS = 60


def reminders_forever():
    """Personal reminders go out on time, not on the 30-minute sweep."""
    import bot
    while True:
        try:
            bot.reminder_sweep()
        except Exception:
            log.exception("reminder sweep crashed")
        time.sleep(REMINDER_EVERY_SECONDS)


def growth_forever():
    """The daily channel post and the two-day nudge, checked every minute."""
    import bot
    while True:
        try:
            message_id = bot.daily_post_sweep()
            if message_id:
                log.info("daily post landed: message_id=%s", message_id)
        except Exception:
            log.exception("daily post crashed")
        try:
            told = bot.nudge_sweep()
            if told:
                log.info("nudge sweep: %s member(s)", told)
        except Exception:
            log.exception("nudge sweep crashed")
        time.sleep(GROWTH_EVERY_SECONDS)


def repost_forever():
    """The channel repost rotation: one post every half hour, checked each minute.

    The half hour is claimed in the database, so the GitHub workflow that runs
    every 30 minutes as a fallback can never post a second time in the same
    window."""
    import group_rotation
    import repost_rotation
    while True:
        try:
            message_id = repost_rotation.sweep()
            if message_id:
                log.info("repost landed: message_id=%s", message_id)
        except Exception:
            log.exception("repost sweep crashed")
        try:
            posted = group_rotation.sweep()
            for chat_id, new_id in (posted or {}).items():
                log.info("group repost landed: chat=%s message_id=%s", chat_id, new_id)
        except Exception:
            log.exception("group repost sweep crashed")
        time.sleep(REPOST_EVERY_SECONDS)


def sweep_forever():
    """One loop for the background work: auto-approval, promo orders, clawback and the weekly contest."""
    import bot
    while True:
        try:
            approved = bot.auto_approve_sweep()
            log.info("auto approve sweep: %s claim(s) approved", approved)
        except Exception:
            log.exception("auto approve sweep crashed")
        try:
            closed = bot.close_stale_claims_sweep()
            if closed:
                log.info("stale claim sweep: %s claim(s) closed on long-paused ads", closed)
        except Exception:
            log.exception("stale claim sweep crashed")
        try:
            told_admin, told_customer = bot.promo_sweep()
            if told_admin or told_customer:
                log.info("promo sweep: %s order(s) to the admin, %s decision(s) to customers",
                         told_admin, told_customer)
        except Exception:
            log.exception("promo sweep crashed")
        try:
            moved = bot.clawback_sweep()
            if moved:
                log.info("clawback sweep finished: %s member(s) charged", moved)
        except Exception:
            log.exception("clawback sweep crashed")
        try:
            paid = bot.contest_sweep()
            if paid:
                log.info("weekly contest: %s bonus(es) paid", paid)
        except Exception:
            log.exception("weekly contest crashed")
        try:
            bot.slots_alert_sweep()
        except Exception:
            log.exception("slot alert sweep crashed")
        try:
            told = bot.tickets_sweep()
            if told:
                log.info("ticket sweep: %s member(s) with a new ticket", told)
        except Exception:
            log.exception("ticket sweep crashed")
        try:
            bot.notice_sweep()
        except Exception:
            log.exception("notice sweep crashed")
        try:
            told = bot.first_task_sweep()
            if told:
                log.info("first task notice: %s member(s) told they can spend their points", told)
        except Exception:
            log.exception("first task sweep crashed")
        time.sleep(SWEEP_EVERY_MINUTES * 60)


def main():
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing")
    if not hold_lock():
        return
    threading.Thread(target=lock_watchdog, daemon=True).start()
    os.environ.setdefault("RUN_MINUTES", "350")
    import bot
    threading.Thread(target=sweep_forever, daemon=True).start()
    threading.Thread(target=reminders_forever, daemon=True).start()
    threading.Thread(target=growth_forever, daemon=True).start()
    threading.Thread(target=repost_forever, daemon=True).start()
    bot.main()


if __name__ == "__main__":
    main()
