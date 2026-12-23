"""Mark a claim settled without paying anything.

For a claim whose reward can no longer come out of a hold (the listing closed
before the owner reviewed it), where the member was already made whole another
way. This changes only the claim's status, so the 24h auto-approval sweep can
never pay the same claim a second time. It moves no points and sends no message.

Dry by default; CONFIRM=1 changes the status.

Run by .github/workflows/settle-claims.yml (dispatch only):
    CLAIM_IDS=a,b python3 settle_claims.py
    CLAIM_IDS=a,b CONFIRM=1 python3 settle_claims.py
"""
import os
import sys

import bot

CLAIM_IDS = [c.strip() for c in (os.environ.get("CLAIM_IDS") or "").replace("\n", ",").split(",") if c.strip()]
CONFIRM = (os.environ.get("CONFIRM") or "0").strip().lower() not in ("0", "", "false", "no")


def main():
    if not CLAIM_IDS:
        print("CLAIM_IDS is required")
        return 1
    store = bot.store
    print("confirm:", CONFIRM, "claims:", CLAIM_IDS)
    for claim_id in CLAIM_IDS:
        claim = store.claim(claim_id)
        if not claim:
            print("%s: no such claim" % claim_id)
            continue
        print("%s: status=%s listing=%r reward=%s claimant_points=%s"
              % (claim_id, claim["status"], claim.get("title"), claim.get("reward_points"),
                 claim.get("claimant_points")))
        if claim["status"] != "pending_review":
            print("   skipped: status is %s" % claim["status"])
            continue
        if not CONFIRM:
            print("   would set status=confirmed, nothing paid (CONFIRM is not set)")
            continue
        store._exec(
            "update public.claims set status = 'confirmed', reviewed_at = now()"
            " where id = %s and status = 'pending_review'", (claim_id,))
        fresh = store.claim(claim_id) or {}
        print("   after: status=%s reviewed_at=%s reviewed_by=%s"
              % (fresh.get("status"), fresh.get("reviewed_at"), fresh.get("reviewed_by")))
        print("   claimant points after: %s (before %s)"
              % (fresh.get("claimant_points"), claim.get("claimant_points")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
