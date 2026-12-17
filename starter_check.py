"""Prove what a brand-new signup gets, and that no existing balance moved.

It prints the starter setting, the triggers that fire when an account is made,
the functions that mention a starter balance, then creates one throwaway
signup through the same code path a real member goes through, prints its
balance and ledger rows, deletes it again, and compares a fingerprint of every
profile's points before and after.

Run by .github/workflows/starter-check.yml (dispatch only).
"""
import hashlib
import sys

import bot

TEST_TG = 990000001          # a Telegram id no real person can have
TEST_NAME = "starter check"


def all_rows(sql, params=None):
    return bot.store._all(sql, params)


def fingerprint():
    """count, sum and a hash of every (id, points) pair: nothing can move unseen."""
    row = bot.store._one(
        "select count(*) as n, coalesce(sum(points), 0) as total,"
        " coalesce(md5(string_agg(id::text || ':' || points::text, ',' order by id)), '') as digest"
        " from public.profiles")
    return dict(row)


def cleanup(user_id):
    for sql in (
        "delete from public.points_ledger where user_id = %s",
        "delete from public.bot_links where user_id = %s",
        "delete from public.bot_nudges where user_id = %s",
        "delete from public.profiles where id = %s",
        "delete from auth.users where id = %s",
    ):
        try:
            bot.store._exec(sql, (user_id,))
        except Exception as exc:
            print("  cleanup step failed (%s): %s" % (sql.split()[2], exc))


def main():
    store = bot.store
    print("== starter_points setting:", store.setting("starter_points", None))
    print("== triggers on auth.users")
    for row in all_rows(
            "select t.tgname, pg_get_triggerdef(t.oid) as def"
            " from pg_trigger t join pg_class c on c.oid = t.tgrelid"
            " where c.relname = 'users' and not t.tgisinternal order by t.tgname"):
        print("  ", dict(row))
    print("== functions whose source mentions a starter balance")
    for row in all_rows(
            "select p.oid::regprocedure::text as fn, pg_get_functiondef(p.oid) as source"
            " from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
            " where n.nspname not in ('pg_catalog', 'information_schema')"
            " and p.prosrc ilike %s order by 1", ("%starter%",)):
        print("=====", row["fn"])
        print(row["source"])

    before = fingerprint()
    print("== every profile before:", before)

    # the same call a real /start makes for a stranger
    profile = store.ensure_user(TEST_TG, None, TEST_NAME)
    if not profile:
        print("could not create the throwaway signup")
        return 1
    print("== the new signup:", {k: profile.get(k) for k in ("id", "display_name", "points", "invite_code")})
    ledger = all_rows("select delta, reason, kind, created_at from public.points_ledger"
                      " where user_id = %s order by created_at", (profile["id"],))
    print("== its ledger rows:", [dict(r) for r in ledger])

    cleanup(profile["id"])
    after = fingerprint()
    print("== every profile after cleanup:", after)
    print("== fingerprint identical:", before == after)

    ok = (int(store.setting("starter_points", 0) or 0) == 1000
          and int(profile.get("points") or 0) == 1000
          and len(ledger) == 1 and int(ledger[0]["delta"]) == 1000
          and before == after)
    print("== VERDICT:", "starter is 1000 and nobody else moved" if ok else "NOT as expected")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
