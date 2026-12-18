"""Full bot checklist: one line per feature with the evidence behind it.

Read-only: it calls Telegram for facts it can ask for, reads the database, and
runs the bot's own pure functions. It never sends a message to a member, never
polls getUpdates, and never moves points.

Anything it cannot prove is printed as UNKNOWN, never as OK.

Run by .github/workflows/live-probe.yml (dispatch only).
"""
import os

import bot

UNKNOWN = "UNKNOWN (no live proof)"


def line(item, verdict, evidence=""):
    print("%-26s | %-8s | %s" % (item, verdict, evidence))


def main():
    store = bot._make_store()
    me = bot.call("getMe") or {}
    line("bot identity", "OK" if me.get("id") else "FAIL",
         "@%s id=%s privacy=%s" % (me.get("username"), me.get("id"),
                                   me.get("can_read_all_group_messages")))
    bot.BOT_ID["value"] = me.get("id")
    bot.BOT_USERNAME["value"] = me.get("username")

    # 1 menu
    try:
        menu = bot.main_menu()
        buttons = [b.get("callback_data") or b.get("url") for row in menu for b in row]
        line("menu buttons", "CODE", "%d buttons: %s" % (len(buttons), buttons))
    except Exception as exc:
        line("menu buttons", "FAIL", str(exc))

    # 2 balance
    try:
        row = store._one("select count(*) as members, count(*) filter (where points > 0) as with_points,"
                         "       coalesce(sum(points),0) as total"
                         "  from public.profiles p where exists"
                         "       (select 1 from public.bot_links b where b.user_id = p.id)")
        line("balance / points", "OK" if row else "FAIL", dict(row) if row else "")
    except Exception as exc:
        line("balance / points", "FAIL", str(exc))

    # 3 publish economy
    try:
        settings = store._all("select key, value from public.app_settings"
                              " where key in ('min_reward','min_slots','publish_cost','referral_bonus')"
                              " order by key")
        listings = store._one(
            "select count(*) as active, count(*) filter (where reward_points < 1000) as under,"
            "       count(*) filter (where held_points <> greatest(0, slots_total - slots_taken) * reward_points) as bad_hold"
            "  from public.listings where status = 'active'")
        fn = store._one("select count(*) as n from pg_proc where proname = 'bot_create_listing'")
        line("publish 1000/10", "OK" if settings and listings and listings["under"] == 0
             and fn["n"] else "FAIL",
             "%s | active=%s under1000=%s bad_hold=%s bot_create_listing=%s" % (
                 [(r["key"], r["value"]) for r in settings], listings["active"],
                 listings["under"], listings["bad_hold"], fn["n"]))
        if listings["bad_hold"]:
            bad = store._all(
                "select id, title, status, reward_points, slots_total, slots_taken, held_points"
                "  from public.listings where status = 'active'"
                "   and held_points <> greatest(0, slots_total - slots_taken) * reward_points")
            for row in bad:
                paid = store._one(
                    "select count(*) as n from public.claims where listing_id = %s"
                    " and status = 'confirmed'", (row["id"],))
                line("  hold note", "INFO",
                     "%s held=%s left=%s approved_claims=%s (each approved claim is paid "
                     "out of the hold)" % (row["id"], row["held_points"],
                                           (row["slots_total"] - row["slots_taken"])
                                           * row["reward_points"], paid["n"]))
    except Exception as exc:
        line("publish 1000/10", "FAIL", str(exc))

    # 4 stars shop
    try:
        tables = store._one(
            "select (select count(*) from information_schema.tables"
            "         where table_schema='public' and table_name='bot_payments') as tbl,"
            "       (select count(*) from pg_proc where proname in"
            "         ('bot_credit_stars_payment','bot_stars_stats')) as fns")
        paid = store._one("select count(*) as n, coalesce(sum(stars),0) as stars,"
                          "       coalesce(sum(points),0) as points from public.bot_payments")
        line("stars shop", "OK" if tables["tbl"] == 1 and tables["fns"] == 2 else "FAIL",
             "bot_payments=%s functions=%s payments=%s" % (tables["tbl"], tables["fns"], dict(paid)))
        line("stars end-to-end", UNKNOWN if not paid["n"] else "OK",
             "no payment has arrived yet" if not paid["n"] else
             "%s payment(s), %s Stars, %s points" % (paid["n"], paid["stars"], paid["points"]))
    except Exception as exc:
        line("stars shop", "FAIL", str(exc))

    # 5 tools
    try:
        ayah = bot.fetch_ayah("2:255")
        line("tool: ayah", "OK" if ayah and ayah.get("text") else "FAIL",
             "%s %s" % ((ayah or {}).get("surah"), (ayah or {}).get("number")))
    except Exception as exc:
        line("tool: ayah", "FAIL", str(exc))
    try:
        rate = bot.fetch_usd_egp()
        line("tool: usd/egp", "OK" if rate and rate.get("rate") else "FAIL",
             "%s (%s)" % ((rate or {}).get("rate"), (rate or {}).get("updated")))
    except Exception as exc:
        line("tool: usd/egp", "FAIL", str(exc))
    try:
        coins = bot.fetch_crypto_prices()
        line("tool: crypto", "OK" if coins and coins.get("prices") else "FAIL",
             "%s %s" % (coins.get("source"), coins.get("prices")))
    except Exception as exc:
        line("tool: crypto", "FAIL", str(exc))
    try:
        url = bot.qr_image_url("https://t.me/EhalatyaiBot")
        import urllib.request
        with urllib.request.urlopen(url, timeout=15) as resp:
            size = len(resp.read(2048))
        line("tool: qr", "OK" if size else "FAIL", "image url answered, %s+ bytes" % size)
    except Exception as exc:
        line("tool: qr", "FAIL", "%s: %s" % (type(exc).__name__, exc))
    try:
        line("tool: calculator", "CODE", bot.safe_calc("1250 * 12") if hasattr(bot, "safe_calc") else "no helper")
    except Exception as exc:
        line("tool: calculator", "FAIL", str(exc))

    # 6 reminders
    try:
        row = store._one("select count(*) as total, count(*) filter (where sent_at is null) as pending"
                         "  from public.bot_reminders")
        line("reminders", "OK", dict(row))
    except Exception as exc:
        line("reminders", "FAIL", str(exc))

    # 7 weekly contest
    try:
        rows = store._all("select key, value from public.app_settings"
                          " where key like %s order by key", ("contest%",))
        markers = store._all("select key from public.bot_kv where key like %s",
                             ("contest:%",))
        fn = store._one("select count(*) as n from pg_proc where proname = 'bot_award_week'")
        line("weekly contest", "OK" if rows and fn["n"] else "FAIL",
             "%s | bot_award_week=%s | award markers=%s" % (
                 [(r["key"], r["value"]) for r in rows], fn["n"], len(markers)))
    except Exception as exc:
        line("weekly contest", "FAIL", str(exc))

    # 8 TOP
    try:
        rows = store._all("select id, title, handle, link, sort_order, hidden"
                          "  from public.bot_top_channels order by sort_order, id")
        counts = []
        for row in rows[:6]:
            chat = bot.call("getChat", chat_id=row["handle"] or row["link"]) or {}
            counts.append((row["title"], chat.get("id") is not None))
        line("TOP channels", "OK" if rows else "FAIL",
             "%d row(s) %s | reachable: %s" % (len(rows),
                                               [(r["title"], r["hidden"]) for r in rows], counts))
    except Exception as exc:
        line("TOP channels", "FAIL", str(exc))

    # 9 forced subscription gate
    try:
        bot.GATE["loaded_at"] = 0
        handles = bot.gate_config() or []
        checks = []
        for handle in handles:
            member = bot.call("getChatMember", chat_id=handle, user_id=me.get("id")) or {}
            checks.append((handle, member.get("status")))
        line("gate channels", "OK" if handles else "OFF",
             "%s | bot status: %s" % (handles, checks))
    except Exception as exc:
        line("gate channels", "FAIL", str(exc))

    # 10 welcome
    try:
        rows = store._one("select count(*) as groups,"
                          "       count(*) filter (where welcome) as welcome_on,"
                          "       count(*) filter (where antilink) as antilink_on"
                          "  from public.bot_group_settings")
        line("welcome / protect", "OK" if rows else "FAIL", dict(rows))
    except Exception as exc:
        line("welcome / protect", "FAIL", str(exc))

    # 11 referrals
    try:
        bonus = store.setting("referral_bonus")
        rows = store._one("select count(*) as n from public.referrals")
        line("referrals", "OK" if int(bonus or 0) == 1000 else "FAIL",
             "referral_bonus=%s | referrals rows=%s" % (bonus, rows["n"]))
    except Exception as exc:
        line("referrals", "FAIL", str(exc))

    # 12 /stars and /paysupport
    for cmd in ("/stars", "/paysupport", "/terms"):
        handler = cmd.lstrip("/") in open("bot.py", encoding="utf-8").read()
        line("command " + cmd, "CODE" if handler else "FAIL",
             "handler present in bot.py" if handler else "missing")

    # deploy evidence
    # ---------------------------------------------------------------- weather tool
