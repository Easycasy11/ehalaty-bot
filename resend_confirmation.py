"""Re-send the bot's own proof-received confirmation to one member.

This sends exactly the message the bot sends when a proof is stored, in the
member's own language, with the same two buttons. No new wording is written
here: the text comes from bot.claim_received_text().

It refuses to run unless SEND_CONFIRMATION is explicitly set to 1, and it only
ever messages the Telegram id it was given.

Run by .github/workflows/member-state.yml (dispatch only):
    TG_ID=8126933830 SEND_CONFIRMATION=1 python3 resend_confirmation.py
"""
import os
import sys

import bot

TG_ID = int(os.environ.get("TG_ID", "0") or 0)
SEND = os.environ.get("SEND_CONFIRMATION", "0") not in ("0", "", "false", "no")


def main():
    if not TG_ID:
        print("TG_ID is required")
        return 1
    if not SEND:
        print("SEND_CONFIRMATION is not set to 1, so nothing is sent")
        return 0
    profile = bot.store.linked_profile(TG_ID)
    if not profile:
        print("no profile is linked to this Telegram id, so nothing is sent")
        return 1
    bot.set_lang(profile.get("language"))
    text = bot.claim_received_text()
    keyboard = bot.claim_received_keyboard()
    print("sending to %s (profile %s, language %s):" % (TG_ID, profile["id"], profile.get("language")))
    print(text)
    result = bot.send(TG_ID, text, keyboard)
    print("telegram accepted it:", bool(result), "message_id:",
          (result or {}).get("message_id") if isinstance(result, dict) else result)
    return 0 if result else 1


if __name__ == "__main__":
    sys.exit(main())
