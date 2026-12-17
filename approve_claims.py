"""Approve the named claims and tell each claimant, with the bot's own message.

Only the claim ids in CLAIM_IDS are touched. Each must still be pending_review;
anything else is skipped and reported. After a successful approval the claimant
gets the same acceptance text the bot sends when an owner approves, in their own
language, with the same button.

    CLAIM_IDS=a,b python3 approve_claims.py            # show only, changes nothing
    CLAIM_IDS=a,b CONFIRM=1 python3 approve_claims.py  # approve and notify
"""
import os
import sys

import bot
from store import StoreError

CLAIM_IDS = [c.strip() for c in os.environ.get("CLAIM_IDS", "").replace("\n", ",").split(",") if c.strip()]
CONFIRM = os.environ.get("CONFIRM", "0") not in ("0", "", "false", "no")


def main():
    if not CLAIM_IDS:
        print("CLAIM_IDS is required")
        return 1
    print("confirm:", CONFIRM, "claims:", CLAIM_IDS)
    store = bot.store
    for claim_id in CLAIM_IDS:
        claim = store.claim(claim_id)
        if not claim:
            print("%s: no such claim" % claim_id)
            continue
        owner = store.profile(claim["owner_id"]) or {}
        print("%s: status=%s listing=%r owner=%s owner_points=%s claimant=%s reward=%s"
              % (claim_id, claim["status"], claim.get("title"), owner.get("display_name"),
                 owner.get("points"), claim["claimant_id"], claim.get("reward_points")))
        print("   claimant points now: %s" % claim.get("claimant_points"))
        if claim["status"] != "pending_review":
            print("   skipped: status is %s" % claim["status"])
            continue
        if not CONFIRM:
            print("   would approve and notify (CONFIRM is not set)")
            continue
        try:
            store.approve_claim(claim_id, claim["owner_id"])
        except StoreError as exc:
            print("   approve failed: %s" % exc)
            continue
        fresh = store.claim(claim_id) or {}
        print("   after approve: status=%s" % fresh.get("status"))
        after = store.profile(claim["claimant_id"]) or {}
        print("   claimant points after: %s" % after.get("points"))
        tg = store.telegram_id_for(claim["claimant_id"])
        bot.set_lang(after.get("language"))
        text = bot.claim_accepted_text(fresh.get("title") or claim.get("title"),
                                       fresh.get("reward_points") or claim.get("reward_points"))
        print("   sending to %s: %s" % (tg, text.replace("\n", " / ")))
        result = bot.send(tg, text, bot.claim_accepted_keyboard())
        print("   telegram accepted it: %s message_id=%s"
              % (bool(result), (result or {}).get("message_id") if isinstance(result, dict) else result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