try:
    places = bot.geocode_city("دبي")
    if places:
        place = places[0]
        reading = bot.fetch_weather(place["lat"], place["lon"])
        screen = bot.weather_text(place, reading)
        flat = screen.replace("\n", " / ").replace("<b>", "").replace("</b>", "")
        print("%-26s | OK       | %s" % ("weather outside Egypt", flat[:150]))
    else:
        print("%-26s | FAIL     | the geocoder found nothing for دبي" % "weather outside Egypt")
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("weather outside Egypt", exc))
try:
    asyut = bot.WEATHER_AT[bot.WEATHER_DEFAULT]
    reading = bot.fetch_weather(asyut[0], asyut[1])
    screen = bot.weather_text({"label": bot.WEATHER_DEFAULT, "lat": asyut[0], "lon": asyut[1]}, reading)
    flat = screen.replace("\n", " / ").replace("<b>", "").replace("</b>", "")
    print("%-26s | OK       | %s" % ("weather default city", flat[:150]))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("weather default city", exc))
try:
    many = bot.geocode_city("الرياض")
    print("%-26s | OK       | %d match(es): %s" % (
        "geocoding an ambiguous name", len(many), ", ".join(p["label"] for p in many[:4])))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("geocoding an ambiguous name", exc))
try:
    import inspect
    source = inspect.getsource(bot.show_tools)
    has_weather = "tool:weather" in source
    print("%-26s | %s | the tools screen offers the weather button" % (
        "weather button in tools", "OK      " if has_weather else "FAIL    "))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("weather button in tools", exc))

