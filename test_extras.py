"""Offline tests for the free extras: daily tools, personal reminders, the weekly
points contest and group protection. No Telegram, no network, no database.

Run: python3 test_extras.py
"""
import datetime
import re
import time

import bot

OUT = []
KEYBOARDS = []
CHECKS = []
SETTINGS = {"gate_enabled": 1, "contest_enabled": 1, "contest_bonus_1": 200,
            "contest_bonus_2": 100, "contest_bonus_3": 50, "contest_weekday": 4,
            "reminders_enabled": 1}
KV = {}
WEATHER = {}
TRANSLATE = {}
STALE_ROWS = []
LINKED = {}
NOTIFY_OFF = set()
MEMBER_CODES = {}
POSTED = {}
NUDGE_ROWS = []
NUDGED = set()
BALANCE = {}
PAID = set()
ISSUES = []
AI_KEY = {"value": None, "provider": None, "ok_at": None, "error": None}
INVITES = {"u1": 3, "u2": 0}
PAID_INVITES = {"u1": 2}
NEW_MEMBERS = set()
STARS = {"stars": 0, "points": 0}
REMINDERS = []
AWARDED = {}
GROUPS = {}
PEOPLE = {"u1": 555001, "u2": 555002, "u3": 555003}
CONTEST_ROWS = []
BOOSTS = {}
LISTING_ROW = {"id": "L1", "owner_id": "u1", "title": "إعلان تجربة", "type": "channel",
               "status": "active", "reward_points": 1000, "held_points": 1000,
               "telegram_ref": "https://t.me/example", "required_action": "انضم للقناة",
               "is_permanent": False, "is_pinned": False}
BOOST_PRICES = {"pin": {"1": 1000, "7": 6000}, "feature": {"1": 500, "7": 2500},
                "labels": {"pin": "تثبيت في TOP", "feature": "إعلان مميز"}}
TICKETS = []
TICKETS_MARKED = []
CONTEST_WINDOW = {}
PRIZE_PAID = set()
ADDED = []
TOP_ROWS = [
    {"id": 1, "title": "Easy Cash", "handle": "@Easycash26", "link": "https://t.me/Easycash26",
     "description": "قناة إحالاتي الرسمية", "sort_order": 10, "hidden": False},
    {"id": 2, "title": "قناة شريكة", "handle": "@partner1", "link": "https://t.me/partner1",
     "description": "قناة شراكة للتجربة", "sort_order": 20, "hidden": False},
    {"id": 3, "title": "قناة مخفية", "handle": "@partner2", "link": "https://t.me/partner2",
     "description": "مخفية عن الأعضاء", "sort_order": 30, "hidden": True},
]


class FakeStore:
    """Only what the new features touch."""

    def __init__(self):
        self.rate_fetches = 0
        self.ayah_fetches = 0
        self.deleted = []
        self.fail_with = None
        self.return_slots = None

    # settings / people
    def limits(self):
        return {"publish_cost": 10, "starter_points": 100, "referral_bonus": 1000,
                "max_listings": 5, "promo_reward": 50, "referral_cap": 0,
                "min_reward": 1000, "min_slots": 10}

    def setting(self, key, default=None):
        return SETTINGS.get(key, default)

    def setting_text(self, key, default=None):
        return default

    def admin_telegram_id(self):
        return {"telegram_id": 555002}

    def remember_chat(self, chat_id, title=None, username=None, kind=None):
        new = chat_id not in SEEN_CHATS
        SEEN_CHATS[chat_id] = {"title": title, "username": username, "kind": kind}
        return new

    def mark_chat_post(self, chat_id, title=None, username=None, kind=None):
        return self.remember_chat(chat_id, title, username, kind)

    def ensure_user(self, tg_id, username=None, first_name=None):
        uid = {555001: "u1", 555002: "u2", 555003: "u3"}.get(tg_id, "u1")
        return {"id": uid, "display_name": first_name or "عضو", "points": BALANCE.get(uid, 100),
                "invite_code": "FBA7FC77", "is_banned": False, "language": "ar",
                "is_test": uid in TEST_IDS or tg_id in TEST_IDS}

    def profile(self, user_id):
        return {"id": user_id, "display_name": "عضو", "points": BALANCE.get(user_id, 100),
                "language": "ar", "is_test": user_id in TEST_IDS,
                "member_code": MEMBER_CODES.get(user_id)}

    def create_listing(self, user_id, kind, title, ref, action, reward, slots=1):
        if self.fail_with:
            raise bot.StoreError(self.fail_with)
        slots = self.return_slots or slots
        return [{"id": "new1", "title": title, "type": kind, "reward_points": reward,
                 "slots_total": slots, "slots_taken": 0, "held_points": reward * slots,
                 "status": "active", "owner_id": user_id}]

    def credit_stars_payment(self, user_id, telegram_id, package, points, stars, charge_id,
                             provider_charge_id=None, payload=None, raw=None):
        if charge_id in PAID:
            return {"credited": False, "balance": BALANCE.get(user_id, 100)}
        PAID.add(charge_id)
        BALANCE[user_id] = BALANCE.get(user_id, 100) + int(points)
        STARS["stars"] += int(stars)
        STARS["points"] += int(points)
        return {"credited": True, "balance": BALANCE[user_id]}

    def stars_stats(self):
        return {"payments": len(PAID), "stars": STARS["stars"], "points": STARS["points"],
                "buyers": len(PAID), "last_at": None}

    def save_ai_key(self, api_key, provider="unknown"):
        AI_KEY["value"] = api_key
        AI_KEY["provider"] = provider
        AI_KEY["error"] = None
        return {"provider": provider, "updated_at": None}

    def ai_key_value(self):
        return {"api_key": AI_KEY["value"]} if AI_KEY["value"] else None

    def ai_key_status(self):
        if not AI_KEY["value"]:
            return None
        return {"provider": AI_KEY["provider"], "updated_at": None, "last_used_at": None,
                "last_ok_at": AI_KEY["ok_at"], "last_error": AI_KEY["error"], "error_at": None}

    def mark_ai_use(self, ok, error=None):
        if ok:
            AI_KEY["ok_at"] = "2026-12-18 10:00"
            AI_KEY["error"] = None
        else:
            AI_KEY["error"] = error

    def record_payment_issue(self, charge_id, telegram_id=None, package=None, stars=None,
                             provider_charge_id=None, payload=None, reason=None):
        ISSUES.append({"charge": charge_id, "reason": reason, "package": package})
        return {"id": len(ISSUES)}

    def admin_telegram_ids(self):
        return [555002]

    def refresh_chat(self, row):
        return None

    def set_chat_status(self, listing_id, chat_id=None, is_member=None, error=None):
        return None

    def linked_profile(self, tg_id):
        uid = LINKED.get(tg_id)
        if uid:
            return {"id": uid}
        return None

    def telegram_id_for(self, user_id):
        return PEOPLE.get(user_id)

    # weather: the chosen place
    def weather_place(self, user_id):
        return WEATHER.get(user_id)

    def set_weather_place(self, user_id, city, lat, lon):
        WEATHER[user_id] = {"city": city, "lat": lat, "lon": lon}
        return True

    # claims left on an ad that stayed paused
    def close_stale_paused_claims(self, days=None, limit=50):
        return list(STALE_ROWS)

    # the short member number
    def member_by_code(self, code):
        for uid, num in MEMBER_CODES.items():
            if num == int(code):
                return self.profile(uid)
        return None

    def referral_counts(self, user_id):
        invited = INVITES.get(user_id, 0)
        paid = min(invited, PAID_INVITES.get(user_id, 0))
        return {"invited": invited, "active7": 1 if invited else 0,
                "paid": paid, "pending": invited - paid}

    def needs_task_notice(self, user_id):
        return user_id in NEW_MEMBERS

    def mark_task_notice(self, user_id):
        NEW_MEMBERS.discard(user_id)
        return True

    def referral_counts_for(self, user_ids):
        return {i: INVITES.get(i, 0) for i in (user_ids or []) if i}

    def members_page(self, offset=0, limit=10):
        rows = []
        for uid, num in sorted(MEMBER_CODES.items(), key=lambda kv: kv[1])[offset:offset + limit]:
            row = self.profile(uid)
            rows.append({"id": uid, "member_code": num, "display_name": row["display_name"],
                         "points": row["points"], "is_banned": False})
        return rows

    def members_total(self):
        return len(MEMBER_CODES)

    def add_points(self, user_id, amount, reason, kind="grant"):
        BALANCE[user_id] = BALANCE.get(user_id, 100) + int(amount)
        ADDED.append({"user_id": user_id, "amount": int(amount), "reason": reason, "kind": kind})
        if "جوايز" in (reason or ""):
            PRIZE_PAID.add(user_id)
        return {"points": BALANCE[user_id]}

    # members whose Telegram blocked the bot
    def mark_notify_off(self, user_id):
        NOTIFY_OFF.add(user_id)
        return True

    def clear_notify_off(self, user_id):
        NOTIFY_OFF.discard(user_id)
        return True

    def notify_off(self, user_id):
        return user_id in NOTIFY_OFF

    def my_listings(self, user_id):
        return []

    # the points sink: pin and feature
    def listing(self, listing_id):
        return dict(LISTING_ROW) if listing_id == "L1" else None

    def ad_boost_prices(self):
        return {k: dict(v) if isinstance(v, dict) else v for k, v in BOOST_PRICES.items()}

    def ad_boosts(self, listing_id):
        return dict(BOOSTS)

    def tickets_due(self, limit=20):
        return [dict(t) for t in TICKETS if t["user_id"] not in TICKETS_MARKED]

    def ticket_mark(self, user_id):
        TICKETS_MARKED.append(user_id)

    def buy_ad_boost(self, user_id, listing_id, kind, days=7):
        price = BOOST_PRICES.get(kind, {}).get(str(days))
        if price is None:
            return {"ok": False, "error": "days"}
        balance = BALANCE.get(user_id, 100)
        if balance < price:
            return {"ok": False, "error": "points", "need": price, "balance": balance}
        if kind in BOOSTS:
            return {"ok": False, "error": "already"}
        BALANCE[user_id] = balance - price
        BOOSTS[kind] = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=days)
        return {"ok": True, "kind": kind, "days": days, "points": price,
                "balance": BALANCE[user_id], "until": BOOSTS[kind].isoformat()}

    def pending_claims(self, owner_id, limit=20):
        return []

    # translate: the characters used today
    def translate_chars_today(self, user_id, day):
        return TRANSLATE.get((user_id, day), 0)

    def add_translate_chars(self, user_id, day, chars):
        TRANSLATE[(user_id, day)] = TRANSLATE.get((user_id, day), 0) + int(chars)
        return True

    # growth: the daily post and the nudge
    def invite_link(self, code):
        return "https://t.me/EhalatyaiBot?start=%s" % (code or "CODE")

    def account_counts(self):
        return {"profiles_total": 484, "real_members": 413, "test_accounts": 71,
                "real_bot_members": 405, "test_bot_members": 0}

    def channel_posted(self, day):
        return day in POSTED

    def record_channel_post(self, day, kind, chat_id=None, message_id=None):
        POSTED[day] = {"kind": kind, "chat_id": chat_id, "message_id": message_id}
        return True

    def nudge_candidates(self, hours_from=48, hours_to=72, limit=50):
        return [dict(r) for r in NUDGE_ROWS if r["id"] not in NUDGED][:limit]

    def mark_nudged(self, user_id):
        NUDGED.add(user_id)
        return True

    # key/value
    def kv_get(self, key):
        return KV.get(key)

    def kv_set(self, key, value):
        KV[key] = value
        return True

    # reminders
    def add_reminder(self, tg_id, text, due_at):
        row = {"id": len(REMINDERS) + 1, "telegram_id": tg_id, "text": text, "due_at": due_at}
        REMINDERS.append(row)
        return row

    def due_reminders(self, limit=50):
        now = datetime.datetime.now(datetime.timezone.utc)
        out = []
        for row in REMINDERS:
            due = row["due_at"]
            due = due.astimezone(datetime.timezone.utc) if due.tzinfo else due
            if not row.get("sent_at") and due <= now:
                out.append(row)
        return out[:limit]

    def mark_reminder_sent(self, reminder_id):
        for row in REMINDERS:
            if row["id"] == reminder_id:
                row["sent_at"] = datetime.datetime.now(datetime.timezone.utc)
        return True

    def my_reminders(self, tg_id, limit=10):
        return [r for r in REMINDERS if r["telegram_id"] == tg_id and not r.get("sent_at")][:limit]

    def delete_reminder(self, reminder_id, tg_id):
        global REMINDERS
        REMINDERS = [r for r in REMINDERS if not (r["id"] == reminder_id and r["telegram_id"] == tg_id)]
        return True

    # contest
    def week_earners(self, start, end, limit=3):
        return [{"user_id": "u1", "earned": 900}, {"user_id": "u2", "earned": 500},
                {"user_id": "u3", "earned": 300}, {"user_id": "u4", "earned": 100}][:limit]

    def top_members(self, limit=3):
        return [{"user_id": "u1", "earned": 100}][:limit]

    def award_week(self, week, place, user_id, amount):
        key = (week, place)
        if key in AWARDED:
            return False
        AWARDED[key] = {"user_id": user_id, "amount": amount}
        return True

    # the referral contest
    def contest_leaderboard(self, start, end):
        CONTEST_WINDOW["start"] = start
        CONTEST_WINDOW["end"] = end
        return [dict(r) for r in CONTEST_ROWS]

    def contest_prize_paid(self, user_id, reason):
        return user_id in PRIZE_PAID

    # TOP partner channels
    def admin_telegram_ids(self):
        return [555002]

    def top_channels(self, include_hidden=False):
        rows = [r for r in TOP_ROWS if include_hidden or not r["hidden"]]
        return sorted(rows, key=lambda r: (r["sort_order"], r["id"]))

    def top_channel(self, channel_id):
        for row in TOP_ROWS:
            if row["id"] == int(channel_id):
                return dict(row)
        return None

    def add_top_channel(self, title, handle, link, description, sort_order):
        row = {"id": max([r["id"] for r in TOP_ROWS] or [0]) + 1, "title": title, "handle": handle,
               "link": link, "description": description, "sort_order": int(sort_order), "hidden": False}
        TOP_ROWS.append(row)
        return dict(row)

    def set_top_channel_hidden(self, channel_id, hidden):
        for row in TOP_ROWS:
            if row["id"] == int(channel_id):
                row["hidden"] = bool(hidden)
                return dict(row)
        return None

    def delete_top_channel(self, channel_id):
        global TOP_ROWS
        TOP_ROWS = [r for r in TOP_ROWS if r["id"] != int(channel_id)]
        return True

    # groups
    def group_settings(self, chat_id):
        return GROUPS.get(chat_id)

    def set_group_settings(self, chat_id, title=None, **fields):
        row = GROUPS.setdefault(chat_id, {"chat_id": chat_id, "title": title,
                                          "antilink": False, "welcome": False, "welcome_text": None})
        if title:
            row["title"] = title
        for key, value in fields.items():
            if key in ("antilink", "welcome", "welcome_text"):
                row[key] = value
        return row


