"""Proves the once-a-day claim on the real database, with a throwaway key.

Two claims for the same day in a row: only the first may win. A new day claims
again, and releasing the day lets a retry through.
"""
import bot
import promo_rotation as pr

KEY = "promo_claim_check"


def main():
    store = bot.store
    store._exec("delete from public.bot_kv where key = %s", (KEY,))
    first = pr.claim_day(store, KEY, "2026-12-19")
    second = pr.claim_day(store, KEY, "2026-12-19")
    third = pr.claim_day(store, KEY, "2026-12-20")
    pr.release_day(store, KEY)
    fourth = pr.claim_day(store, KEY, "2026-12-19")
    store._exec("delete from public.bot_kv where key = %s", (KEY,))
    print("first claim won:", bool(first))
    print("second claim skipped:", not second)
    print("a new day claims again:", bool(third))
    print("release lets a retry in:", bool(fourth))
    ok = bool(first) and not second and bool(third) and bool(fourth)
    print("VERDICT:", "ONCE A DAY HOLDS" if ok else "BROKEN")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
