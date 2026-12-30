"""Exercise the app's write path end to end, on TEST profiles only.

It publishes a listing through the same function the app calls, has a second test
profile claim it, decides the claim as the owner, and proves a stranger cannot
decide it. Everything it creates is removed at the end: the listing, the claim and
the test ledger rows. A profile that is not marked is_test is refused outright.
"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse

import psycopg2
import psycopg2.extras

FAILS = []
CHECKED = [0]


def check(name, ok, detail=""):
    CHECKED[0] += 1
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   <<< " + str(detail)[:300]))
    if not ok:
        FAILS.append(name)


def sign(key, tg_id):
    user = json.dumps({"id": tg_id, "first_name": "Selftest", "username": "ehalaty_selftest",
                       "language_code": "ar"}, separators=(",", ":"))
    pairs = {"query_id": "AA" + hashlib.sha1(("%s-%s" % (tg_id, time.time())).encode()).hexdigest()[:14],
             "user": user, "auth_date": str(int(time.time()))}
    dcs = "\n".join("%s=%s" % (k, pairs[k]) for k in sorted(pairs))
    pairs["hash"] = hmac.new(key, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(pairs)


def main():
    owner_code = int(os.environ.get("OWNER_CODE", "1429"))
    other_code = int(os.environ.get("OTHER_CODE", "1430"))
    token_secret = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    key = hmac.new(b"WebAppData", token_secret.encode(), hashlib.sha256).digest()

    conn = psycopg2.connect(os.environ["DATABASE_URL"], connect_timeout=15)
    conn.autocommit = True
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    def profile(code):
        cur.execute("select id, member_code, display_name, points, coalesce(is_test,false) as is_test"
                    " from public.profiles where member_code = %s", (code,))
        row = cur.fetchone()
        if not row:
            raise SystemExit("no member %s" % code)
        if not row["is_test"]:
            raise SystemExit("member %s is NOT a test profile: refusing" % code)
        return row

    # Leftovers from an earlier failed run of this same test.
    leftovers = ("select id from public.listings where owner_id in"
                 " (select id from public.profiles where coalesce(is_test, false))"
                 " and title like 'إعلان اختبار%'")
    cur.execute("delete from public.claims where listing_id in (" + leftovers + ")")
    cur.execute("delete from public.points_ledger where listing_id in (" + leftovers + ")")
    cur.execute("delete from public.listings where id in (" + leftovers + ")")

    owner = profile(owner_code)
    other = profile(other_code)
    print("test profiles: %s (%s pts) and %s (%s pts)"
          % (owner["member_code"], owner["points"], other["member_code"], other["points"]))

    cur.execute("select public.bot_webapp_secret_set(%s) as ok", (key.hex(),))
    for row, tg in ((owner, 999000001), (other, 999000002)):
        cur.execute("insert into public.bot_links (telegram_id, user_id, telegram_username)"
                    " values (%s, %s, 'ehalaty_selftest') on conflict (telegram_id) do update"
                    " set user_id = excluded.user_id", (tg, row["id"]))

    def session(row, tg):
        cur.execute("select public.bot_webapp_open(%s) as out", (sign(key, tg),))
        out = cur.fetchone()["out"]
        if not out.get("ok"):
            raise SystemExit("could not sign in %s: %s" % (row["member_code"], out))
        return out["token"]

    owner_token = session(owner, 999000001)
    other_token = session(other, 999000002)

    # The owner needs points to publish: give a TEST profile enough, and record it
    # as a test grant so the ledger still explains every point it holds.
    cur.execute("select (select value from public.app_settings where key='publish_cost') as fee,"
                " (select value from public.app_settings where key='min_reward') as min_reward,"
                " (select value from public.app_settings where key='min_slots') as min_slots")
    s = cur.fetchone()
    reward = int(s["min_reward"] or 1000)
    slots = max(1, int(s["min_slots"] or 1))
    need = int(s["fee"] or 10) + reward * slots
    cur.execute("update public.profiles set points = points + %s where id = %s", (need + 1000, owner["id"]))
    cur.execute("insert into public.points_ledger (user_id, delta, reason, kind)"
                " values (%s, %s, 'test top-up for the app write path', 'grant')",
                (owner["id"], need + 1000))
    print("topped up the test profile by %s points" % (need + 1000))

    # ---- publish through the app's own function
    cur.execute("select public.bot_webapp_create_ad(%s, 'bot', %s, %s, %s, %s, %s) as out",
                (owner_token, "إعلان اختبار التطبيق", "https://t.me/ehalaty_selftest_bot",
                 "انضم للبوت وابعت سكرين شوت", reward, slots))
    made = cur.fetchone()["out"]
    check("the app publishes a listing", made.get("ok") is True, made)
    listing_id = made.get("id")

    cur.execute("select held_points, slots_total, reward_points, status::text as status"
                " from public.listings where id = %s", (listing_id,))
    row = cur.fetchone()
    check("the listing is active with the places and the hold the bot would set",
          row and row["status"] == "active" and row["slots_total"] == slots
          and row["held_points"] == reward * slots, row)

    cur.execute("select delta, reason from public.points_ledger where user_id = %s"
                " order by created_at desc limit 3", (owner["id"],))
    rows = cur.fetchall()
    check("the fee and the hold were charged in the same ledger the bot uses",
          any(r["reason"] == "publish fee" for r in rows)
          and any(r["reason"] == "reward held" for r in rows), rows)

    # A reward under the floor must be refused by the same rule.
    cur.execute("select public.bot_webapp_create_ad(%s, 'bot', 'too cheap', 'https://t.me/x', 'x', %s, 1) as out",
                (owner_token, max(1, reward - 1)))
    cheap = cur.fetchone()["out"]
    check("a reward under the minimum is refused by the database rule", cheap.get("ok") is False, cheap)

    # ---- a second test profile claims it
    cur.execute("select (public.bot_create_claim(%s, %s, %s)).id as id",
                (other["id"], listing_id, "اشتركت في البوت وبعت السكرين شوت"))
    claim_id = cur.fetchone()["id"]

    cur.execute("select public.bot_webapp_my_ads(%s) as out", (owner_token,))
    mine = cur.fetchone()["out"]
    pend = [c for a in (mine.get("ads") or []) if str(a["id"]) == str(listing_id)
            for c in (a.get("pending") or [])]
    check("the owner's panel shows the waiting claim with its proof",
          len(pend) == 1 and pend[0]["id"] == claim_id and "السكرين" in (pend[0]["proof"] or ""), pend)

    # ---- a stranger may not decide it
    cur.execute("select public.bot_webapp_decide_claim(%s, %s, true) as out", (other_token, claim_id))
    stranger = cur.fetchone()["out"]
    check("a member who does not own the listing is refused",
          stranger.get("ok") is False and stranger.get("error") == "not_owner", stranger)

    # ---- the owner approves, and the claimant is paid
    cur.execute("select points from public.profiles where id = %s", (other["id"],))
    before = cur.fetchone()["points"]
    cur.execute("select public.bot_webapp_decide_claim(%s, %s, true) as out", (owner_token, claim_id))
    decided = cur.fetchone()["out"]
    check("the owner approves the claim from the app", decided.get("ok") is True, decided)
    cur.execute("select points from public.profiles where id = %s", (other["id"],))
    after = cur.fetchone()["points"]
    check("the claimant was paid the reward", after - before == reward, (before, after, reward))

    cur.execute("select public.bot_webapp_decide_claim(%s, %s, true) as out", (owner_token, claim_id))
    again = cur.fetchone()["out"]
    check("the same claim cannot be paid twice", again.get("ok") is False, again)

    # ---- round three: the owner's numbers, the daily bonus, suggested ads
    cur.execute("select public.bot_webapp_ad_open(%s, %s) as out", (other_token, listing_id))
    opened = cur.fetchone()["out"]
    check("opening an ad from the app is counted",
          opened.get("ok") is True and opened.get("counted") is True, opened)
    cur.execute("select public.bot_webapp_ad_open(%s, %s) as out", (other_token, listing_id))
    check("the same member opening the same ad again is not counted twice",
          cur.fetchone()["out"].get("counted") is False)
    cur.execute("select public.bot_webapp_ad_open(%s, %s) as out", (owner_token, listing_id))
    check("the owner's own open is never counted", cur.fetchone()["out"].get("counted") is False)

    cur.execute("select public.bot_webapp_ad_stats(%s) as out", (owner_token,))
    mine = [a for a in (cur.fetchone()["out"].get("ads") or []) if str(a["id"]) == str(listing_id)]
    check("the owner's numbers show the opens, the finished task and the rate",
          len(mine) == 1 and mine[0]["opens"] == 1 and mine[0]["done"] == 1
          and mine[0]["rate"] == 100, mine)
    cur.execute("select public.bot_webapp_ad_stats(%s) as out", (other_token,))
    check("another member's panel never shows someone else's ad",
          not [a for a in (cur.fetchone()["out"].get("ads") or [])
               if str(a["id"]) == str(listing_id)])

    cur.execute("select count(*) as n from public.bot_daily_bonus"
                " where user_id = %s and bonus_date = (now() at time zone 'Africa/Cairo')::date",
                (other["id"],))
    paid_before = cur.fetchone()["n"] > 0
    cur.execute("select public.bot_webapp_take_daily(%s) as out", (other_token,))
    first = cur.fetchone()["out"]
    cur.execute("select public.bot_webapp_take_daily(%s) as out", (other_token,))
    second = cur.fetchone()["out"]
    check("the app pays the daily bonus once and refuses the second tap the same day",
          first.get("ok") is True and second.get("ok") is True and second.get("paid") is False
          and first.get("paid") is (not paid_before), (first, second, paid_before))
    cur.execute("select public.bot_webapp_daily(%s) as out", (other_token,))
    day = cur.fetchone()["out"]
    check("after paying, the app shows today's bonus as taken",
          day.get("ok") is True and day.get("taken") is True, day)
    cur.execute("select public.bot_daily_bonus(%s, (now() at time zone 'Africa/Cairo')::date, 30) as bal",
                (other["id"],))
    check("the bot's own bonus refuses the same day once the app paid",
          cur.fetchone()["bal"] is None)

    cur.execute("select public.bot_webapp_suggest(%s, 3) as out", (other_token,))
    sug = cur.fetchone()["out"]
    rows = sug.get("ads") or []
    check("suggested ads honour the limit the app asks for",
          sug.get("ok") is True and 0 < len(rows) <= 3, len(rows))
    check("a suggested ad is never one the member owns or already claimed",
          all(str(a["id"]) != str(listing_id) for a in rows),
          [str(a["id"]) for a in rows])

    cur.execute("select count(*) as n from public.bot_slot_alerts_due(200) where owner_id = %s",
                (owner["id"],))
    check("the low-places alert never targets a test profile", cur.fetchone()["n"] == 0)

    # ---- the platform's cover never comes back as the owner's points
    # The 16/12 free raise (sql/bot_economy_raise_all.sql) and topup_hold.py lift a
    # listing's hold without charging anybody. Pausing or deleting such an ad must
    # return only what the owner paid, or the cover turns into spendable points.
    cover = 5000000
    made_ids = [listing_id]
    extra = 2 * (int(s["fee"] or 10) + reward * slots) + 1000
    cur.execute("update public.profiles set points = points + %s where id = %s", (extra, owner["id"]))
    cur.execute("insert into public.points_ledger (user_id, delta, reason, kind)"
                " values (%s, %s, 'test top-up for the hold-cover check', 'grant')", (owner["id"], extra))

    def publish(title):
        cur.execute("select public.bot_webapp_create_ad(%s, 'bot', %s, %s, %s, %s, %s) as out",
                    (owner_token, title, "https://t.me/ehalaty_selftest_bot",
                     "انضم للبوت وابعت سكرين شوت", reward, slots))
        out = cur.fetchone()["out"]
        if not out.get("ok"):
            raise SystemExit("could not publish %s: %s" % (title, out))
        made_ids.append(out["id"])
        return out["id"]

    def balance():
        cur.execute("select points from public.profiles where id = %s", (owner["id"],))
        return cur.fetchone()["points"]

    covered_id = publish("إعلان اختبار الغطاء")
    cur.execute("update public.listings set held_points = held_points + %s where id = %s", (cover, covered_id))
    before = balance()
    cur.execute("select status::text as status, held_points from public.bot_set_listing_status(%s, %s, 'paused')",
                (covered_id, owner["id"]))
    paused_row = cur.fetchone()
    gained = balance() - before
    check("pausing an ad whose hold the platform raised returns only what the owner paid",
          gained == reward * slots and paused_row["held_points"] == 0,
          "gained %s, expected %s, row %s" % (gained, reward * slots, paused_row))

    deleted_id = publish("إعلان اختبار الغطاء 2")
    cur.execute("update public.listings set held_points = held_points + %s where id = %s", (cover, deleted_id))
    before = balance()
    cur.execute("select public.bot_delete_listing(%s, %s)", (deleted_id, owner["id"]))
    gained = balance() - before
    cur.execute("select count(*) as n from public.listings where id = %s", (deleted_id,))
    gone = cur.fetchone()["n"] == 0
    check("deleting such an ad also returns only what the owner paid",
          gained == reward * slots and gone, "gained %s, expected %s, gone %s" % (gained, reward * slots, gone))

    if os.environ.get("KEEP") == "1":
        third = profile(other_code + 1)
        cur.execute("select (public.bot_create_claim(%s, %s, %s)).id as id",
                    (third["id"], listing_id, "عملت المهمة وبعت السكرين شوت"))
        print("a second waiting claim from test profile %s: %s" % (third["member_code"], cur.fetchone()["id"]))
        # Leave the listing paused with its claim pending so a screenshot can show
        # the owner's panel, then a later run with KEEP=0 clears it.
        cur.execute("update public.listings set status = 'paused' where id = %s", (listing_id,))
        print("KEEP=1: left listing %s paused with claim %s for a screenshot" % (listing_id, claim_id))
        print("\n%d checks, %d failed" % (CHECKED[0], len(FAILS)))
        return

    # ---- clean up everything this test made
    for lid in made_ids:
        cur.execute("delete from public.claims where listing_id = %s", (lid,))
        cur.execute("delete from public.points_ledger where listing_id = %s", (lid,))
        cur.execute("delete from public.listings where id = %s", (lid,))
    cur.execute("delete from public.points_ledger where user_id = %s and reason = 'test top-up for the hold-cover check'"
                " and created_at > now() - interval '20 minutes'", (owner["id"],))
    cur.execute("delete from public.claims where listing_id = %s", (listing_id,))
    cur.execute("delete from public.points_ledger where listing_id = %s", (listing_id,))
    cur.execute("delete from public.points_ledger where user_id = %s and reason in"
                " ('test top-up for the app write path', 'claim reward')"
                " and created_at > now() - interval '10 minutes'", (owner["id"],))
    cur.execute("delete from public.listings where id = %s", (listing_id,))
    cur.execute("update public.profiles set points = %s where id = %s", (owner["points"], owner["id"]))
    cur.execute("update public.profiles set points = %s where id = %s", (other["points"], other["id"]))
    cur.execute("delete from public.points_ledger where user_id = %s and reason = 'claim reward'"
                " and created_at > now() - interval '10 minutes'", (other["id"],))
    if not paid_before:
        cur.execute("delete from public.bot_daily_bonus where user_id = %s"
                    " and bonus_date = (now() at time zone 'Africa/Cairo')::date", (other["id"],))
        cur.execute("delete from public.points_ledger where user_id = %s and kind = 'daily'"
                    " and created_at > now() - interval '10 minutes'", (other["id"],))
        print("removed the daily bonus row this run paid")
    cur.execute("delete from public.bot_app_sessions where token in (%s, %s)", (owner_token, other_token))
    print("cleaned up: the listing, the claim, the test ledger rows and both sessions")

    print("\n%d checks, %d failed" % (CHECKED[0], len(FAILS)))
    if FAILS:
        print("failed:", FAILS)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