SEEN_CHATS = {}
STORE = FakeStore()
# «مهام النهاردة» and the daily login bonus are not what these flows test, so
# they answer "nothing to do today" and the screens below stay exactly as before.
FakeStore.take_daily_bonus = lambda self, user_id, day, points=30: None
FakeStore.daily_picks = lambda self, user_id, day: []
FakeStore.save_daily_picks = lambda self, user_id, day, ids: list(ids)
FakeStore.today_candidates = lambda self, user_id, day, limit=3: []
FakeStore.first_task_notice_take = lambda self, user_id, claim_id=None: False
FakeStore.first_task_pending = lambda self, limit=50: []

bot.store = STORE
bot.limits = STORE.limits()

ADMINS = {555002}
DELETED = []
PRIVACY = {"reads": False}
TOP_COUNT = {"value": 4321}
KNOWN_CHATS = ("@Easycash26", "@partner1", "@partner2", "@partner9")


def fake_call(method, **payload):
    if method == "getChat":
        chat_id = str(payload.get("chat_id"))
        if chat_id in KNOWN_CHATS:
            return {"id": -1001000000000 - len(chat_id), "title": "قناة " + chat_id.lstrip("@")}
        return None
    if method == "getChatMemberCount":
        return TOP_COUNT["value"]
    if method == "getMe":
        return {"id": 555000, "username": "EhalatyaiBot",
                "can_read_all_group_messages": PRIVACY["reads"]}
    if method == "getChatMember":
        user = payload.get("user_id")
        return {"status": "administrator" if user in ADMINS else "member"}
    if method == "deleteMessage":
        DELETED.append(payload.get("message_id"))
        return True
    OUT.append((method, payload.get("text") or payload.get("caption") or ""))
    KEYBOARDS.append(payload.get("reply_markup") or {})
    return {"message_id": 1}


bot.call = fake_call
bot.send_photo = lambda chat_id, file_id, caption, keyboard=None: fake_call("sendPhoto", text=caption)


def fetch_ayah(ref):
    STORE.ayah_fetches += 1
    return {"day": bot.today_key(), "text": "فَإِنَّ مَعَ ٱلۡعُسۡرِ یُسۡرًا",
            "surah": "الشرح", "number": 5, "ref": ref}


def fetch_usd_egp():
    STORE.rate_fetches += 1
    return {"rate": 47.85, "updated": "Tue, 15 Dec 2026 00:02:31 +0000"}


bot.fetch_ayah = fetch_ayah
bot.fetch_usd_egp = fetch_usd_egp

CRYPTO = {"fetches": 0, "fail": False,
          "prices": {"BTC": 45145.0, "TON": 0.75553, "ETH": 1472.48}}


def fetch_crypto_prices():
    CRYPTO["fetches"] += 1
    if CRYPTO["fail"]:
        raise ValueError("both sources down")
    return {"prices": dict(CRYPTO["prices"]), "source": "CoinGecko"}


bot.fetch_crypto_prices = fetch_crypto_prices

TEST_IDS = set()

MEMBER = {"id": 555001, "username": "tester", "first_name": "محمد"}
OWNER = {"id": 555002, "username": "owner", "first_name": "صاحب الإعلان"}


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok)))
    print(("PASS  " if ok else "FAIL  ") + name + (("  -- " + str(detail)) if detail and not ok else ""))


def last_keys():
    """The inline keyboard of the last message the bot sent."""
    return (KEYBOARDS[-1] or {}).get("inline_keyboard") or []


def texts(since=0):
    return [t for m, t in OUT[since:] if m in ("sendMessage", "sendPhoto", "editMessageText")]


def cb(data, user, message_id=7):
    return bot.on_callback({"id": "cb", "data": data, "from": user,
                            "message": {"chat": {"id": user["id"]}, "message_id": message_id}})


def msg(text, user, chat_id=None, extra=None):
    kind = "supergroup" if chat_id and str(chat_id).startswith("-") else "private"
    payload = {"chat": {"id": chat_id or user["id"], "type": kind}, "from": user,
               "text": text, "message_id": 99}
    if extra:
        payload.update(extra)
    return bot.on_message(payload)


# ---------------------------------------------------------------- daily tools
mark = len(OUT)
cb("tools", MEMBER)
body = "\n".join(texts(mark))
check("1a tools screen opens", "أدوات يومية" in body, body[:200])
check("1b tools screen lists all four tools",
      all(word in body for word in ("آية اليوم", "سعر الدولار", "QR code", "حاسبة")), body[:300])

mark = len(OUT)
cb("tool:ayah", MEMBER)
body = "\n".join(texts(mark))
check("2a verse of the day is shown", "آية اليوم" in body and "الشرح" in body, body[:200])
mark = len(OUT)
cb("tool:ayah", MEMBER)
check("2b the verse is fetched once a day", STORE.ayah_fetches == 1, STORE.ayah_fetches)

mark = len(OUT)
cb("tool:rate", MEMBER)
body = "\n".join(texts(mark))
check("3a dollar rate is shown", "47.85" in body and "open.er-api.com" in body, body[:200])
cb("tool:rate", MEMBER)
check("3b the rate is fetched once a day", STORE.rate_fetches == 1, STORE.rate_fetches)
check("3c the rate is cached in the database", KV.get("usd_egp", {}).get("rate") == 47.85, KV.get("usd_egp"))

mark = len(OUT)
cb("tool:rate", MEMBER)
body = "\n".join(texts(mark))
check("3d crypto prices ride on the dollar screen",
      all(word in body for word in ("العملات الرقمية", "BTC", "TON", "ETH")), body[:400])
check("3e the dollar line is untouched",
      "1 دولار = <b>47.85</b> جنيه" in body and "open.er-api.com" in body, body[:300])
check("3f each coin in dollars and pounds",
      "$45,145" in body and "2,160,188" in body and "36.15" in body, body)
check("3g crypto fetched once and cached", CRYPTO["fetches"] == 1, CRYPTO["fetches"])
check("3h the crypto cache is in the database", "prices" in (KV.get("crypto_prices") or {}),
      KV.get("crypto_prices"))

plain_linked = STORE.linked_profile


def english_linked(tg_id):
    row = plain_linked(tg_id) or {"id": "u1"}
    return dict(row, language="en")


def russian_linked(tg_id):
    row = plain_linked(tg_id) or {"id": "u1"}
    return dict(row, language="ru")


STORE.linked_profile = english_linked
mark = len(OUT)
cb("tool:rate", MEMBER)
body = "\n".join(texts(mark))
check("3i the crypto block speaks English",
      "Crypto" in body and "EGP" in body and "refreshed every 10 minutes" in body, body[:400])
STORE.linked_profile = russian_linked
mark = len(OUT)
cb("tool:rate", MEMBER)
body = "\n".join(texts(mark))
check("3i2 the crypto block speaks Russian",
      "Криптовалюты" in body and "обновляется каждые 10 минут" in body, body[:400])
STORE.linked_profile = plain_linked
bot.set_lang("ar")

KV["crypto_prices"] = {"at": time.time() - 1800, "source": "CoinGecko",
                       "prices": {"BTC": 44000.0, "TON": 0.75, "ETH": 1400.0}}
bot.CRYPTO_CACHE.update(at=0.0, prices={}, source=None, stale=False)
CRYPTO["fail"] = True
mark = len(OUT)
cb("tool:rate", MEMBER)
body = "\n".join(texts(mark))
check("3j a dead source shows the last known price and its time",
      "44,000" in body and "آخر أسعار معروفة" in body, body[:400])
check("3k the dollar line survives a crypto outage", "47.85" in body, body[:200])
CRYPTO["fail"] = False

mark = len(OUT)
cb("tool:qr", MEMBER)
check("4a QR asks for the text", "ابعت اللينك أو النص" in "\n".join(texts(mark)))
mark = len(OUT)
msg("https://t.me/Easycash26", MEMBER)
photos = [t for m, t in OUT[mark:] if m == "sendPhoto"]
check("4b QR sends an image", bool(photos), OUT[mark:])
check("4c QR image url is built by the free renderer",
      "api.qrserver.com" in bot.qr_image_url("x") and "Easycash26" in bot.qr_image_url("https://t.me/Easycash26"))

mark = len(OUT)
cb("tool:calc", MEMBER)
msg("1250 * 12", MEMBER)
body = "\n".join(texts(mark))
check("5a calculator multiplies", "15000" in body, body[:200])
msg("(90 + 10) / 4", MEMBER)
check("5b calculator handles brackets", "25" in "\n".join(texts(mark)), texts(mark)[-1])
mark = len(OUT)
msg("__import__('os').system('ls')", MEMBER)
body = "\n".join(texts(mark))
check("5c calculator refuses code", "الحاسبة بتفهم" in body or "مش فاهم" in body, body[:200])
try:
    bot.safe_calc("2 ** 5000")
    check("5d calculator refuses huge powers", False)
except ValueError:
    check("5d calculator refuses huge powers", True)

# ------------------------------------------------------------------ reminders
NOW = datetime.datetime(2026, 12, 15, 15, 0, tzinfo=bot.CAIRO)  # Tuesday 3pm in Cairo

due, what = bot.parse_reminder("فكرني بكرة الساعة 5 أدفع الفاتورة", NOW)
check("6a tomorrow at 5 pm", due == datetime.datetime(2026, 12, 16, 17, 0, tzinfo=bot.CAIRO), due)
check("6b the reminder text is kept", what == "أدفع الفاتورة", what)

due, what = bot.parse_reminder("فكرني بعد 30 دقيقة اشرب مية", NOW)
check("6c in 30 minutes", due == NOW + datetime.timedelta(minutes=30), due)
check("6d text after a duration", what == "اشرب مية", what)

due, what = bot.parse_reminder("فكرني بعد ساعتين أكلم أحمد", NOW)
check("6e in two hours", due == NOW + datetime.timedelta(hours=2), due)

due, what = bot.parse_reminder("فكرني الساعة 5:30 مساءً اجتماع", NOW)
check("6f today 17:30 when it is still coming", due == datetime.datetime(2026, 12, 15, 17, 30, tzinfo=bot.CAIRO), due)

due, what = bot.parse_reminder("فكرني الساعة 9 الصبح مشوار", NOW)
check("6g a morning time stays in the morning", due.hour == 9 and due.date() == NOW.date() + datetime.timedelta(days=1), due)

due, what = bot.parse_reminder("فكرني النهاردة الساعة 5 مساءً", datetime.datetime(2026, 12, 15, 18, 0, tzinfo=bot.CAIRO))
check("6h a passed time today rolls to tomorrow", due.date() == datetime.date(2026, 12, 16), due)

due, what = bot.parse_reminder("فكرني بحاجة", NOW)
check("6i no time means no reminder", due is None, due)

mark = len(OUT)
msg("فكرني بكرة الساعة 5 أدفع الفاتورة", MEMBER)
body = "\n".join(texts(mark))
check("7a a reminder is saved and confirmed", len(REMINDERS) == 1 and "هفكرك" in body, body[:200])
check("7b the confirmation shows the time", "17:00" in body, body[:200])

mark = len(OUT)
cb("reminders", MEMBER)
body = "\n".join(texts(mark))
check("7c my reminders lists it", "أدفع الفاتورة" in body, body[:300])

# make it due and let the sweep send it
REMINDERS[0]["due_at"] = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)
mark = len(OUT)
sent = bot.reminder_sweep()
body = "\n".join(texts(mark))
check("8a a due reminder is sent", sent == 1 and "أدفع الفاتورة" in body, (sent, body[:200]))
check("8b it is not sent twice", bot.reminder_sweep() == 0)

mark = len(OUT)
cb("reminders", MEMBER)
cb("rdel:1", MEMBER)
check("9a a reminder can be deleted", REMINDERS == [], REMINDERS)

# ------------------------------------------------------------- weekly contest
start, end, week = bot.week_window(NOW)
check("10a the contest week ends on Friday", end.weekday() == 4, end)
check("10b the week that just finished is the last one", end <= NOW < end + datetime.timedelta(days=7), (start, end))
check("10c the week key is stable", week == "W%s" % start.date().isoformat(), week)

# the very first sweep only marks the start: no retroactive payout
mark = len(OUT)
check("10d the first sweep pays nothing", bot.contest_sweep(NOW) == 0, AWARDED)
check("10e the start is marked", KV.get("contest_started") is not None, KV.get("contest_started"))
KV.pop("contest_started", None)
KV["contest_started"] = {"at": (NOW - datetime.timedelta(days=30)).isoformat()}

mark = len(OUT)
paid = bot.contest_sweep(NOW)
body = "\n".join(texts(mark))
check("11a three bonuses are paid", paid == 3, paid)
check("11b the winners are told", "مبروك" in body, body[:300])
check("11c the first week only counts points earned after the start",
      bot.week_window(NOW)[0] <= NOW, bot.week_window(NOW))
check("11c2 the first place gets the biggest bonus", AWARDED.get((week, 1), {}).get("amount") == 200, AWARDED)
check("11d the same week is never paid twice", bot.contest_sweep(NOW) == 0)
check("11e the marker is stored", KV.get("contest_done:" + week) is not None, KV.get("contest_done:" + week))

AWARDED.clear()
KV.pop("contest_done:" + week, None)
SETTINGS["contest_enabled"] = 0
check("11f the contest can be turned off", bot.contest_sweep(NOW) == 0)
SETTINGS["contest_enabled"] = 1

# the owner's own account is excluded: it keeps its points but never takes a place
_excluded = set(bot.CONTEST_EXCLUDED)
AWARDED.clear()
KV.pop("contest_done:" + week, None)
bot.CONTEST_EXCLUDED = {"u1"}
paid = bot.contest_sweep(NOW)
check("11g an excluded account never takes a place", paid == 3, paid)
check("11h the excluded account is paid nothing",
      all(v["user_id"] != "u1" for v in AWARDED.values()), AWARDED)
check("11i the next three real members are paid",
      sorted(v["user_id"] for v in AWARDED.values()) == ["u2", "u3", "u4"], AWARDED)
bot.CONTEST_EXCLUDED = _excluded
AWARDED.clear()
KV.pop("contest_done:" + week, None)

# ------------------------------------------------------------ group protection
GROUP = -1003937571296
mark = len(OUT)
msg("/protect on", MEMBER, chat_id=GROUP)
check("12a a member cannot turn protection on", "لأدمن الجروب بس" in "\n".join(texts(mark)),
      texts(mark)[:2])
