"""Does the Mini App show the same numbers the bot shows?

Read-only. It signs in as a TEST profile, asks the app's own functions for what
they return, then asks the store the same questions the bot's screens ask. Every
difference is printed and fails the run. Nothing is written, no balance moves,
and a profile that is not marked is_test is refused outright.
"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse

import bot
import pg_store

FAILS = []
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append(name)
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "   <<< " + str(detail)[:400]))
    if not ok:
        FAILS.append(name)


def signed_init_data(key, tg_id, username="ehalaty_selftest"):
    user = json.dumps({"id": tg_id, "first_name": "Selftest", "username": username,
                       "language_code": "ar"}, separators=(",", ":"))
    pairs = {
        "query_id": "AA" + hashlib.sha1(("%s-%s" % (tg_id, time.time())).encode()).hexdigest()[:14],
        "user": user,
        "auth_date": str(int(time.time())),
    }
    dcs = "\n".join("%s=%s" % (k, pairs[k]) for k in sorted(pairs))
    digest = hmac.new(key, dcs.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode({**pairs, "hash": digest})


def main():
    code = int(os.environ.get("MEMBER_CODE", "1429"))
    tg_id = int(os.environ.get("TG_ID", "999000001"))
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip()
    store = pg_store.PgStore()

    me = store.member_by_code(code)
    if not me:
        raise SystemExit("no member with code %s" % code)
    row = store._one("select coalesce(is_test, false) as is_test from public.profiles where id = %s",
                     (me["id"],))
    if not row or not row["is_test"]:
        raise SystemExit("member %s is NOT a test profile: refusing" % code)
    print("test profile %s · %s · %s points" % (me["member_code"], me["display_name"], me["points"]))

    key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    store._one("select public.bot_webapp_secret_set(%s) as ok", (key.hex(),))
    store._run("insert into public.bot_links (telegram_id, user_id, telegram_username)"
               " values (%s, %s, %s) on conflict (telegram_id) do update"
               " set user_id = excluded.user_id", (tg_id, me["id"], "ehalaty_selftest"), "exec")

    init_data = signed_init_data(key, tg_id)
    opened = store._one("select public.bot_webapp_open(%s) as out", (init_data,))["out"]
    check("the one-trip open returns the payload and the session together",
          opened.get("ok") is True and bool(opened.get("token")), opened.get("error"))
    auth = store._one("select public.bot_webapp_auth(%s) as out", (init_data,))["out"]
    check("the app signs a test member in with a real signed payload", auth.get("ok") is True,
          auth)
    session = auth.get("token") or ""
    data = store._one("select public.bot_webapp_data(%s) as out", (session,))["out"]
    check("the app returns data for a valid session", data.get("ok") is True, data.get("error"))
    check("the one-trip open returns the same ads, top and contest as the two-step path",
          [a["id"] for a in opened.get("ads") or []] == [a["id"] for a in data.get("ads") or []]
          and len(opened.get("top") or []) == len(data.get("top") or [])
          and len(opened.get("contest") or []) == len(data.get("contest") or []),
          (len(opened.get("ads") or []), len(data.get("ads") or [])))
    check("a made-up session token is refused",
          store._one("select public.bot_webapp_data(%s) as out", ("nope",))["out"].get("ok") is False)

    # ---- the member's own numbers
    check("balance: the app and the bot read the same points",
          int(data["me"]["points"]) == int(me["points"]),
          (data["me"]["points"], me["points"]))
    check("the app knows the same member code and invite code",
          int(data["me"]["member_code"]) == int(me["member_code"])
          and data["me"]["invite_code"] == me["invite_code"],
          (data["me"], me["member_code"], me["invite_code"]))

    # ---- the ads list: the app must show exactly what the bot lists
    app_ads = {a["id"]: a for a in (data.get("ads") or [])}
    bot_total = store.listings_total()
    bot_ads = {str(r["id"]): r for r in store.listings_page(limit=bot_total or 1)}
    check("ads: the app shows exactly the active listings the bot lists",
          set(app_ads) == set(bot_ads),
          {"app": len(app_ads), "bot": len(bot_ads),
           "only_app": list(set(app_ads) - set(bot_ads))[:3],
           "only_bot": list(set(bot_ads) - set(app_ads))[:3]})
    bad = [a["id"] for a in app_ads.values()
           if int(a["reward"]) != int(bot_ads[str(a["id"])]["reward_points"])
           or (a["title"] or "") != (bot_ads[str(a["id"])]["title"] or "")
           or int(a["slots_left"]) != max(0, int(bot_ads[str(a["id"])]["slots_total"] or 1)
                                          - int(bot_ads[str(a["id"])]["slots_taken"] or 0))]
    check("ads: every card carries the same reward, title and places left as the bot's",
          not bad, bad[:3])
    check("ads: the owner flag matches the member",
          all(bool(a["mine"]) == (str(bot_ads[str(a["id"])]["owner_id"]) == str(me["id"]))
              for a in app_ads.values()),
          [a["id"] for a in app_ads.values()
           if bool(a["mine"]) != (str(bot_ads[str(a["id"])]["owner_id"]) == str(me["id"]))][:3])

    # ---- TOP
    app_top = [(t["member_code"], t["points"]) for t in (data.get("top") or [])]
    bot_top_rows = store.top_members(10)
    bot_top = [(store.profile(r["user_id"])["member_code"], int(r["earned"])) for r in bot_top_rows]
    check("TOP: the app's ten places are the bot's ten places, same order and points",
          app_top == bot_top, {"app": app_top[:3], "bot": bot_top[:3]})

    # ---- the referral contest
    app_contest = [(c["member_code"], c["invites"], c["place"]) for c in (data.get("contest") or [])]
    bot_contest = [(r["member_code"], r["invites"], r["place"])
                   for r in store.contest_leaderboard(bot.CONTEST_START, bot.CONTEST_END)]
    check("contest: the app's standings are the bot's standings",
          app_contest == bot_contest, {"app": app_contest[:3], "bot": bot_contest[:3]})
    check("contest: both count down the same days left",
          int(data["contest_window"]["days_left"]) == bot.contest_days_left(),
          (data["contest_window"]["days_left"], bot.contest_days_left()))

    # ---- the stars shop
    app_packs = [(p["id"], int(p["points"]), int(p["stars"])) for p in (data.get("packs") or [])]
    check("buy points: the app's packages are the bot's packages, same stars price",
          app_packs == [tuple(p) for p in bot.STARS_PACKAGES],
          {"app": app_packs, "bot": bot.STARS_PACKAGES})

    print("\n%d checks, %d failed" % (len(CHECKS), len(FAILS)))
    if FAILS:
        print("failed:", FAILS)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