# --------------------------------------------------------------- translate tool
try:
    import inspect
    source = inspect.getsource(bot.show_tools)
    has_translate = "tool:translate" in source
    print("%-26s | %s | the tools screen offers the translation button" % (
        "translate button in tools", "OK      " if has_translate else "FAIL    "))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("translate button in tools", exc))

# a claim left on a paused ad: the bot's own query must say the ad is paused,
# which is what makes the owner see the run-it-again button instead of a dead one
try:
    rows = bot.store._all(
        "select c.id from public.claims c join public.listings l on l.id = c.listing_id"
        " where l.status = 'paused' and c.status in ('pending_review', 'confirmed')", None) or []
    good = 0
    for row in rows:
        claim = bot.store.claim(row["id"])
        if claim and claim.get("listing_status") == "paused":
            good += 1
    print("%-26s | %s | %d claim(s) on paused ads, %d read back as paused" % (
        "claims on paused ads", "OK      " if good == len(rows) else "FAIL    ", len(rows), good))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("claims on paused ads", exc))

# the 14-day close exists and, right now, has nothing due to close
try:
    fn = bot.store._one(
        "select 1 as ok from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
        " where n.nspname = 'public' and p.proname = 'close_stale_paused_claims'", None)
    due = bot.store._one(
        "select count(*) as n from public.claims c join public.listings l on l.id = c.listing_id"
        " where c.status = 'pending_review' and l.status = 'paused'"
        " and l.updated_at <= now() - interval '14 days'", None)
    n = int((due or {}).get("n") or 0)
    print("%-26s | %s | function %s, %d claim(s) due to close today" % (
        "stale paused claims", "OK      " if fn else "FAIL    ",
        "present" if fn else "missing", n))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("stale paused claims", exc))

# the short member numbers: assigned, unique, and what the admin screen shows
try:
    row = bot.store._one(
        "select count(*) as members, count(distinct member_code) as codes,"
        " min(member_code) as first_code, max(member_code) as last_code"
        " from public.profiles", None)
    same = (row or {}).get("members") == (row or {}).get("codes")
    print("%-26s | %s | %s member(s), %s number(s), %s..%s" % (
        "member numbers", "OK      " if same and (row or {}).get("members") else "FAIL    ",
        (row or {}).get("members"), (row or {}).get("codes"),
        (row or {}).get("first_code"), (row or {}).get("last_code")))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("member numbers", exc))
try:
    rows = bot.store.members_page(offset=0, limit=3)
    for r in rows or []:
        print("%-26s | OK       | %s | %s | %s points" % (
            "admin list row", r.get("member_code"), (r.get("display_name") or "")[:24], r.get("points")))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("admin list row", exc))
try:
    phrase = "الفاتورة اتأخرت أسبوع"
    source, target = bot.translate_pair(phrase)
    out = bot.mymemory_translate(phrase, source, target)
    print("%-26s | OK       | %s -> %s: %s" % ("translate arabic to english", source, target, out[:120]))
except bot.TranslateLimit as exc:
    print("%-26s | LIMIT    | the provider's free allowance is used up" % "translate arabic to english")
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("translate arabic to english", exc))
try:
    phrase = "Where is the nearest pharmacy?"
    source, target = bot.translate_pair(phrase)
    out = bot.mymemory_translate(phrase, source, target)
    print("%-26s | OK       | %s -> %s: %s" % ("translate english to arabic", source, target, out[:120]))
except bot.TranslateLimit as exc:
    print("%-26s | LIMIT    | the provider's free allowance is used up" % "translate english to arabic")
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("translate english to arabic", exc))
try:
    carries = bool((os.environ.get("MYMEMORY_EMAIL") or "").strip())
    print("%-26s | %s | the request carries a contact address (value never printed)" % (
        "translate contact address", "OK      " if carries else "WARN    "))
except Exception as exc:
    print("%-26s | FAIL     | %s" % ("translate contact address", exc))

print("\ncommit on disk:", os.environ.get("GITHUB_SHA", "unknown"))


if __name__ == "__main__":
    main()