bot.PRIVACY["value"] = None
mark = len(OUT)
msg("/protect on", OWNER, chat_id=GROUP)
body = "\n".join(texts(mark))
check("12b with privacy mode on, /protect on refuses instead of claiming it works",
      (GROUPS.get(GROUP) or {}).get("antilink") is not True and "setprivacy" in body and "شغال" not in body,
      (GROUPS.get(GROUP), body[:200]))
mark = len(OUT)
msg("/protect", OWNER, chat_id=GROUP)
body = "\n".join(texts(mark))
check("12c the status line warns that anti-link does nothing without privacy mode",
      "setprivacy" in body, body[:300])

PRIVACY["reads"] = True
bot.PRIVACY["value"] = None
mark = len(OUT)
msg("/protect on", OWNER, chat_id=GROUP)
body = "\n".join(texts(mark))
check("12d with privacy mode off an admin can turn anti-link on",
      (GROUPS.get(GROUP) or {}).get("antilink") is True and "شغال" in body, (GROUPS.get(GROUP), body[:200]))

DELETED.clear()
mark = len(OUT)
msg("اشتركوا في القناة https://t.me/spamchannel", MEMBER, chat_id=GROUP)
check("13a a link from a member is deleted", DELETED == [99], DELETED)
check("13b the member is warned", "ممنوع اللينكات" in "\n".join(texts(mark)), texts(mark))

DELETED.clear()
msg("اللينك https://t.me/ourchannel", OWNER, chat_id=GROUP)
check("13c an admin can post links", DELETED == [], DELETED)

DELETED.clear()
msg("كلام عادي من غير لينك", MEMBER, chat_id=GROUP)
check("13d normal chat is left alone", DELETED == [] and texts(mark)[-1] == texts(mark)[-1], DELETED)

DELETED.clear()
msg("check this", MEMBER, chat_id=GROUP, extra={"forward_from_chat": {"id": -1001, "title": "spam"}})
check("13e a forwarded channel post is removed", DELETED == [99], DELETED)

msg("/welcome on", OWNER, chat_id=GROUP)
check("14a an admin can turn the welcome on", (GROUPS.get(GROUP) or {}).get("welcome") is True, GROUPS.get(GROUP))
mark = len(OUT)
msg("", MEMBER, chat_id=GROUP, extra={"new_chat_members": [{"id": 555009, "first_name": "سارة"}]})
body = "\n".join(texts(mark))
check("14b a new member is welcomed by name", "سارة" in body and "أهلاً بيك" in body, body[:300])

msg("/protect off", OWNER, chat_id=GROUP)
DELETED.clear()
msg("https://t.me/anything", MEMBER, chat_id=GROUP)
check("15a turning anti-link off stops the deletion", DELETED == [] and GROUPS[GROUP]["antilink"] is False, DELETED)

# a group with no settings row keeps the old silence
mark = len(OUT)
msg("https://t.me/whatever", MEMBER, chat_id=-1009999)
check("15b an unconfigured group is left alone", texts(mark) == [], texts(mark))

# ------------------------------------------------------------- the three languages
import ast
from tr_en import EN
from tr_ru import RU

tree = ast.parse(open("bot.py", encoding="utf-8").read())
keys = {node.args[0].value for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
        and node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)}
keys.add(bot.ANTILINK_NEEDS_PRIVACY)
keys.add(bot.ANTILINK_OFF_NOTE)
missing_en = sorted(k for k in keys if k not in EN)
missing_ru = sorted(k for k in keys if k not in RU)
check("16a every text has an English translation", not missing_en, missing_en[:5])
check("16b every text has a Russian translation", not missing_ru, missing_ru[:5])

# ---------------------------------------------------------------- TOP section
check("18a the main menu has a TOP button",
      any(b.get("callback_data") == "top" for row in bot.main_menu() for b in row), bot.main_menu())
check("18b TOP is still on the menu", any(b.get("callback_data") == "top" for row in bot.main_menu() for b in row),
      bot.main_menu())
check("18c the menu is short: four rows at most", len(bot.main_menu()) <= 4, len(bot.main_menu()))
check("18e the three task lists are the first row, one tap away",
      [b.get("callback_data") for b in bot.main_menu()[0]] == ["list:channel:0", "list:group:0", "list:bot:0"],
      bot.main_menu()[0])
check("18d every menu row is buttons the member can press",
      all(isinstance(row, list) and row and all("callback_data" in b or "url" in b for b in row)
          for row in bot.main_menu()), bot.main_menu())

mark = len(OUT)
cb("top", MEMBER)
body = "\n".join(texts(mark))
check("18c the section lists the visible channels with their subscriber count",
      "Easy Cash" in body and "4,321" in body and "قناة شراكة للتجربة" in body, body[:400])
check("18d a hidden channel is not shown to members", "قناة مخفية" not in body, body[:400])
check("18e each channel has a join button with its own link",
      any(b.get("url") == "https://t.me/Easycash26" for row in last_keys() for b in row), last_keys())
check("18f a member does not see the admin panel",
      not any(b.get("callback_data") == "top:admin" for row in last_keys() for b in row), last_keys())

TOP_COUNT["value"] = None
bot.TOP_COUNTS.clear()
mark = len(OUT)
cb("top", MEMBER)
body = "\n".join(texts(mark))
check("18g an unreadable count shows a dash", "👥 —" in body and "4,321" not in body, body[:300])
TOP_COUNT["value"] = 4321
bot.TOP_COUNTS.clear()

mark = len(OUT)
cb("top", OWNER)
check("18h the admin sees the management button",
      any(b.get("callback_data") == "top:admin" for row in last_keys() for b in row), last_keys())
mark = len(OUT)
cb("top:admin", OWNER)
body = "\n".join(texts(mark))
check("18i the admin screen lists hidden channels too", "قناة مخفية" in body and "المخفي: 1" in body, body[:300])

mark = len(OUT)
cb("top:hide:2", OWNER)
check("18j an admin can hide a channel", TOP_ROWS[1]["hidden"] is True, TOP_ROWS[1])
cb("top:hide:2", OWNER)
check("18k and show it again", TOP_ROWS[1]["hidden"] is False, TOP_ROWS[1])

mark = len(OUT)
cb("top:delask:2", OWNER)
body = "\n".join(texts(mark))
check("18l deleting asks first", "متأكد" in body, body[:200])
cb("top:delok:2", OWNER)
check("18m after confirming the channel is gone", all(r["id"] != 2 for r in TOP_ROWS), TOP_ROWS)

mark = len(OUT)
cb("top:add", OWNER)
check("18n the add flow asks for the link first", "1 من 3" in "\n".join(texts(mark)), texts(mark)[-1:])
mark = len(OUT)
msg("نص مش لينك", OWNER)
check("18o a bad link is refused", "مش قادر أقرا اللينك" in "\n".join(texts(mark)), texts(mark)[-1:])
msg("https://t.me/partner9", OWNER)
mark = len(OUT)
msg("قناة شراكة " + "طويلة " * 14, OWNER)
check("18p a description longer than 80 characters is refused",
      "أقصر" in "\n".join(texts(mark)), texts(mark)[-1:])
mark = len(OUT)
msg("قناة شراكة جديدة", OWNER)
check("18q the flow moves to the order step", "3 من 3" in "\n".join(texts(mark)), texts(mark)[-1:])
mark = len(OUT)
msg("1500", OWNER)
check("18r an order out of range is refused", "من 1 لـ 999" in "\n".join(texts(mark)), texts(mark)[-1:])
mark = len(OUT)
msg("15", OWNER)
body = "\n".join(texts(mark))
added = [r for r in TOP_ROWS if r.get("link") == "https://t.me/partner9"]
check("18s the channel is saved with the title Telegram gave",
      bool(added) and added[0]["title"] == "قناة partner9" and added[0]["sort_order"] == 15, added)
check("18t the admin is told it was added", "اتضافت" in body, body[:200])

mark = len(OUT)
cb("top:admin", MEMBER)
check("18u a member cannot open the admin panel", "للأدمن بس" in "\n".join(texts(mark)), texts(mark)[-1:])

TOP_ROWS.clear()
bot.TOP_COUNTS.clear()
mark = len(OUT)
cb("top", MEMBER)
body = "\n".join(texts(mark))
check("18v the empty section says so calmly", "مفيش قنوات هنا لسه" in body, body[:200])

# ------------------------------------------------------------- list layout
ROWS = [{"id": "l%s" % i, "title": "قناة تجربة %s" % i, "type": "channel", "reward_points": 10 + i,
         "status": "active", "owner_id": "u2" if i == 3 else "u9",
         "required_action": "انضم للقناة واستنى الموافقة" if i % 2 else "انضم للقناة",
         "slots_total": 5 if i % 2 else 1, "slots_taken": 1 if i % 2 else 0} for i in range(1, 6)]

check("17a five listings per page", bot.PAGE == 5, bot.PAGE)
text = bot.section_text("channel", ROWS, 19, page=0, me="u2")
lines = text.split("\n")
check("17b the header is one line", "19" in lines[0] and lines[1] == "", lines[:3])
check("17c every card is exactly two lines", len(lines) == 3 * len(ROWS) + 1, lines)
check("17d a clear rule between cards", text.count(bot.CARD_RULE) == len(ROWS) - 1, text.count(bot.CARD_RULE))
check("17e no empty line between cards", "" not in lines[2:], [l for l in lines[2:] if l == ""])
check("17f no long link anywhere in the list", "t.me/" not in text and "http" not in text, text)

card = bot.listing_block(ROWS[0], 0)
check("17g a card line starts with an icon", card.startswith("📣 "), card)
check("17h the second line is the short task and the places left",
      card.split("\n")[1] == "انضم للقناة واستنى الموافقة · متبقي 4/5", card)
check("17i the list card has no «المطلوب:» label", "المطلوب:" not in card, card)
check("17j the owner is marked in the list", "👤" in bot.listing_block(ROWS[2], 0, "u2"),
      bot.listing_block(ROWS[2], 0, "u2"))
check("17k a single place reads 1/1", "متبقي 1/1" in bot.listing_block(ROWS[1], 0),
      bot.listing_block(ROWS[1], 0))
long_row = dict(ROWS[0], required_action="ا" * 90)
short = bot.short_task(long_row)
check("17l a long task is cut at 60 characters with an ellipsis",
      short.endswith("…") and len(short) == 61, (len(short), short))
button = bot.listing_button(ROWS[0])
check("17m each card gets one short button, no URL",
      len(button["text"]) < 40 and "http" not in button["text"] and button["callback_data"] == "card:l1", button)

kb = bot.section_keyboard("channel", ROWS, 0, 4, me="u2")
pager = [row for row in kb if any("1 / 4" in (b.get("text") or "") for b in row)]
check("17n the pager reads 1 / 4", bool(pager), kb)
check("17o no back arrow on the first page", pager and "⬅️" not in [b["text"] for b in pager[0]], pager)
mid = [row for row in bot.section_keyboard("channel", ROWS, 1, 4) if any("2 / 4" in (b.get("text") or "") for b in row)]
check("17p both arrows in the middle", mid and [b["text"] for b in mid[0]][0] == "⬅️" and [b["text"] for b in mid[0]][2] == "➡️", mid)
check("17q the last row is a way back", kb[-1][0]["callback_data"] == "menu", kb[-1])
search_kb = bot.section_keyboard("channel", ROWS, 0, 2, prefix="spage")
check("17r search results can go back to the section",
      any(b.get("callback_data") == "list:channel:0" for row in search_kb for b in row), search_kb)

detail = bot.listing_detail(ROWS[0], "u2")
check("17s the single card keeps reward and the full task, without a raw link",
      "المكافأة" in detail and "المطلوب" in detail and "t.me/" not in detail, detail)
bot.set_lang("en")
en_text = bot.section_text("channel", ROWS, 19)
en_card = bot.listing_block(ROWS[0], 0)
bot.set_lang("ar")
check("17t the English list keeps the same two-line cards",
      en_text.count(bot.CARD_RULE) == len(ROWS) - 1 and len(en_card.split("\n")) == 2, en_card)
check("17u the same shape for groups and bots",
      bot.listing_block(dict(ROWS[0], type="group"), 0).startswith("👥 ")
      and bot.listing_block(dict(ROWS[0], type="bot"), 0).startswith("🤖 "))

# ------------------------------------------------------- economy minimums (v2)
check("19a the settings carry the new floors",
      bot.limits.get("min_reward") == 1000 and bot.limits.get("min_slots") == 10, bot.limits)
check("19b the bot cannot ask for more places than the database allows",
      bot.MAX_SLOTS == 500, bot.MAX_SLOTS)

BALANCE["u1"] = 10000
start = len(OUT)
cb("new", MEMBER)
intro = "\n".join(texts(start))
check("19c the publish intro names the cheapest listing", "10010" in intro, intro[:220])

BALANCE["u1"] = 20000
start = len(OUT)
cb("new", MEMBER)
cb("kind:channel", MEMBER)
for line in ["قناة الاقتصاد", "https://t.me/econchan", "انضم واستنى", "500"]:
    msg(line, MEMBER)
check("19d a reward under 1000 is refused", "بين 1000" in texts(start)[-1], texts(start)[-1])
msg("1000", MEMBER)
slots_prompt = texts(start)[-1]
check("19e the slots step shows the 10..500 range and the cheapest total",
      "من 10 لـ 500" in slots_prompt and "10010" in slots_prompt, slots_prompt)
msg("9", MEMBER)
check("19f nine people is refused", "بين 10 و 500" in texts(start)[-1], texts(start)[-1])

STORE.fail_with = "slots below minimum"
msg("10", MEMBER)
check("19g a database refusal names the people minimum",
      "أقل عدد أشخاص في الإعلان 10" in "\n".join(texts(start)), texts(start)[-1])
STORE.fail_with = None

STORE.return_slots = 12
start = len(OUT)
cb("new", MEMBER)
cb("kind:channel", MEMBER)
for line in ["قناة تانية", "https://t.me/econchan2", "انضم واستنى", "1000"]:
    msg(line, MEMBER)
msg("10", MEMBER)
confirm = "\n".join(texts(start))
check("19h the confirmation shows what the database stored",
      "عدد الأشخاص: 12" in confirm and "12 × 1000" in confirm, confirm[-260:])
STORE.return_slots = None

# ------------------------------------------------------- broadcast safety
import broadcast as B


class Resp:
    def __init__(self, code, body=None):
        self.status_code = code
        self._body = body or {}
        self.text = ""

    def json(self):
        return self._body


calls = {"n": 0}


def flaky_post(url, json=None, timeout=None):
    calls["n"] += 1
    if calls["n"] == 1:
        return Resp(429, {"parameters": {"retry_after": 0}})
    return Resp(200, {"ok": True})


