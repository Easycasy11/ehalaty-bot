"""Send one short notice to every bot member, each in their own language.

Safe to re-run: every result is written to public.bot_broadcast_log, so a
second run skips whoever was already messaged in this campaign, and skips
anyone who ever blocked the bot.

Rate: 15 messages a second by default (under Telegram's 30/s, and under the
20/s the owner asked for). A 429 waits retry_after and tries again, up to
three times per member.

Run by .github/workflows/broadcast.yml (dispatch only):
    BROADCAST_CAMPAIGN=economy-2026-12-16 BROADCAST_DRY_RUN=1 python3 broadcast.py
"""
import os
import sys
import time

import requests

import bot

CAMPAIGN = os.environ.get("BROADCAST_CAMPAIGN", "economy-2026-12-16")
DRY_RUN = os.environ.get("BROADCAST_DRY_RUN", "1") not in ("0", "false", "no", "")
RATE = float(os.environ.get("BROADCAST_RATE", "15"))
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API = "https://api.telegram.org/bot%s/sendMessage" % TOKEN

# Approved by the owner on 2026-12-16, verbatim (Arabic), EN/RU translated.
TEXT = {
    "ar": ("📢 <b>تحديث النقاط</b>\n\n"
           "المهمة بقت 1000 نقطة على الأقل، وأقل عدد أشخاص في الإعلان 10.\n"
           "يعني أقل إعلان = 10,010 نقطة (10 أشخاص × 1000 + 10 رسوم نشر).\n\n"
           "وكل الإعلانات الشغالة اتحدّثت للنظام الجديد مجانًا."),
    "en": ("📢 <b>Points update</b>\n\n"
           "A task now pays at least 1000 points, and a listing needs at least 10 people.\n"
           "The cheapest listing = 10,010 points (10 × 1000 + 10 publishing fee).\n\n"
           "Every active listing has been moved to the new rules for free."),
    "ru": ("📢 <b>Обновление баллов</b>\n\n"
           "Задание теперь стоит минимум 1000 баллов, а в объявлении нужно минимум 10 человек.\n"
           "Самое дешёвое объявление = 10 010 баллов (10 × 1000 + 10 за публикацию).\n\n"
           "И все активные объявления переведены на новые правила бесплатно."),
}


def recipients(store):
    return store._all(
        "select b.telegram_id, p.id as user_id, coalesce(p.language, 'ar') as lang,"
        "       coalesce(p.is_banned, false) as banned"
        "  from public.bot_links b join public.profiles p on p.id = b.user_id"
        " where b.telegram_id is not null"
        "   and not exists (select 1 from public.bot_broadcast_log g"
        "                    where g.campaign = %s and g.user_id = p.id)"
        "   and not exists (select 1 from public.bot_broadcast_log g"
        "                    where g.user_id = p.id and g.status = 'blocked')"
        " order by b.created_at", (CAMPAIGN,))


def send_one(telegram_id, text):
    """Returns (status, error). status is sent | blocked | failed."""
    payload = {"chat_id": telegram_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": True}
    for attempt in range(3):
        try:
            r = requests.post(API, json=payload, timeout=20)
        except Exception as exc:
            if attempt == 2:
                return "failed", "network: %s" % exc
            time.sleep(2)
            continue
        if r.status_code == 200:
            return "sent", None
        try:
            body = r.json()
        except Exception:
            body = {}
        desc = (body.get("description") or r.text or "")[:200]
        if r.status_code == 429:
            wait = (body.get("parameters") or {}).get("retry_after") or 3
            print("  429 on %s, waiting %ss" % (telegram_id, wait))
            time.sleep(float(wait) + 0.5)
            continue
        if r.status_code == 403:
            return "blocked", desc
        if r.status_code == 400 and "chat not found" in desc.lower():
            return "blocked", desc
        if attempt == 2:
            return "failed", "%s %s" % (r.status_code, desc)
        time.sleep(2)
    return "failed", "gave up"


def log(store, user_id, telegram_id, status, error):
    store._exec(
        "insert into public.bot_broadcast_log (campaign, user_id, telegram_id, status, error)"
        " values (%s, %s, %s, %s, %s)"
        " on conflict (campaign, user_id) do update"
        "   set status = excluded.status, error = excluded.error, created_at = now()",
        (CAMPAIGN, user_id, telegram_id, status, error))


def main():
    store = bot._make_store()
    rows = recipients(store)
    print("campaign:", CAMPAIGN, "| dry run:", DRY_RUN, "| rate:", RATE, "/s")
    print("recipients to try:", len(rows))

    by_lang = {}
    for row in rows:
        by_lang[row["lang"]] = by_lang.get(row["lang"], 0) + 1
    print("by language:", by_lang)

    if DRY_RUN:
        for lang in ("ar", "en", "ru"):
            print("\n----- %s -----\n%s" % (lang, TEXT[lang]))
        done = store._all("select status, count(*) as n from public.bot_broadcast_log"
                          " where campaign = %s group by 1 order by 1", (CAMPAIGN,))
        print("\nlogged so far in this campaign:", [(r["status"], r["n"]) for r in done])
        return 0

    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN is missing")
        return 1

    pause = 1.0 / RATE if RATE > 0 else 0
    counts = {"sent": 0, "blocked": 0, "failed": 0, "skipped_banned": 0}
    started = time.time()
    for index, row in enumerate(rows, 1):
        if row["banned"]:
            counts["skipped_banned"] += 1
            continue
        text = TEXT.get(row["lang"]) or TEXT["ar"]
        status, error = send_one(row["telegram_id"], text)
        log(store, row["user_id"], row["telegram_id"], status, error)
        counts[status] = counts.get(status, 0) + 1
        if index % 50 == 0:
            print("  %d/%d %s" % (index, len(rows), counts))
        time.sleep(pause)

    print("\n=== RESULT ===")
    print("campaign:", CAMPAIGN)
    print("tried:", len(rows))
    for key in ("sent", "blocked", "failed", "skipped_banned"):
        print("%s: %s" % (key, counts[key]))
    print("seconds:", round(time.time() - started, 1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
