"""Prove the live forced-subscription gate: settings, Telegram, and the verdict.

Reads gate_channels from the database, then asks Telegram for each channel
whether one telegram id is a member, using the same functions the bot uses. No
message is sent to anyone.

Run by .github/workflows/gate-check.yml (dispatch only):

    TG_ID=123456 python3 gate_check.py     # defaults to the owner's own id
"""
import os
import sys

import bot


def main():
    wanted = (os.environ.get("TG_ID") or "").strip()
    if not wanted:
        row = bot.store.admin_telegram_id() or {}
        wanted = str((row or {}).get("telegram_id") if isinstance(row, dict) else row)
    if not wanted.isdigit():
        print("no telegram id to check (TG_ID missing and no admin id)")
        return 1
    tg_id = int(wanted)

    enabled = int(bot.store.setting("gate_enabled", 0) or 0)
    raw = bot.store.setting_text("gate_channels") or bot.store.setting_text("gate_channel") or ""
    print("gate_enabled:", enabled)
    print("gate_channels:", raw)
    handles = bot.gate_config()
    print("loaded entries:", handles)
    if not handles:
        print("VERDICT: the gate is off (no entries loaded)")
        return 0

    blocked = []
    for entry in handles:
        label, ref, link = bot.gate_parts(entry)
        answer = bot.membership(tg_id, entry, force=True)
        state = {True: "member", False: "NOT a member", None: "cannot tell (bot not admin?)"}[answer]
        print("- %-18s ref=%s link=%s -> %s" % (label, ref, link or "-", state))
        # the exact button the member sees, built by the same function send_gate uses
        print("  button: %s -> %s" % (label, bot.gate_link(entry) or "(no button)"))
        if answer is False:
            blocked.append(label)

    print("VERDICT: %s" % ("blocked until joining: " + ", ".join(blocked) if blocked else "all joined, no block"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