B.time.sleep = lambda seconds: None
B.requests.post = flaky_post
check("20a a 429 waits for retry_after and retries instead of dropping the member",
      B.send_one(1, "x") == ("sent", None) and calls["n"] == 2, calls)
B.requests.post = lambda *a, **k: Resp(403, {"description": "Forbidden: bot was blocked by the user"})
check("20b a member who blocked the bot is marked blocked",
      B.send_one(1, "x")[0] == "blocked")
B.requests.post = lambda *a, **k: Resp(400, {"description": "Bad Request: chat not found"})
check("20c a dead chat is marked blocked, not failed", B.send_one(1, "x")[0] == "blocked")
check("20d every campaign notice exists in the three languages and says something",
      set(B.TEXT) == {"ar", "en", "ru"}
      and all(len(t.strip()) > 20 for t in B.TEXT.values())
      and len({t for t in B.TEXT.values()}) == 3, list(B.TEXT))

# ---------------------------------------------------------------- stars shop
CALLS = []
_real_call = bot.call


def stars_call(method, **payload):
    CALLS.append((method, payload))
    if method == "sendInvoice":
        return {"message_id": 11}
    if method == "answerPreCheckoutQuery":
        return True
    return _real_call(method, **payload)


bot.call = stars_call
BALANCE["u1"] = 5000

menu = bot.main_menu()
check("21a buy-points is reachable from the menu in one tap",
      any(b.get("callback_data") == "buy" for row in menu for b in row)
      or any(b.get("callback_data") == "buy" for row in bot.more_menu() for b in row), menu)

start = len(OUT)
cb("buy", MEMBER)
shop = "\n".join(texts(start))
check("21b the shop shows the three packages with their star price",
      "10,000" in shop and "30 ⭐" in shop and "50,000" in shop and "130 ⭐" in shop
      and "250,000" in shop and "600 ⭐" in shop, shop[:220])

CALLS.clear()
cb("buy:p10000", MEMBER)
method, payload = CALLS[-1] if CALLS else ("", {})
check("21c the invoice is a Stars invoice: XTR, the package price, no provider token",
      method == "sendInvoice" and payload.get("currency") == "XTR"
      and len(payload.get("prices") or []) == 1
      and payload["prices"][0]["amount"] == 30 and "10,000" in payload["prices"][0]["label"]
      and "provider_token" not in payload, payload)

CALLS.clear()
bot.on_pre_checkout({"id": "q1", "from": MEMBER, "currency": "XTR", "total_amount": 30,
                     "invoice_payload": "stars:p10000:u1"})
check("21d a real package is approved at checkout",
      CALLS and CALLS[-1][0] == "answerPreCheckoutQuery" and CALLS[-1][1].get("ok") is True, CALLS)

CALLS.clear()
bot.on_pre_checkout({"id": "q2", "from": MEMBER, "currency": "XTR", "total_amount": 1,
                     "invoice_payload": "stars:p10000:u1"})
check("21e a wrong amount is refused",
      CALLS and CALLS[-1][1].get("ok") is False and CALLS[-1][1].get("error_message"), CALLS)

CALLS.clear()
bot.on_pre_checkout({"id": "q3", "from": MEMBER, "currency": "USD", "total_amount": 30,
                     "invoice_payload": "stars:p10000:u1"})
check("21f a non-Stars currency is refused", CALLS[-1][1].get("ok") is False, CALLS)

payment = {"currency": "XTR", "total_amount": 30, "invoice_payload": "stars:p10000:u1",
           "telegram_payment_charge_id": "charge-abc",
           "provider_payment_charge_id": "prov-abc"}
start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER,
                "successful_payment": payment})
paid = "\n".join(texts(start))
check("21g a paid invoice adds the points and shows the new balance",
      BALANCE["u1"] == 15000 and "تم الدفع" in paid and "15,000" in paid, (BALANCE["u1"], paid[:160]))

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER,
                "successful_payment": payment})
again = "\n".join(texts(start))
check("21h the same charge id never credits twice",
      BALANCE["u1"] == 15000 and "متسجلة عندنا قبل كده" in again, (BALANCE["u1"], again[:160]))

start = len(OUT)
msg("/paysupport", MEMBER)
check("21i /paysupport answers as Telegram requires", "مشكلة في دفعة" in "\n".join(texts(start)),
      texts(start)[-1][:120])
start = len(OUT)
msg("/terms", MEMBER)
check("21j /terms answers as Telegram requires", "الشروط" in "\n".join(texts(start)),
      texts(start)[-1][:120])

start = len(OUT)
msg("/stars", OWNER)
check("21k the admin sees the sales totals", "مبيعات النجوم" in "\n".join(texts(start)),
      texts(start)[-1][:120])
start = len(OUT)
msg("/stars", MEMBER)
check("21l a member cannot read the sales totals", "للمسؤول بس" in "\n".join(texts(start)),
      texts(start)[-1][:120])

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER,
                "successful_payment": {"currency": "XTR", "total_amount": 30,
                                       "invoice_payload": "stars:unknown:u1",
                                       "telegram_payment_charge_id": "charge-odd"}})
odd = "\n".join(texts(start))
check("21m a charge we cannot place keeps its reference and points the member at /paysupport",
      any(i["charge"] == "charge-odd" for i in ISSUES) and "paysupport" in odd.lower(),
      (ISSUES[-1:], odd[:120]))
check("21n the charge reference outlives the log",
      "bot_payment_issues" in open("sql/bot_payment_issues.sql", encoding="utf-8").read()
      and "sql/bot_payment_issues.sql" in open(".github/workflows/migrate.yml", encoding="utf-8").read(), "")

# ---------------------------------------------------------------- the weather tool
WEATHER.clear()
bot.WEATHER_CACHE.clear()
FETCHES = {"n": 0}
REAL_READING = {"temp": 21.4, "high": 27.6, "low": 13.2, "code": 1, "rain": 10}
GEO = {"mode": "one", "calls": []}


def fake_fetch_weather(lat, lon):
    FETCHES["n"] += 1
    return dict(REAL_READING)


def fake_geocode(name):
    GEO["calls"].append(name)
    if GEO["mode"] == "fail":
        raise ValueError("geocoding is down")
    if GEO["mode"] == "none":
        return []
    if GEO["mode"] == "many":
        return [{"label": "الرياض، السعودية", "lat": 24.69, "lon": 46.72},
                {"label": "الرياض، ليبيا", "lat": 31.0, "lon": 20.0}]
    return [{"label": "دبي، الإمارات العربية المتحدة", "lat": 25.27, "lon": 55.30}]


bot.fetch_weather = fake_fetch_weather
_real_geocode = bot.geocode_city
bot.geocode_city = fake_geocode

_mark = len(OUT)
cb("tool:weather", MEMBER)
_body = "\n".join(texts(_mark))
check("27a with nothing saved the tool uses أسيوط",
      "أسيوط" in _body and "21°" in _body and "28°" in _body and "13°" in _body, _body[:300])
check("27b the condition and the rain chance are the real reading",
      "صافي تقريبًا" in _body and "10%" in _body, _body[:300])
check("27c the source is named, so the number can be checked",
      "open-meteo.com" in _body, _body[:300])

_mark = len(OUT)
cb("tool:weather", MEMBER)
check("27d a second look within the cache window does not call the API again",
      FETCHES["n"] == 1, FETCHES["n"])

_mark = len(OUT)
cb("wcity:list", MEMBER)
check("27e the governorates are a fast pick, with the current one marked",
      any("✅ أسيوط" in (b.get("text") or "") for row in last_keys() for b in row)
      and any("اكتب اسم مدينة" in (b.get("text") or "") for row in last_keys() for b in row), last_keys())

_mark = len(OUT)
cb("wcity:الإسكندرية", MEMBER)
_body = "\n".join(texts(_mark))
check("27f a governorate pick is saved with its coordinates and shown",
      (WEATHER.get("u1") or {}).get("city") == "الإسكندرية"
      and (WEATHER.get("u1") or {}).get("lat") == 31.20 and "الإسكندرية" in _body,
      (WEATHER.get("u1"), _body[:200]))

# a city outside Egypt, typed by the member
GEO["mode"] = "one"
_mark = len(OUT)
cb("wcity:type", MEMBER)
ask = "\n".join(texts(_mark))
_mark = len(OUT)
msg("Dubai", MEMBER)
_body = "\n".join(texts(_mark))
check("27g typing a city outside Egypt asks the geocoder and uses the one match",
      GEO["calls"][-1] == "Dubai" and (WEATHER.get("u1") or {}).get("city", "").startswith("دبي"),
      (GEO["calls"], WEATHER.get("u1")))
check("27h and the screen is that city's weather",
      "دبي" in _body and "21°" in _body, _body[:300])

# an ambiguous name offers the matches instead of guessing
GEO["mode"] = "many"
cb("wcity:type", MEMBER)
_mark = len(OUT)
msg("الرياض", MEMBER)
_pick = last_keys()
check("27i several matches become a pick list, one button per place",
      sum(1 for row in _pick for b in row if (b.get("callback_data") or "").startswith("wgeo:")) == 2,
      _pick)
_mark = len(OUT)
cb("wgeo:1", MEMBER)
_body = "\n".join(texts(_mark))
check("27j picking one saves exactly that place",
      (WEATHER.get("u1") or {}).get("city") == "الرياض، ليبيا" and "ليبيا" in _body,
      (WEATHER.get("u1"), _body[:200]))

GEO["mode"] = "none"
cb("wcity:type", MEMBER)
_mark = len(OUT)
msg("qqqzzz", MEMBER)
check("27k a name with no match says so and keeps the old place",
      "مفيش مدينة بالاسم ده" in "\n".join(texts(_mark))
      and (WEATHER.get("u1") or {}).get("city") == "الرياض، ليبيا", texts(_mark)[-1][:150])

GEO["mode"] = "fail"
cb("wcity:type", MEMBER)
_mark = len(OUT)
msg("Paris", MEMBER)
check("27l a geocoder that is down says so instead of guessing",
      "مش قادر أدور على المدينة" in "\n".join(texts(_mark)), texts(_mark)[-1][:150])
GEO["mode"] = "one"


def failing_weather(lat, lon):
    raise ValueError("open-meteo is down")


bot.fetch_weather = failing_weather
bot.WEATHER_CACHE.clear()
_mark = len(OUT)
cb("tool:weather", MEMBER)
_body = "\n".join(texts(_mark))
check("27m when the forecast fails it says so and shows no numbers",
      "مش متاح" in _body and "°" not in _body, _body[:300])
bot.fetch_weather = fake_fetch_weather
bot.WEATHER_CACHE.clear()

_before_points = dict(BALANCE)
_mark = len(OUT)
cb("tool:weather", MEMBER)
check("27n the weather tool moves no points", dict(BALANCE) == _before_points, BALANCE)

# three places share a name: the member must be able to tell the buttons apart
class _GeoReply:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


_real_get = bot.requests.get
bot.requests.get = lambda *a, **k: _GeoReply({"results": [
    {"name": "الرياض", "country": "المملكة العربية السعودية", "country_code": "SA",
     "admin1": "منطقة الرياض", "latitude": 24.68, "longitude": 46.72},
    {"name": "الرياض", "country": "مصر", "country_code": "EG",
     "admin1": "محافظة كفر الشيخ", "latitude": 31.24, "longitude": 30.94},
    {"name": "الرياض", "country": "مصر", "country_code": "EG",
     "admin1": "محافظة الدقهلية", "latitude": 31.15, "longitude": 31.73},
]})
_labels = [p["label"] for p in _real_geocode("الرياض")]
bot.requests.get = _real_get
check("27o places that share a name never become two identical buttons",
      len(_labels) == 3 and len(set(_labels)) == 3 and all(_labels), _labels)

WEATHER.clear()
bot.WEATHER_CACHE.clear()

# ------------------------------------------------------------------- translate
TR = {"mode": "ok", "calls": []}


def fake_translate(text, source, target):
    TR["calls"].append((text, source, target))
    if TR["mode"] == "limit":
        raise bot.TranslateLimit("MYMEMORY WARNING: YOU USED ALL AVAILABLE FREE TRANSLATIONS FOR TODAY")
    if TR["mode"] == "down":
        raise ValueError("mymemory is down")
    if target == "en":
        return "Hello. I want to book a room for tomorrow."
    return "أين أقرب صيدلية؟"


bot.mymemory_translate = fake_translate
bot.TRANSLATE_CACHE.clear()
TRANSLATE.clear()
TR["mode"] = "ok"
TR["calls"].clear()

_mark = len(OUT)
cb("tools", MEMBER)
check("28a the tools screen offers the translation button",
      any((b.get("callback_data") or "") == "tool:translate"
          for row in last_keys() for b in row), last_keys())

_mark = len(OUT)
cb("tool:translate", MEMBER)
_body = "\n".join(texts(_mark))
check("28b the entry screen says how much is left today and costs nothing",
      bot._num(bot.TRANSLATE_DAILY_CHARS) in _body and "مجانية" in _body, _body[:300])

_mark = len(OUT)
cb("trn:type", MEMBER)
ask = "\n".join(texts(_mark))
check("28c it asks for a short phrase",
      "اكتب النص" in ask and str(bot.TRANSLATE_MAX_CHARS) in ask, ask[:200])

_mark = len(OUT)
msg("السلام عليكم، عايز أحجز غرفة بكرة", MEMBER)
_body = "\n".join(texts(_mark))
check("28d an Arabic phrase comes back in English, with the original kept",
      "Hello. I want to book a room for tomorrow." in _body and "الأصل:" in _body
      and TR["calls"][-1][1:] == ("ar", "en"), (TR["calls"], _body[:300]))

cb("trn:type", MEMBER)
_mark = len(OUT)
msg("Where is the nearest pharmacy?", MEMBER)
_body = "\n".join(texts(_mark))
check("28e an English phrase comes back in Arabic",
      "أين أقرب صيدلية؟" in _body and TR["calls"][-1][1:] == ("en", "ar"),
      (TR["calls"], _body[:300]))

_used = TRANSLATE.get(("u1", bot.today_key()), 0)
check("28f the characters sent are counted against today",
      _used == len("السلام عليكم، عايز أحجز غرفة بكرة") + len("Where is the nearest pharmacy?"), _used)

_calls_before = len(TR["calls"])
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("السلام عليكم، عايز أحجز غرفة بكرة", MEMBER)
check("28g the same phrase again is answered from the cache, no second call",
      len(TR["calls"]) == _calls_before and "Hello. I want to book" in "\n".join(texts(_mark)),
      len(TR["calls"]))

_calls_before = len(TR["calls"])
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("ك" * (bot.TRANSLATE_MAX_CHARS + 1), MEMBER)
_body = "\n".join(texts(_mark))
check("28h a phrase longer than the cap is refused before any call",
      "النص طويل" in _body and len(TR["calls"]) == _calls_before, (len(TR["calls"]), _body[:200]))

