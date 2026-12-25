"""Set several numeric app settings at once, with a read-back that proves it.

A plain UPDATE per key (never an insert): a key that does not exist is reported
and nothing is written for it, so a typo can never create a setting the bot
never reads. Prints the old value, the new value and the value read back from
the database after the write.

Run by .github/workflows/set-setting-values.yml (dispatch only):

    PAIRS=contest_bonus_1=20000,contest_bonus_2=10000 python3 set_setting_values.py
"""
import os
import sys

import bot

ALLOWED = {
    "contest_enabled", "contest_weekday",
    "contest_bonus_1", "contest_bonus_2", "contest_bonus_3",
    "referral_bonus", "referral_cap", "starter_points", "publish_cost",
}


def main():
    pairs = [p.strip() for p in (os.environ.get("PAIRS") or "").split(",") if p.strip()]
    if not pairs:
        print("PAIRS is required, like contest_bonus_1=20000,contest_bonus_2=10000")
        return 1
    wanted = []
    for pair in pairs:
        key, _, value = pair.partition("=")
        key, value = key.strip(), value.strip()
        if key not in ALLOWED:
            print("refused: %r is not in the allowed list %s" % (key, sorted(ALLOWED)))
            return 1
        if not value.lstrip("-").isdigit():
            print("refused: %s=%r is not a whole number" % (key, value))
            return 1
        wanted.append((key, int(value)))
    store = bot.store
    failed = 0
    for key, value in wanted:
        row = store._one("select value from public.app_settings where key = %s", (key,))
        if not row:
            print("%s: no such setting, nothing written" % key)
            failed += 1
            continue
        print("%s: %s -> %s" % (key, row["value"], value))
        store._exec("update public.app_settings set value = %s where key = %s", (value, key))
    print("")
    print("read back from the database:")
    for key, value in wanted:
        row = store._one("select value from public.app_settings where key = %s", (key,))
        now = row["value"] if row else None
        print("  %s = %s %s" % (key, now, "OK" if now == value else "MISMATCH"))
        if now != value:
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
