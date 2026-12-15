"""One-off diagnostic: prove the LIVE poller's reminder thread is running.

It writes a single reminder row for a chat id that cannot exist, waits for the
running worker's sweep to pick it up, prints whether the row was marked as sent,
then deletes the row. Nothing is sent to any person and nothing is left behind.

Run by .github/workflows/live-probe.yml (dispatch only).
"""
import datetime
import sys
import time

import bot

FAKE_CHAT = 7777777777777


def main():
    store = bot._make_store()
    due = bot.local_now() - datetime.timedelta(minutes=1)
    row = store.add_reminder(FAKE_CHAT, "probe: live reminder thread", due)
    reminder_id = (row or {}).get("id")
    if not reminder_id:
        print("could not write the probe reminder")
        return 1
    print("probe reminder id:", reminder_id)
    ok = False
    try:
        for attempt in range(12):
            time.sleep(10)
            seen = store._one("select sent_at from public.bot_reminders where id = %s", (reminder_id,))
            if seen and seen.get("sent_at"):
                print("the live worker picked it up after ~%ss: sent_at=%s" % ((attempt + 1) * 10, seen["sent_at"]))
                ok = True
                break
            print("waiting for the live worker... %ss" % ((attempt + 1) * 10))
    finally:
        store._exec("delete from public.bot_reminders where id = %s", (reminder_id,))
        print("probe row deleted")
    print("LIVE REMINDER THREAD:", "OK" if ok else "NOT RUNNING")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