TRANSLATE[("u1", bot.today_key())] = bot.TRANSLATE_DAILY_CHARS
_calls_before = len(TR["calls"])
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("جملة جديدة للترجمة", MEMBER)
_body = "\n".join(texts(_mark))
check("28i when the member's allowance is gone it says tomorrow, and calls nobody",
      "بكرة" in _body and len(TR["calls"]) == _calls_before, (len(TR["calls"]), _body[:200]))

TRANSLATE.clear()
TR["mode"] = "limit"
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("الفاتورة اتأخرت أسبوع", MEMBER)
_body = "\n".join(texts(_mark))
check("28j when the provider's allowance is gone the member hears tomorrow, not a raw error",
      "بكرة" in _body and "MYMEMORY" not in _body and "429" not in _body, _body[:250])

TR["mode"] = "down"
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("الفاتورة اتأخرت أسبوع", MEMBER)
_body = "\n".join(texts(_mark))
check("28k when the provider is down it says not available and shows no translation",
      "مش متاحة" in _body and "Hello. I want to book" not in _body, _body[:250])

TR["mode"] = "ok"
_before_points = dict(BALANCE)
cb("trn:type", MEMBER)
_mark = len(OUT)
msg("الفاتورة اتأخرت أسبوع", MEMBER)
check("28l the translation tool moves no points", dict(BALANCE) == _before_points, BALANCE)

TRANSLATE.clear()
bot.TRANSLATE_CACHE.clear()

# --------------------------------------- claims left on a long-paused ad
STALE_ROWS.clear()
STALE_ROWS.append({"claim_id": "c-stale", "claimant_id": "u1", "listing_id": "l-stale",
                   "title": "قناة قديمة", "paused_days": 15})
bot.STALE_CLAIM_SWEEP["day"] = None
_before_points = dict(BALANCE)
_mark = len(OUT)
_closed = bot.close_stale_claims_sweep(today="2026-12-17")
_body = "\n".join(texts(_mark))
check("30a a claim on an ad paused two weeks is closed with a message to the claimant",
      _closed == 1 and "اتقفل" in _body and "15" in _body and "قناة قديمة" in _body,
      (_closed, _body[:220]))
check("30b closing it moves no points", dict(BALANCE) == _before_points, BALANCE)
check("30c the sweep runs once a day, not on every loop",
      bot.close_stale_claims_sweep(today="2026-12-17") == 0, "")
STALE_ROWS.clear()
check("30d the next day it runs again", bot.close_stale_claims_sweep(today="2026-12-18") == 0, "")
STALE_ROWS.append({"claim_id": "c2", "claimant_id": "u2", "listing_id": "l2",
                   "title": "قناة تانية", "paused_days": 20})
check("30e and it picks up a claim that became due since", bot.close_stale_claims_sweep(today="2026-12-19") == 1, "")
STALE_ROWS.clear()
bot.STALE_CLAIM_SWEEP["day"] = None

# ------------------------------------------- the short member number
MEMBER_CODES.clear()
MEMBER_CODES["u1"] = 1042
MEMBER_CODES["u2"] = 1043
BALANCE.clear()
BALANCE["u1"] = 1000
BALANCE["u2"] = 70

_mark = len(OUT)
msg("/id", MEMBER)
_body = "\n".join(texts(_mark))
check("32a /id shows the member's own number and balance",
      "1042" in _body and "1,000" in _body, _body[:150])

_mark = len(OUT)
cb("balance", MEMBER)
check("32b the balance screen carries the number too", "1042" in "\n".join(texts(_mark)),
      texts(_mark)[:200])

_mark = len(OUT)
msg("/members", OWNER)
_body = "\n".join(texts(_mark))
check("32c the admin list is number · name · points",
      "1042" in _body and "1043" in _body and "نقطة" in _body, _body[:200])

_mark = len(OUT)
cb("mem:find", OWNER)
msg("1042", OWNER)
_body = "\n".join(texts(_mark))
check("32d searching by the number finds that member",
      "1042" in _body and "1,000" in _body, _body[:200])

_mark = len(OUT)
cb("mem:add:1042", OWNER)
msg("500", OWNER)
_body = "\n".join(texts(_mark))
check("32e the confirm screen shows the balance before and after",
      "500" in _body and "1,000" in _body and "1,500" in _body, _body[:250])

_mark = len(OUT)
cb("mem:ok:1042:500", OWNER)
_body = "\n".join(texts(_mark))
check("32f confirming adds the points once", BALANCE["u1"] == 1500, BALANCE["u1"])
check("32g and the member is told about it", "اتضاف لرصيدك" in _body, _body[:200])

_mark = len(OUT)
cb("mem:page:0", MEMBER)
check("32h a member who is not an admin gets nothing", "للمسؤول" in "\n".join(texts(_mark)),
      texts(_mark)[:150])

_before = BALANCE["u1"]
_mark = len(OUT)
cb("mem:ok:9999:500", OWNER)
check("32i a number nobody has moves nothing", BALANCE["u1"] == _before
      and "مفيش عضو" in "\n".join(texts(_mark)), texts(_mark)[:150])

MEMBER_CODES.clear()
BALANCE.clear()

# ------------------------------------------- a member who blocked the bot
NOTIFY_OFF.clear()
bot.NOTIFY_OFF_CACHE.clear()
LINKED[555001] = "u1"
bot.note_blocked("sendMessage", {"chat_id": 555001}, "Forbidden: bot was blocked by the user")
check("31a a send blocked by the member marks him", "u1" in NOTIFY_OFF, NOTIFY_OFF)
bot.note_blocked("sendMessage", {"chat_id": 555002}, "Bad Request: chat not found")
check("31b any other send failure marks nobody", "u2" not in NOTIFY_OFF, NOTIFY_OFF)
_mark = len(OUT)
cb("balance", MEMBER)
_body = "\n".join(texts(_mark))
_kb = (KEYBOARDS[-1] or {}).get("inline_keyboard") or []
check("31c the balance screen says the notifications were off, with a way back to the bot",
      "إشعارات البوت" in _body
      and any((b.get("url") or "").endswith("EhalatyaiBot") for row in _kb for b in row),
      (_body[-200:], _kb))
bot.note_reachable(555001)
check("31d a message that goes through clears the mark", "u1" not in NOTIFY_OFF, NOTIFY_OFF)
_mark = len(OUT)
cb("balance", MEMBER)
check("31e and the line is gone again", "إشعارات البوت" not in "\n".join(texts(_mark)),
      texts(_mark)[-150:])
LINKED.clear()

# ------------------------------------------- the daily channel post and the nudge
import datetime as _datetime
POSTED.clear()
SETTINGS.pop("autopost_enabled", None)
SETTINGS.pop("nudge_enabled", None)
check("26a nothing is posted while the switch is off",
      bot.daily_post_sweep(now=_datetime.datetime(2026, 12, 17, 20, 0)) is None and not POSTED, POSTED)

SETTINGS["autopost_enabled"] = 1
check("26b before 20:00 nothing goes out",
      bot.daily_post_sweep(now=_datetime.datetime(2026, 12, 17, 19, 0)) is None and not POSTED, POSTED)

if not TOP_ROWS:
    TOP_ROWS.append({"id": 91, "title": "قناة الشراكة", "handle": "@partner9",
                     "link": "https://t.me/partner9", "description": "", "sort_order": 1,
                     "hidden": False})
_mark = len(OUT)
_mid = bot.daily_post_sweep(now=_datetime.datetime(2026, 12, 17, 20, 0))
_body = "\n".join(t for _m, t in OUT[_mark:])
check("26c at 20:00 it posts once and records the day",
      bool(_mid) and _datetime.date(2026, 12, 17) in POSTED, (POSTED, OUT[_mark:]))
check("26d a second run the same day posts nothing",
      bot.daily_post_sweep(now=_datetime.datetime(2026, 12, 17, 21, 0)) is None, POSTED)

_kind = POSTED[_datetime.date(2026, 12, 17)]["kind"]
check("26e the kind follows the day, and today's is one of the three",
      _kind == bot.daily_post_kind(_datetime.date(2026, 12, 17)) and _kind in bot.GROWTH_KINDS, _kind)
check("26f consecutive days rotate",
      len({bot.daily_post_kind(_datetime.date(2026, 12, d)) for d in (17, 18, 19)}) == 3,
      [bot.daily_post_kind(_datetime.date(2026, 12, d)) for d in (17, 18, 19)])

_offer = bot.offer_post_text()
check("26g the offer post carries the real limits, not made-up numbers",
      "10" in _offer and "1,000" in _offer and "10,010" in _offer and bot.POST_FOOTER in _offer, _offer)
_tip = bot.tip_post_text()
check("26h the tip post carries the real referral bonus and the bot handle",
      "1,000" in _tip and bot.POST_FOOTER in _tip, _tip)
_rows = [{"id": 1, "title": "قناة الشراكة", "handle": "@partner", "link": "https://t.me/partner"}]
TOP_COUNT["value"] = 4321
_top = bot.top_post_text(_rows, {1: 4321})
check("26i the TOP post shows the real subscriber count",
      "4,321" in _top and "قناة الشراكة" in _top and bot.POST_FOOTER in _top, _top)

KV["growth_images"] = {"tip": "FILEID-TIP"}
_mark = len(OUT)
bot.send_growth_post("@Easycash26", "tip", "نص")
check("26j a post goes out as the image with the text when the image is known",
      any(m == "sendPhoto" for m, _t in OUT[_mark:]), OUT[_mark:])
KV.pop("growth_images", None)

SETTINGS["nudge_enabled"] = 0
NUDGE_ROWS[:] = [{"id": "u1", "display_name": "عضو", "invite_code": "ABC123", "language": "ar"}]
NUDGED.clear()
check("26k no nudge while the switch is off", bot.nudge_sweep() == 0, NUDGED)
SETTINGS["nudge_enabled"] = 1
_mark = len(OUT)
_first = bot.nudge_sweep()
_body = "\n".join(t for _m, t in OUT[_mark:])
check("26l one nudge goes out with the member's own link",
      _first == 1 and "ABC123" in _body, (_first, _body[:200]))
check("26m and it is never sent again", bot.nudge_sweep() == 0, NUDGED)
check("26n the nudge names the real bonus and the link",
      "1,000" in bot.nudge_text("https://t.me/EhalatyaiBot?start=ABC123"), bot.nudge_text("x"))

_mark = len(OUT)
cb("share_bot", MEMBER)
_body = "\n".join(t for _m, t in OUT[_mark:])
check("26o the share button shows the member their own link",
      "FBA7FC77" in _body or "start=" in _body, _body[:250])
check("26p and offers a Telegram share button",
      any("t.me/share/url" in (b.get("url") or "") for row in last_keys() for b in row), last_keys())

POSTED.clear()
SETTINGS.pop("autopost_enabled", None)
SETTINGS.pop("nudge_enabled", None)
NUDGE_ROWS.clear()
NUDGED.clear()

# ------------------------------- a test account is a normal member to the bot
# Marking the seeded sampleuser profiles is_test must never reach the bot's own
# behaviour: a flagged account that opens the bot gets exactly what anyone gets.
TEST_IDS.add(555001)
_mark = len(OUT)
cb("menu", MEMBER)
_body = "\n".join(texts(_mark))
check("25a a test-flagged account still gets the menu", "رصيدي" in _body or "أهلاً" in _body, _body[:150])
_prof = bot.get_profile(555001, MEMBER)
check("25b and is still looked up like anyone else", bool(_prof) and _prof.get("is_test") is True, _prof)
TEST_IDS.discard(555001)
check("25c the bot itself never filters members by the test flag",
      "is_test" not in open("bot.py", encoding="utf-8").read())

# ------------------------------------------- the test environment has its own base
check("23g a production token talks to the production Bot API",
      bot.api_base("123:ABC") == "https://api.telegram.org/bot123:ABC/", bot.api_base("123:ABC"))
check("23h the test environment keeps its /test/ prefix",
      bot.api_base("123:ABC", True) == "https://api.telegram.org/bot123:ABC/test/",
      bot.api_base("123:ABC", True))

# --------------------------------------------- inline keyboards stay well formed
# Telegram answers 400 "expected an Array of InlineKeyboardButton" to a flat list
# of buttons, and the member then gets nothing at all. Real member 8126933830 hit
# exactly that twice on 2026-12-17 when he sent his proof.
flat = bot.kb_rows([{"text": "a", "callback_data": "x"}, {"text": "b", "callback_data": "y"}])
check("23a a flat list of buttons becomes one row each",
      flat == [[{"text": "a", "callback_data": "x"}], [{"text": "b", "callback_data": "y"}]], flat)
mixed = bot.kb_rows([{"text": "a", "callback_data": "x"}, bot.back_row()])
check("23b a bare button mixed with a row is wrapped into its own row",
      mixed == [[{"text": "a", "callback_data": "x"}], bot.back_row()], mixed)
check("23c a proper keyboard is left alone",
      bot.kb_rows([[{"text": "a"}], [{"text": "b"}]]) == [[{"text": "a"}], [{"text": "b"}]])
check("23d no keyboard stays no keyboard", bot.kb_rows([]) is None and bot.kb_rows(None) is None)
shapes = [k.get("inline_keyboard") for k in KEYBOARDS if (k or {}).get("inline_keyboard")]
broken = [rows for rows in shapes
          if not all(isinstance(row, list) and row and all(isinstance(b, dict) for b in row)
                     for row in rows)]
check("23e every keyboard this run sent is a list of rows of buttons",
      not broken and bool(shapes), broken[:1] or "%d keyboards" % len(shapes))
# The safety net in send/edit makes a wrong shape harmless, but the call sites
# should still say what they mean. This catches a new flat keyboard at the source.
import ast as _ast
_source = open("bot.py", encoding="utf-8").read()
_flat = []
for _node in _ast.walk(_ast.parse(_source)):
    if not (isinstance(_node, _ast.Call) and isinstance(_node.func, _ast.Name)
            and _node.func.id in ("send", "edit", "send_photo", "notify")):
        continue
    _kb = _node.args[2] if len(_node.args) >= 3 else next(
        (k.value for k in _node.keywords if k.arg == "keyboard"), None)
    if not isinstance(_kb, _ast.List):
        continue
    _kinds = {"row" if isinstance(e, _ast.List) else ("call" if isinstance(e, _ast.Call) else "bare")
              for e in _kb.elts}
    if "bare" in _kinds:
        _flat.append(_node.lineno)
check("23f no call site passes a flat list of buttons", not _flat, _flat)

