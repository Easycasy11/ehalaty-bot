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

CAMPAIGN = os.environ.get("BROADCAST_CAMPAIGN", "crypto-prices-2026-12-18")
DRY_RUN = os.environ.get("BROADCAST_DRY_RUN", "1") not in ("0", "false", "no", "")
RATE = float(os.environ.get("BROADCAST_RATE", "15"))
TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API = "https://api.telegram.org/bot%s/sendMessage" % TOKEN

# Every campaign keeps its own approved text, so a new notice never overwrites
# the words the owner already approved for an older one. Pick with
# BROADCAST_CAMPAIGN; an unknown name falls back to the crypto notice.
TEXTS = {}
TEXTS["crypto-prices-2026-12-18"] = {
    "ar": ("💵 <b>جديد في البوت</b>\n\n"
           "بقى فيه قسم «سعر عملات» فيه سعر الدولار و BTC و TON و ETH بالجنيه المصري، "
           "وبيتحدث لوحده كل 10 دقايق.\n\n"
           "تلاقيه في القائمة الرئيسية ← سعر عملات"),
    "en": ("💵 <b>New in the bot</b>\n\n"
           "There is now a «Prices» section with the dollar rate and BTC, TON and ETH "
           "in Egyptian pounds, and it updates by itself every 10 minutes.\n\n"
           "You will find it in the main menu → Prices"),
    "ru": ("💵 <b>Новое в боте</b>\n\n"
           "Появился раздел «Курсы»: курс доллара и BTC, TON и ETH в египетских фунтах, "
           "и он обновляется сам каждые 10 минут.\n\n"
           "Он в главном меню → Курсы"),
}

# The referral contest, 21–30 December 2026. Approved by the owner on
# 2026-12-20 with no point numbers in it, and that is why none appear here.
TEXTS["contest-2026-12-21"] = {
    "ar": ("🏆 مسابقة الإحالات — 10 أيام\n\n"
           "📅 من 21 لـ 30 ديسمبر\n"
           "🎯 اعمل دعوات في بوت إحالاتي، وكل صاحب دعوة بيعمل مهامه بيتحسب لك.\n"
           "🥇🥈🥉 المراكز التلاتة الأولى ليهم جوائز كبيرة.\n"
           "🎁 والباقي من اللي في الترتيب ليه مكافأة.\n"
           "📊 الترتيب النهائي بيتحسب آخر يوم المسابقة.\n"
           "ℹ️ الجوايز نقاط جوه البوت، مش كاش."),
    "en": ("🏆 Referral contest — 10 days\n\n"
           "📅 21 to 30 December\n"
           "🎯 Invite people to the Ehalaty bot. Every invite who does their tasks counts for you.\n"
           "🥇🥈🥉 The top three places get big prizes.\n"
           "🎁 Everyone else on the leaderboard gets a reward.\n"
           "📊 The final leaderboard is counted on the last day of the contest.\n"
           "ℹ️ Prizes are points inside the bot, not cash."),
    "ru": ("🏆 Конкурс приглашений — 10 дней\n\n"
           "📅 с 21 по 30 декабря\n"
           "🎯 Приглашай людей в бота Ehalaty. Каждое приглашение, которое выполнит задания, идёт тебе в зачёт.\n"
           "🥇🥈🥉 Первые три места получают крупные призы.\n"
           "🎁 Все остальные в таблице получают награду.\n"
           "📊 Итоговая таблица считается в последний день конкурса.\n"
           "ℹ️ Призы — это баллы внутри бота, не деньги."),
}

# The app is live. The owner approved these words on 2026-12-31, verbatim, and
# asked for no profit promise and no points framed as earnings: the only number
# in it is the daily bonus he wrote himself.
TEXTS["app-2026-12-31"] = {
    "ar": ("🚀 تطبيق إحالاتي بقى شغال!\n\n"
           "دلوقتي تقدر تفتح إحالاتي كتطبيق جوه تيليجرام — أسرع وأسهل من الأزرار.\n\n"
           "📣 شوف الإعلانات وافلترها زي ما تحب\n"
           "📤 أضف إعلانك من جوه التطبيق\n"
           "💰 تابع رصيدك وسجل نقاطك\n"
           "🏆 شوف ترتيبك في TOP والمسابقة\n"
           "🔥 خد مكافأة الدخول اليومية 30 نقطة\n"
           "🌐 التطبيق بثلاث لغات: عربي، إنجليزي، روسي\n\n"
           "اضغط زر «🌐 التطبيق» في قائمة البوت وابدأ."),
    "en": ("🚀 The Ehalaty app is live!\n\n"
           "You can now open Ehalaty as an app inside Telegram — faster and easier than the buttons.\n\n"
           "📣 Browse the ads and filter them how you like\n"
           "📤 Add your ad from inside the app\n"
           "💰 Follow your balance and your points history\n"
           "🏆 See your place in TOP and in the contest\n"
           "🔥 Take the daily login bonus, 30 points\n"
           "🌐 The app speaks three languages: Arabic, English, Russian\n\n"
           "Tap «🌐 App» in the bot menu and start."),
    "ru": ("🚀 Приложение Ehalaty запущено!\n\n"
           "Теперь Ehalaty открывается как приложение внутри Telegram — быстрее и удобнее кнопок.\n\n"
           "📣 Смотри объявления и фильтруй их как хочешь\n"
           "📤 Добавляй своё объявление прямо из приложения\n"
           "💰 Следи за балансом и историей баллов\n"
           "🏆 Смотри своё место в TOP и в конкурсе\n"
           "🔥 Забирай ежедневный бонус за вход — 30 баллов\n"
           "🌐 Приложение говорит на трёх языках: арабский, английский, русский\n\n"
           "Нажми «🌐 Приложение» в меню бота и начинай."),
}

TEXT = TEXTS.get(CAMPAIGN) or TEXTS["crypto-prices-2026-12-18"]


def recipients(store):
    return store._all(
        "select b.telegram_id, p.id as user_id, coalesce(p.language, 'ar') as lang,"
        "       coalesce(p.is_banned, false) as banned"
        "  from public.bot_links b join public.profiles p on p.id = b.user_id"
        " where b.telegram_id is not null"
        "   and not coalesce(p.is_test, false)"
        "   and p.merged_into is null"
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