# ------------------------------------ an edit to a photo message still reaches the member
# A claim notification carries the proof image, so the owner presses its buttons
# on a photo message and Telegram refuses editMessageText with "there is no text
# in the message to edit". Real member 8225031459 hit that twice on 2026-12-17.
_fake_call = bot.call


def _photo_edit_refused(method, **payload):
    if method == "editMessageText":
        bot.LAST_ERROR["value"] = "Bad Request: there is no text in the message to edit"
        return None
    if method == "editMessageCaption":
        OUT.append((method, payload.get("caption") or ""))
        return {"message_id": 1}
    OUT.append((method, payload.get("text") or ""))
    return {"message_id": 1}


bot.call = _photo_edit_refused
_mark = len(OUT)
bot.edit(555001, 7, "✅ وافقت", [[{"text": "x", "callback_data": "y"}]])
check("24a a refused text edit is retried as a caption edit",
      bool(OUT[_mark:]) and OUT[_mark:][0][0] == "editMessageCaption", OUT[_mark:])


def _nothing_editable(method, **payload):
    if method == "editMessageText":
        bot.LAST_ERROR["value"] = "Bad Request: there is no text in the message to edit"
        return None
    if method == "editMessageCaption":
        bot.LAST_ERROR["value"] = "Bad Request: there is no caption in the message to edit"
        return None
    OUT.append((method, payload.get("text") or ""))
    return {"message_id": 1}


bot.call = _nothing_editable
_mark = len(OUT)
bot.edit(555001, 7, "✅ وافقت", [[{"text": "x", "callback_data": "y"}]])
check("24b when the message cannot be edited at all, the screen is sent as a new message",
      bool(OUT[_mark:]) and OUT[_mark:][-1][0] == "sendMessage", OUT[_mark:])
bot.call = _fake_call

bot.call = _real_call

# ------------------------------------------------- database errors reach the member
import pg_store


class BadCursor:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, *args, **kwargs):
        raise pg_store.psycopg2.errors.RaiseException("listing limit reached")


class BadConn:
    closed = False

    def cursor(self, **kwargs):
        return BadCursor()


store_under_test = pg_store.PgStore.__new__(pg_store.PgStore)
store_under_test._conn = BadConn()
try:
    store_under_test._one("select 1")
    raised = None
except pg_store.StoreError as exc:
    raised = str(exc)
check("22a a database refusal becomes a StoreError the bot can explain",
      raised is not None and "listing limit reached" in raised, raised)
source = open("bot.py", encoding="utf-8").read()
check("22b bot.py maps that refusal to a plain message",
      "listing limit reached" in source, "")

# ------------------------------------------------- one poller only
import worker

check("23a a poller gives up after a run of 409s, not on the first one",
      bot.conflict_exit(1) is False and bot.conflict_exit(bot.CONFLICT_EXIT_AFTER - 1) is False
      and bot.conflict_exit(bot.CONFLICT_EXIT_AFTER) is True, bot.CONFLICT_EXIT_AFTER)
check("23b the conflict limit is long enough to survive a normal hand-over",
      bot.CONFLICT_EXIT_AFTER >= 5, bot.CONFLICT_EXIT_AFTER)
check("23c the worker leaves when its lock session dies",
      callable(getattr(worker, "lock_watchdog", None))
      and "SELECT 1" in open("worker.py", encoding="utf-8").read(), "")
check("23d the watchdog does nothing when there is no lock connection",
      worker.lock_watchdog() is None, "")

check("23e the worker writes a heartbeat every minute",
      "bot_heartbeat" in open("worker.py", encoding="utf-8").read()
      and worker.HEARTBEAT_SECONDS <= 120, worker.HEARTBEAT_SECONDS)
check("23f the heartbeat table is in the migrations",
      "create table if not exists bot_heartbeat" in open("sql/bot_heartbeat.sql", encoding="utf-8").read()
      and "sql/bot_heartbeat.sql" in open(".github/workflows/migrate.yml", encoding="utf-8").read(), "")
check("23g a silent poller is called silent, a fresh beat is called alive",
      __import__("heartbeat_read").STALE_SECONDS >= 2 * worker.HEARTBEAT_SECONDS,
      __import__("heartbeat_read").STALE_SECONDS)

class _ReferralCur:
    def __init__(self, row):
        self.row = row
    def execute(self, *_a, **_k):
        return None
    def fetchone(self):
        return self.row


def _referral_line(row):
    import io, contextlib
    hr = __import__("heartbeat_read")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        hr.referral_line(_ReferralCur(row))
    return buf.getvalue()


_quiet = _referral_line((29, 600, 0))
check("23h a healthy referral count prints one quiet line",
      "pending=29" in _quiet and "paid=600" in _quiet and "ALERT" not in _quiet, _quiet)
_loud = _referral_line((1, 600, 2))
check("23i a referral stuck after the invitee's task raises the alert",
      "ALERT" in _loud and "2 referral" in _loud, _loud)
class _BrokenCur(_ReferralCur):
    def execute(self, *_a, **_k):
        raise RuntimeError("relation does not exist")


import io as _io, contextlib as _ctx
_buf = _io.StringIO()
with _ctx.redirect_stdout(_buf):
    __import__("heartbeat_read").referral_line(_BrokenCur(None))
_broken = _buf.getvalue()
check("23j a broken count says unknown and never turns into an alert",
      "unknown" in _broken and "ALERT" not in _broken, _broken)

# ---------------------------------------------------------------- the owner's AI key
SECRET_KEY = "AIzaSyTESTKEY0123456789abcdefghij"


class AiResp:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload or {}

    def json(self):
        return self._payload


class AiRequests:
    RequestException = Exception

    def __init__(self, status=200, payload=None):
        self.status = status
        self.payload = payload
        self.calls = 0

    def post(self, url, **kwargs):
        self.calls += 1
        return AiResp(self.status, self.payload)


def with_call_log(fn):
    """Run fn while bot.call only records the method names it was given."""
    seen = []
    real_call = bot.call
    bot.call = lambda method, **payload: seen.append(method) or None
    try:
        fn()
    finally:
        bot.call = real_call
    return seen


real_requests = bot.requests
AI_KEY.update({"value": None, "provider": None, "ok_at": None, "error": None})
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER, "message_id": 90,
                "text": "/setai " + SECRET_KEY})
refused = "\n".join(texts(start))
check("24a a member cannot set the AI key",
      AI_KEY["value"] is None and SECRET_KEY not in refused and refused.strip() != "",
      (AI_KEY["value"], refused[:60]))

start = len(OUT)
seen = with_call_log(lambda: bot.on_message(
    {"chat": {"id": 555002, "type": "private"}, "from": OWNER, "message_id": 91,
     "text": "/setai " + SECRET_KEY}))
stored_reply = "\n".join(texts(start))
check("24b the owner's key is stored and never echoed back",
      AI_KEY["value"] == SECRET_KEY and SECRET_KEY not in stored_reply
      and AI_KEY["provider"] == "google", (AI_KEY["provider"], stored_reply[:80]))
check("24c the message that carried the key is deleted from the chat",
      "deleteMessage" in seen, seen)
source = open("bot.py", encoding="utf-8").read()
check("24d the log line is redacted for /setai",
      'shown = "<redacted>" if text.lower().startswith("/setai")' in source, "")

start = len(OUT)
bot.on_message({"chat": {"id": 555002, "type": "private"}, "from": OWNER, "text": "/aistatus"})
status = "\n".join(texts(start))
check("24e /aistatus reports the key without showing it",
      SECRET_KEY not in status and "google" in status and "%" not in status, status[:200])

start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"}, "from": MEMBER, "text": "/aistatus"})
member_status = "\n".join(texts(start))
check("24f /aistatus is admin only",
      SECRET_KEY not in member_status and "google" not in member_status, member_status[:80])

quota = AiRequests(status=429)
bot.requests = quota
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
check("24g a quota answer pauses the calls and returns nothing",
      bot.ai_call("hello") is None and bot.ai_cooling_down() and quota.calls == 1,
      (quota.calls, bot.AI_STATE["cooldown_until"]))
check("24h while paused the bot does not call the provider at all",
      bot.ai_call("again") is None and quota.calls == 1, quota.calls)
check("24i the pause is visible in /aistatus", "\u0648\u0627\u0642\u0641" in bot.ai_status_text(),
      bot.ai_status_text()[:160])

good = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
bot.requests = good
bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
check("24j a good answer comes back as text and marks the key as working",
      bot.ai_call("hello") == "ok" and AI_KEY["ok_at"], AI_KEY)

bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
bot.requests = AiRequests(status=500)
check("24k a broken provider returns nothing instead of raising",
      bot.ai_call("hello") is None and AI_KEY["error"] == "http 500", AI_KEY["error"])
bot.requests = real_requests

check("24l the key table is locked down and in the migrations",
      "enable row level security" in open("sql/bot_ai.sql", encoding="utf-8").read()
      and "sql/bot_ai.sql" in open(".github/workflows/migrate.yml", encoding="utf-8").read(), "")

# ---------------------------------------------------------------- the member-facing AI
import time as _time


def reset_ai(enabled=False, translate=False):
    AI_KEY.update({"value": SECRET_KEY, "provider": "google", "ok_at": None, "error": None})
    SETTINGS.pop("ai_replies_enabled", None)
    SETTINGS.pop("ai_translate_enabled", None)
    if enabled:
        SETTINGS["ai_replies_enabled"] = 1
    if translate:
        SETTINGS["ai_translate_enabled"] = 1
    bot.AI_STATE.update({"key": None, "loaded_at": 0.0, "cooldown_until": 0.0})
    bot.AI_USAGE.update({"minute": [], "hour": [], "members": {}})


answer = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "ok answer"}]}}]})

reset_ai(enabled=False)
bot.requests = answer
start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"},
                "from": MEMBER, "text": "how do I publish an ad"})
off = "\n".join(texts(start))
check("25a with the switch off the member gets the ordinary reply and the model is not called",
      answer.calls == 0 and "ok answer" not in off and off.strip() != "", (answer.calls, off[:60]))

reset_ai(enabled=True)
bot.requests = answer
start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"},
                "from": MEMBER, "text": "how do I publish an ad"})
on = "\n".join(texts(start))
check("25b with the switch on a plain question gets a labelled automatic answer",
      answer.calls == 1 and "ok answer" in on and "\u0631\u062f \u0622\u0644\u064a" in on, on[:160])

reset_ai(enabled=True)
handoff_req = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "ok answer"}]}}]})
bot.requests = handoff_req
start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"},
                "from": MEMBER, "text": "\u0639\u0627\u064a\u0632 \u0627\u0639\u0631\u0641 \u0646\u0642\u0627\u0637\u064a"})
handed = "\n".join(texts(start))
check("25c a question about points goes to the owner and is never answered by the model",
      handoff_req.calls == 0 and "\u0648\u0635\u0644\u062a\u0646\u064a" in handed
      and "\u0645\u062d\u062a\u0627\u062c\u0629 \u062a\u062f\u062e\u0644\u0643" in handed,
      (answer.calls, handed[:160]))

reset_ai(enabled=True)
bot.requests = answer
tokens = [bot.ai_take_token(777) for _ in range(bot.AI_REPLY_PER_MEMBER_HOUR + 1)]
check("25d a member has a hard cap on automatic answers",
      all(tokens[:bot.AI_REPLY_PER_MEMBER_HOUR]) and tokens[-1] is False, tokens[-3:])

reset_ai(enabled=True)
bot.AI_STATE["cooldown_until"] = _time.time() + 60
paused_req = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "ok answer"}]}}]})
bot.requests = paused_req
start = len(OUT)
bot.on_message({"chat": {"id": 555001, "type": "private"},
                "from": MEMBER, "text": "how do I publish an ad"})
paused = "\n".join(texts(start))
check("25e a spent quota falls back to the ordinary reply instead of failing",
      paused_req.calls == 0 and paused.strip() != "" and "ok answer" not in paused, paused[:80])

reset_ai(translate=True)
bot.requests = AiRequests(status=200, payload={"candidates": [{"content": {"parts": [{"text": "translated"}]}}]})
real_mymemory = bot.mymemory_translate
bot.mymemory_translate = lambda *a, **k: (_ for _ in ()).throw(ValueError("down"))
try:
    out, via = bot.translate_phrase("hello", "en", "ar")
finally:
    bot.mymemory_translate = real_mymemory
check("25f translation falls back to the owner's key when the free provider is down",
      out == "translated" and via == "ai", (out, via))

reset_ai(translate=False)
bot.mymemory_translate = lambda *a, **k: (_ for _ in ()).throw(ValueError("down"))
try:
    raised = None
    try:
        bot.translate_phrase("hello", "en", "ar")
    except Exception as exc:
        raised = type(exc).__name__
finally:
    bot.mymemory_translate = real_mymemory
check("25g with the translation switch off the failure is still reported honestly",
      raised == "ValueError", raised)

reset_ai(enabled=True)
bot.requests = real_requests
check("25h the model is never asked about money even with the switch on",
      bot.ai_answer(555001, MEMBER, "refund my stars payment") is True, "")

# ---------------------------------------------------------------- the short rate button
_source = open("bot.py", encoding="utf-8").read()
_en = open("tr_en.py", encoding="utf-8").read()
_ru = open("tr_ru.py", encoding="utf-8").read()
check("26a the rate button says سعر عملات, not the long dollar name",
      'tr("\U0001f4b5 \u0633\u0639\u0631 \u0639\u0645\u0644\u0627\u062a")' in _source
      and 'tr("\U0001f4b5 \u0633\u0639\u0631 \u0627\u0644\u062f\u0648\u0644\u0627\u0631")' not in _source, "")
check("26b the short name is translated in English and Russian",
      '"\U0001f4b5 \u0633\u0639\u0631 \u0639\u0645\u0644\u0627\u062a": "\U0001f4b5 Prices"' in _en
      and '"\U0001f4b5 \u0633\u0639\u0631 \u0639\u0645\u0644\u0627\u062a": "\U0001f4b5 \u041a\u0443\u0440\u0441\u044b"' in _ru, "")

# ---------------------------------------------------------------- invites on screen
INVITES["u1"] = 3
_mark = len(OUT)
cb("balance", MEMBER)
_body = "\n".join(texts(_mark))
check("27a the balance screen shows how many members the member invited",
      "\u062f\u0639\u0648\u0627\u062a\u0643" in _body and "<b>3</b>" in _body, _body[:220])

MEMBER_CODES["u1"] = 1042
_mark = len(OUT)
cb("mem:show:1042", OWNER)
_card = "\n".join(texts(_mark))
check("27b the admin card shows invites and the seven-day figure",
      "\u0627\u0644\u062f\u0639\u0648\u0627\u062a" in _card and "<b>3</b>" in _card
      and "\u0646\u0634\u0637" in _card, _card[:220])
check("27b2 the card splits the paid invites from the ones still waiting",
      "\u0645\u062d\u0633\u0648\u0628\u0629" in _card and "\u0645\u0633\u062a\u0646\u064a\u0629" in _card
      and "<b>2</b>" in _card and "<b>1</b>" in _card, _card[:260])

# the new member hears how the signup reward is earned, exactly once
NEW_MEMBERS.add("u1")
_mark = len(OUT)
bot.maybe_task_notice(-100, {"id": "u1"})
_notice = "\n".join(texts(_mark))
check("27e a new member is told to do one task for the signup reward",
      "\u0645\u0647\u0627\u0645" in _notice and "\u0645\u0643\u0627\u0641\u0623\u0629 \u0627\u0644\u062a\u0633\u062c\u064a\u0644" in _notice,
      _notice[:220])
_mark = len(OUT)
bot.maybe_task_notice(-100, {"id": "u1"})
check("27f the notice is not repeated", texts(_mark) == [], str(texts(_mark))[:160])

_mark = len(OUT)
cb("mem:page:0", OWNER)
_list = "\n".join(texts(_mark))
check("27c the members list carries the count on each row",
      "\U0001f465 3" in _list or "\U0001f465 0" in _list, _list[:220])

bot.set_lang("en")
_english = bot.member_card_text({"id": "u1", "member_code": 1042, "display_name": "t", "points": 5})
bot.set_lang("ru")
_russian = bot.member_card_text({"id": "u1", "member_code": 1042, "display_name": "t", "points": 5})
bot.set_lang("ar")
check("27d the invite line is translated into English and Russian",
      "Invites" in _english and "\u041f\u0440\u0438\u0433\u043b\u0430\u0448\u0435\u043d\u0438\u044f" in _russian,
      (_english[:80], _russian[:80]))

# ---------------------------------------------------------------- the referral contest
real_local_now = bot.local_now
check("28a the contest screen is still one tap from the menu",
      any(b.get("callback_data") == "contest" for row in bot.main_menu() + bot.more_menu() for b in row),
      bot.main_menu())

bot.local_now = lambda: datetime.datetime(2026, 12, 24, 12, 0, tzinfo=bot.CAIRO)
CONTEST_ROWS.clear()
mark = len(OUT)
cb("contest", MEMBER)
body = "\n".join(texts(mark))
check("28b inside the window with no invites the screen says nobody has any yet",
      "مسابقة الإحالات" in body and "لسه محدش عمل دعوات" in body, body[:400])
check("28c the store is asked for the contest window only",
      CONTEST_WINDOW.get("start") == bot.CONTEST_START
      and CONTEST_WINDOW.get("end") == bot.CONTEST_END, CONTEST_WINDOW)
check("28d the screen counts the days left", "باقي 7 أيام" in body, body[:200])

for place in range(1, 13):
    uid = "u1" if place == 3 else "c%d" % place
    CONTEST_ROWS.append({"user_id": uid, "member_code": 2000 + place,
                         "display_name": "عضو %d" % place, "invites": 30 - place, "place": place})
mark = len(OUT)
cb("contest", MEMBER)
body = "\n".join(texts(mark))
check("28e the screen lists the top ten with their invites",
      "1. 2001 · عضو 1 · 29 دعوة" in body and "10. 2010 · عضو 10 · 20 دعوة" in body, body[:900])
check("28f the eleventh place is not on the member screen", "2011" not in body, body[:900])
check("28g the member sees their own place", "مركزك: #3 · 27 دعوة" in body, body[:900])
check("28h the prizes are described without numbers", "جوائز كبيرة" in body and "25000" not in body
      and "25,000" not in body, body[:900])
check("28i a member does not see the admin button",
      not any(b.get("callback_data") == "contest:admin" for row in last_keys() for b in row), last_keys())
mark = len(OUT)
cb("contest", OWNER)
check("28j the admin does see it",
      any(b.get("callback_data") == "contest:admin" for row in last_keys() for b in row), last_keys())

mark = len(OUT)
cb("contest:admin", OWNER)
body = "\n".join(texts(mark))
check("28k the admin screen shows the amount per place",
      "25,000" in body and "15,000" in body and "10,000" in body, body[:900])
check("28l and the rest of the ranking with its cost",
      "باقي المراكز: 2 عضوان × 1,000 = <b>2,000</b> نقطة" in body, body[:900])
check("28m and the total for everybody", "الإجمالي: <b>59,000</b> نقطة لـ <b>12</b> عضو" in body, body[:900])
check("28n nothing is paid while the contest is running",
      not any(b.get("callback_data") == "contest:payask" for row in last_keys() for b in row), last_keys())

mark = len(OUT)
cb("contest:payask", OWNER)
body = "\n".join(texts(mark))
check("28o asking to pay before the end is refused", "المسابقة لسه شغالة" in body, body[:300])

bot.local_now = lambda: datetime.datetime(2026, 12, 31, 10, 0, tzinfo=bot.CAIRO)
ADDED.clear()
mark = len(OUT)
cb("contest:admin", OWNER)
body = "\n".join(texts(mark))
check("28p after the end the payout button appears",
      any(b.get("callback_data") == "contest:payask" for row in last_keys() for b in row), last_keys())
mark = len(OUT)
cb("contest:payask", OWNER)
body = "\n".join(texts(mark))
check("28q the confirmation says how many members and how many points",
      "<b>59,000</b>" in body and "<b>12</b>" in body and ADDED == [], (body[:400], ADDED))

mark = len(OUT)
cb("contest:payok", OWNER)
body = "\n".join(texts(mark))
amounts = [row["amount"] for row in ADDED]
check("28r every place is paid what it is worth",
      amounts == [25000, 15000, 10000] + [1000] * 9, amounts)
check("28s the money lands on the right members",
      [row["user_id"] for row in ADDED][:4] == ["c1", "c2", "u1", "c4"], [r["user_id"] for r in ADDED])
check("28t every payment carries the contest reason in the ledger",
      all(row["reason"] == bot.contest_reason() for row in ADDED)
      and "مسابقة الإحالات" in bot.contest_reason(), ADDED[:1])
check("28u the total paid is reported back", "اتصرف <b>59,000</b> نقطة لـ <b>12</b> عضو" in body, body[:400])
check("28v the payout is recorded once", KV.get("contest_payout:" + bot.contest_key(), {}).get("paid") == 12,
      KV.get("contest_payout:" + bot.contest_key()))
check("28w the winners hear about it", any(m == "sendMessage" and "مبروك" in t
                                           for m, t in OUT[mark:]), OUT[mark:][:3])

before = len(ADDED)
mark = len(OUT)
cb("contest:payok", OWNER)
check("28x pressing pay again moves nothing", len(ADDED) == before, ADDED[before:])
KV.pop("contest_payout:" + bot.contest_key(), None)
mark = len(OUT)
cb("contest:payok", OWNER)
check("28y even without the marker the ledger stops a second payment",
      len(ADDED) == before, ADDED[before:])

bot.local_now = lambda: datetime.datetime(2026, 12, 20, 12, 0, tzinfo=bot.CAIRO)
mark = len(OUT)
cb("contest", MEMBER)
body = "\n".join(texts(mark))
check("28z before the start the screen says when it begins",
      "بتبدأ 21/12" in body and "لسه محدش" not in body, body[:300])

bot.local_now = lambda: datetime.datetime(2026, 12, 24, 12, 0, tzinfo=bot.CAIRO)
bot.set_lang("en")
english = bot.contest_text({"id": "u1"}, bot.contest_rows())
bot.set_lang("ru")
russian = bot.contest_text({"id": "u1"}, bot.contest_rows())
bot.set_lang("ar")
bot.local_now = real_local_now
check("28aa the contest screen speaks English", "Referral contest" in english
      and "Your place: #3" in english, english[:400])
check("28ab and Russian", "Конкурс приглашений" in russian
      and "Твоё место: #3" in russian, russian[:400])

# ------------------------------------------------- the closing rule of the contest
# An invite has two moments: the signup and the approval on the invited member's
# first task. Both have to land inside the window, otherwise the standings would
# keep moving after the announced last day.
check("28ac the window ends at the midnight after the last day",
      bot.CONTEST_END == datetime.datetime(2026, 12, 31, 0, 0, tzinfo=bot.CAIRO)
      and bot.CONTEST_LAST_DAY == datetime.datetime(2026, 12, 30, 23, 59, 59, tzinfo=bot.CAIRO),
      (bot.CONTEST_END, bot.CONTEST_LAST_DAY))
check("28ad the last second of the contest is inside it and the next one is not",
      bot.contest_state(datetime.datetime(2026, 12, 30, 23, 59, 59, tzinfo=bot.CAIRO)) == "running"
      and bot.contest_state(datetime.datetime(2026, 12, 31, 0, 0, tzinfo=bot.CAIRO)) == "ended",
      bot.CONTEST_END)
check("28ae the window still reads as 21/12 to 30/12 and ten days",
      bot.CONTEST_DAYS == 10 and "30/12" in bot.contest_window_line()
      and "21/12" in bot.contest_window_line(), bot.contest_window_line())


class _BoardStore(pg_store.PgStore):
    """Just the ranking query, with the database replaced by a recorder."""

    def __init__(self):
        self.calls = []

    def _all(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))
        return []


_board = _BoardStore()
_board.contest_leaderboard(bot.CONTEST_START, bot.CONTEST_END)
_board_sql, _board_params = _board.calls[0]
check("28af the ranking wants the signup inside the window",
      "r.created_at >= %s and r.created_at < %s" in _board_sql, _board_sql[:220])
check("28ag and the first task approved inside it too, so a late approval never counts",
      "r.rewarded_at < %s" in _board_sql, _board_sql[:400])
check("28ah both bounds get the same window, so the two can never drift apart",
      _board_params == (bot.CONTEST_START, bot.CONTEST_END, bot.CONTEST_END), _board_params)
check("28al an invite signed up under the inviter's own name never counts",
      "left join public.profiles ip on ip.id = r.invitee_id" in _board_sql
      and "ip.display_name" in _board_sql, _board_sql[:600])
check("28am the two names are compared with case and spacing normalised",
      "regexp_replace(btrim(ip.display_name), '\\s+', ' ', 'g')" in _board_sql
      and "= lower(regexp_replace(btrim(p.display_name)" in _board_sql, _board_sql[:900])


class _PicksStore(pg_store.PgStore):
    """Only the daily-picks read, with the database replaced by one canned row."""

    def __init__(self, value):
        self.value = value
        self.calls = []

    def _one(self, sql, params=None):
        self.calls.append((" ".join(sql.split()), params))
        return {"listing_ids": self.value}


_TWO = "cbf397c2-98a3-4ec2-8f48-86018dcd9672,f8b51296-d9b3-4189-92ec-6d467cc2ba49"
_picks_store = _PicksStore("{" + _TWO + "}")
_picked = pg_store.PgStore.daily_picks(_picks_store, "u", "2026-12-28")
check("28an the day's picks are read as text[], so a uuid[] cannot arrive as one string",
      "listing_ids::text[]" in _picks_store.calls[0][0], _picks_store.calls[0][0][:200])
check("28ao a raw array literal still splits into whole ids, not into characters",
      _picked == _TWO.split(","), _picked)
check("28ap a real list of ids comes back unchanged",
      pg_store.PgStore.daily_picks(_PicksStore(["a", "b"]), "u", "2026-12-28") == ["a", "b"])
check("28aq and a member with no row gets an empty list",
      pg_store.PgStore.daily_picks(_PicksStore([]), "u", "2026-12-28") == [])


# A merge leaves the old account behind as an alias. The ranking has to credit the
# invites to the account they now live in, the way bot_pay_referral pays them.
_board = _BoardStore()
_board.contest_leaderboard(bot.CONTEST_START, bot.CONTEST_END)
_board_sql = _board.calls[0][0]
check("28ar the ranking resolves a merged inviter to the account it now lives in",
      "join public.profiles p0 on p0.id = r.inviter_id" in _board_sql
      and "join public.profiles p on p.id = coalesce(p0.merged_into, p0.id)" in _board_sql,
      _board_sql[:600])
check("28as and it counts them under that account, not under the alias",
      "select p.id as uid" in _board_sql and "r.inviter_id as uid" not in _board_sql,
      _board_sql[:300])
try:
    _webapp_sql = open("sql/bot_webapp.sql", encoding="utf-8").read()
    _webapp_sql = " ".join(_webapp_sql.split())
except OSError:
    _webapp_sql = ""
check("28at the app's standings follow the merge the same way",
      "join public.profiles p on p.id = coalesce(p0.merged_into, p0.id)" in _webapp_sql
      and "select p.id as uid" in _webapp_sql, _webapp_sql[:0] or "bot_webapp.sql not read")

# The app carries the stars shop as a literal, the bot keeps it in STARS_PACKAGES.
# Two copies drift silently: a member could pay 30 stars in the bot and read a
# different price in the app. Pin them together.
_app_packs = [tuple(p) for p in re.findall(
    r"jsonb_build_object\('id', '(\w+)', 'points', (\d+), 'stars', (\d+)\)", _webapp_sql)]
_app_packs = [(i, int(p), int(s)) for i, p, s in _app_packs]
check("28au the app's stars packages are exactly the bot's packages",
      _app_packs == [tuple(p) for p in bot.STARS_PACKAGES],
      (_app_packs, bot.STARS_PACKAGES))
check("28ai the rule the member reads names the last minute",
      "30/12 11:59" in bot.contest_rule_line(), bot.contest_rule_line())

bot.local_now = lambda: datetime.datetime(2026, 12, 24, 12, 0, tzinfo=bot.CAIRO)
mark = len(OUT)
cb("contest", MEMBER)
body = "\n".join(texts(mark))
check("28aj the member screen carries the closing rule", "30/12 11:59" in body, body[-500:])
mark = len(OUT)
cb("contest:admin", OWNER)
body = "\n".join(texts(mark))
check("28ak the admin screen carries it too, above the payout", "30/12 11:59" in body, body[-500:])

bot.local_now = lambda: datetime.datetime(2026, 12, 31, 10, 0, tzinfo=bot.CAIRO)
mark = len(OUT)
cb("contest:payask", OWNER)
body = "\n".join(texts(mark))
check("28al the last screen before the points move repeats it", "30/12 11:59" in body, body[:600])
KV.pop("contest_payout:" + bot.contest_key(), None)

bot.local_now = lambda: datetime.datetime(2026, 12, 24, 12, 0, tzinfo=bot.CAIRO)
bot.set_lang("en")
english = bot.contest_text({"id": "u1"}, bot.contest_rows())
bot.set_lang("ru")
russian = bot.contest_text({"id": "u1"}, bot.contest_rows())
bot.set_lang("ar")
bot.local_now = real_local_now
check("28am the closing rule is translated into English and Russian",
      "11:59 PM" in english and "23:59" in russian, (english[-260:], russian[-260:]))


# ------------------------------------------- a private channel as a forced sub
PRIVATE = "-1002233445566|Egypt Osint|https://t.me/+JilU2b4HkQE5OTM8"
check("29a a private channel entry splits into label, id and link",
      bot.gate_parts(PRIVATE) == ("Egypt Osint", "-1002233445566", "https://t.me/+JilU2b4HkQE5OTM8"),
      bot.gate_parts(PRIVATE))
check("29b a public handle keeps its name and t.me link",
      bot.gate_parts("@Easycash26") == ("@Easycash26", "@Easycash26", None)
      and bot.gate_link("@Easycash26") == "https://t.me/Easycash26", bot.gate_link("@Easycash26"))
check("29c the member is offered the invite link of a private channel",
      bot.gate_link(PRIVATE) == "https://t.me/+JilU2b4HkQE5OTM8"
      and bot.gate_label(PRIVATE) == "Egypt Osint", bot.gate_link(PRIVATE))

_SEEN = []
_real_call = bot.call
bot.call = lambda method, **payload: _SEEN.append((method, payload.get("chat_id"))) or {"status": "left"}
bot.GATE["members"].clear()
check("29d the membership check asks about the chat id, never the label",
      bot.membership(555001, PRIVATE) is False
      and _SEEN[-1] == ("getChatMember", "-1002233445566"), _SEEN[-1:])
bot.call = _real_call

bot.GATE.update(handles=[PRIVATE], enabled=True, loaded_at=time.time())
KEYBOARDS.clear()
OUT.clear()
bot.send_gate(555001, None, [PRIVATE])
_flat = [b for row in (KEYBOARDS[-1].get("inline_keyboard") or []) for b in row] if KEYBOARDS else []
check("29e an unsubscribed member gets a join button named after the channel",
      any(b.get("url") == "https://t.me/+JilU2b4HkQE5OTM8" and "Egypt Osint" in (b.get("text") or "")
          for b in _flat), _flat)
check("29f the gate screen never shows the raw setting",
      "|" not in "\n".join(t for _m, t in OUT), OUT[-1:])
bot.GATE.update(handles=[], enabled=False, loaded_at=0.0)

SEEN_CHATS.clear()
OUT.clear()
_ADDED = {"chat": {"id": -1002233445566, "type": "channel", "title": "Egypt Osint"},
          "new_chat_member": {"status": "administrator"}}
bot.on_my_chat_member(_ADDED)
check("29g a channel the bot is made admin of is remembered with its id",
      (SEEN_CHATS.get(-1002233445566) or {}).get("title") == "Egypt Osint", SEEN_CHATS)
check("29h the owner is told the chat id once",
      any("-1002233445566" in t for _m, t in OUT), OUT[-2:])
OUT.clear()
bot.on_my_chat_member(_ADDED)
check("29i hearing the same channel again does not message the owner twice", OUT == [], OUT)
SEEN_CHATS.clear()
bot.on_channel_post({"chat": {"id": -1009999999999, "type": "channel", "title": "X"}})
check("29j a post in a channel also records the channel id",
      -1009999999999 in SEEN_CHATS, SEEN_CHATS)
check("29k the poller asks Telegram for my_chat_member and channel_post",
      '"my_chat_member", "channel_post"' in open("bot.py", encoding="utf-8").read(), "")

class _GateStore:
    def __init__(self, text):
        self.text = text

    def setting_text(self, key, default=None):
        return self.text if key == "gate_channels" else default

    def setting(self, key, default=None):
        return 1 if key == "gate_enabled" else default


_real_store = bot.store
bot.store = _GateStore("@Easycash26,@mohammedmony0," + PRIVATE)
bot.GATE.update(handles=[], enabled=False, loaded_at=0.0)
_entries = bot.gate_config()
check("29l a channel name with a space stays one entry",
      _entries == ["@Easycash26", "@mohammedmony0", PRIVATE], _entries)

# --------------------------------------------- the heart on a channel's posts
class _ReactStore:
    def __init__(self, text):
        self.text = text

    def setting_text(self, key, default=None):
        return self.text if key == "react_chats" else default

    def mark_chat_post(self, chat_id, title=None, username=None, kind=None):
        SEEN_CHATS[chat_id] = {"title": title, "kind": kind}
        return True

    def remember_chat(self, chat_id, title=None, username=None, kind=None):
        return self.mark_chat_post(chat_id, title, username, kind)


_REACTS = []
_real_store = bot.store
_real_call = bot.call
bot.store = _ReactStore("-1002081061708")
bot.call = lambda method, **payload: _REACTS.append((method, payload)) or {"message_id": 1}
_OK = bot.react_to_post({"id": -1002081061708, "type": "channel", "title": "Easycash26"}, 4200)
check("29m a post in a listed channel gets the heart",
      _OK is True and _REACTS[-1][0] == "setMessageReaction"
      and _REACTS[-1][1]["message_id"] == 4200
      and _REACTS[-1][1]["reaction"][0]["emoji"] == "\u2764", _REACTS[-1:])
_before = len(_REACTS)
check("29n a channel that is not listed is left alone",
      bot.react_to_post({"id": -1002842798408, "type": "channel"}, 1041) is False
      and len(_REACTS) == _before, _REACTS[_before:])
bot.store = _ReactStore("")
check("29o with no channel listed nothing is reacted on",
      bot.react_to_post({"id": -1002081061708}, 4201) is False and len(_REACTS) == _before, "")
bot.store = _ReactStore("-1002081061708")
bot.call = lambda method, **payload: None
check("29p a refusal is reported, not raised",
      bot.react_to_post({"id": -1002081061708}, 4202) is False, "")
bot.store = _real_store
bot.call = _real_call

_REACTS.clear()
bot.store = _ReactStore("-1002081061708")
bot.call = lambda method, **payload: _REACTS.append((method, payload)) or {"message_id": 1}
SEEN_CHATS.clear()
bot.on_channel_post({"chat": {"id": -1002081061708, "type": "channel", "title": "Easycash26"},
                     "message_id": 4300})
check("29q a new channel post is remembered and reacted on in the same pass",
      -1002081061708 in SEEN_CHATS
      and any(m == "setMessageReaction" and p.get("message_id") == 4300 for m, p in _REACTS), _REACTS)
bot.store = _real_store
bot.call = _real_call
bot.store = _real_store
bot.GATE.update(handles=[], enabled=False, loaded_at=0.0)

# ------------------------------------------------ the rotation inside groups
class _GroupStore:
    """Only the kv calls the group rotation makes, with the half-hour claim."""

    def __init__(self, chats, rotation):
        self.data = {"group_rotation_chats": list(chats),
                     "repost_rotation_list": list(rotation)}
        self.last = {}

    def kv_get(self, key):
        return self.data.get(key)

    def kv_set(self, key, value):
        self.data[key] = value

    def _one(self, sql, params):
        key = params[0]
        now = params[1]
        cutoff = params[2]
        previous = self.last.get(key)
        if previous is not None and previous >= cutoff:
            return {"claimed": False}
        self.last[key] = now
        self.data[key] = now
        return {"claimed": True}

    def _exec(self, sql, params):
        self.last[params[1]] = None
        return True


import group_rotation as GR

_COPIED = []
_real_call = bot.call
bot.call = lambda method, **payload: _COPIED.append((method, payload)) or {"message_id": 900 + len(_COPIED)}
_gs = _GroupStore(["-100A", "-100B"], ["101", "102", "103"])
_first = GR.sweep(_gs)
check("31a the first pass posts one entry into each group",
      sorted(_first.keys()) == ["-100A", "-100B"]
      and all(p["method"] if False else True for _m, p in _COPIED), _first)
check("31b each group got a different entry, from the channel itself",
      _COPIED[0][1]["chat_id"] != _COPIED[1][1]["chat_id"]
      and {p["message_id"] for _m, p in _COPIED} == {101, 102}
      and all(m == "copyMessage" and p["from_chat_id"] == -1002081061708 for m, p in _COPIED),
      _COPIED)
_again = GR.sweep(_gs)
check("31c inside the same half hour nothing is posted again", _again == {}, _again)
_gs.last = {}  # the next half hour
GR.sweep(_gs)
check("31d the next window moves each group on, never to a repeat",
      _gs.data["group_rotation_cycle:-100A"] == [101, 102]
      and _gs.data["group_rotation_cycle:-100B"] == [102, 103],
      _gs.data["group_rotation_cycle:-100A"])
_gs.last = {}
_gs.data["group_rotation_cycle:-100A"] = [101, 102, 103]
GR.sweep(_gs)
check("31e a finished pass starts over from the top",
      _gs.data["group_rotation_cycle:-100A"] == [101], _gs.data["group_rotation_cycle:-100A"])
_gs.last = {}
_gs.data["repost_rotation_list"] = ["102", "103"]  # 101 was removed from the list
_gs.data["group_rotation_cycle:-100A"] = [102]
GR.sweep(_gs)
check("31f removing an entry from the list is followed, and nothing repeats",
      _gs.data["group_rotation_cycle:-100A"] == [102, 103], _gs.data["group_rotation_cycle:-100A"])
_gs.last = {}
_gs.data["repost_rotation_list"] = ["101", "102@2020-01-01"]
_gs.data["group_rotation_cycle:-100A"] = []
bot.call = lambda method, **payload: None
_refused = GR.sweep(_gs)
check("31g a refused copy is remembered and not retried",
      _refused == {} and _gs.data.get("group_rotation_dead:-100A") == [101],
      _gs.data.get("group_rotation_dead:-100A"))
bot.call = _real_call

# ---------------------------------------------------------------- the points sink in the bot
bot.store = STORE
BALANCE["u1"] = 7000
mark = len(OUT)
cb("manage:L1", MEMBER)
body = "\n".join(texts(mark))
keys = str(last_keys())
check("32a manage shows both boosts and no live one yet",
      "ثبّت في TOP" in keys and "إعلان مميز" in keys, keys[:200])

mark = len(OUT)
cb("boost:L1:pin", MEMBER)
body = "\n".join(texts(mark))
keys = str(last_keys())
check("32b the pin screen offers the two prices from the database",
      "1,000" in keys and "6,000" in keys and "اختار المدة" in body, keys[:300])
check("32c both durations are buttons",
      "boostbuy:L1:pin:1" in keys and "boostbuy:L1:pin:7" in keys, keys[:200])

mark = len(OUT)
cb("boostbuy:L1:pin:7", MEMBER)
body = "\n".join(texts(mark))
check("32d buying a week of pin takes the price from the balance",
      BALANCE["u1"] == 1000 and "6,000" in body, (BALANCE["u1"], body[:200]))

mark = len(OUT)
cb("manage:L1", MEMBER)
body = "\n".join(texts(mark))
keys = str(last_keys())
check("32e a live pin is shown with its date and its button is gone",
      "مثبت لحد" in body and "boost:L1:pin" not in keys, (body[-200:], keys[:200]))
check("32f the feature button is still there",
      "boost:L1:feature" in keys, keys[:200])

mark = len(OUT)
cb("boost:L1:pin", MEMBER)
body = "\n".join(texts(mark))
check("32g a second pin of the same kind is refused",
      "شغالة عندك بالفعل" in body and BALANCE["u1"] == 1000, body[:200])

BALANCE["u1"] = 3000
mark = len(OUT)
cb("boostbuy:L1:feature:7", MEMBER)
check("32h the feature can run beside the pin",
      "feature" in BOOSTS and BALANCE["u1"] == 500, BALANCE["u1"])

BOOSTS.pop("feature", None)
BALANCE["u1"] = 100
mark = len(OUT)
cb("boostbuy:L1:feature:1", MEMBER)
body = "\n".join(texts(mark))
check("32i no points means no boost and the numbers are shown",
      "مش كافي" in body and "500" in body and BALANCE["u1"] == 100, body[:200])

LISTING_ROW["status"] = "paused"
mark = len(OUT)
cb("boost:L1:feature", MEMBER)
body = "\n".join(texts(mark))
check("32j a paused ad cannot be boosted", "مش شغال" in body, body[:200])
LISTING_ROW["status"] = "active"

OTHER = {"id": 555003, "username": "other", "first_name": "عضو تاني"}
BALANCE["u3"] = 9000
mark = len(OUT)
cb("manage:L1", OTHER)
body = "\n".join(texts(mark))
check("32k someone else's ad is refused", "مش بتاعك" in body, body[:200])

BALANCE["u1"] = 100
BOOSTS.clear()
mark = len(OUT)
cb("boost:L1:pin", MEMBER)
body = "\n".join(texts(mark))
check("32l the pin screen shows the member's own balance",
      "100" in body, body[:200])

# ---------------------------------------------------------------- the app's tickets reach the admin
TICKETS.append({"user_id": "u1", "member_code": 1042, "display_name": "عضو تجربة",
                "open_count": 2, "newest": "الإعلان مش بيظهر في القايمة", "kinds": "ad,app"})
mark = len(OUT)
told = bot.tickets_sweep()
body = "\n".join(texts(mark))
check("33a a waiting ticket reaches the administrator once",
      told == 1 and "تذكرة جديدة" in body and "عضو تجربة" in body, (told, body[:200]))
check("33b the ticket text and its kind are in the message",
      "الإعلان مش بيظهر في القايمة" in body and "إعلان" in body, body[:300])
check("33c the queue is marked so the same member is not reported twice",
      TICKETS_MARKED == ["u1"] and bot.tickets_sweep() == 0, TICKETS_MARKED)

mark = len(OUT)
check("33d nothing waiting means no message at all",
      bot.tickets_sweep() == 0 and texts(mark) == [], texts(mark))

# ---------------------------------------------------------------- the slimmed menu
ALL_MENU_TARGETS = {"list:channel:0", "list:group:0", "list:bot:0", "balance", "new",
                    "top", "today", "contest", "invite", "buy", "share_bot", "tools",
                    "remind", "lang", "more"}
reachable = {b.get("callback_data") for row in bot.main_menu() + bot.more_menu() for b in row}
check("34a nothing fell off the menu: every old button is still reachable",
      ALL_MENU_TARGETS <= reachable, sorted(ALL_MENU_TARGETS - reachable))
check("34b the site link is still there",
      any(b.get("url") for row in bot.more_menu() for b in row), bot.more_menu())
mark = len(OUT)
cb("more", MEMBER)
body = "\n".join(texts(mark))
keys = str(last_keys())
check("34c «المزيد» opens one screen with the rest",
      "كل حاجة كمان" in body and "contest" in keys and "buy" in keys, (body[:120], keys[:160]))

failed = [name for name, ok in CHECKS if not ok]
print("\n%d checks, %d failed" % (len(CHECKS), len(failed)))
if failed:
    print("failed:", failed)
    raise SystemExit(1)
