"""Offline tests for «مهام النهاردة», the daily login bonus and the first-task
message. No Telegram, no network, no database.

The two things that must never go wrong are covered by driving the real handlers:
a bonus paid twice, and the first-task message sent twice.

Run: python3 test_daily.py
"""
import re

import bot

OUT = []          # (method, text)
KEYBOARDS = []
CHECKS = []
DAY = {"value": "2026-12-26"}


def next_day(value):
    DAY["value"] = value


class FakeStore:
    """Only what these three features touch, with the same rules as the SQL."""

    def __init__(self):
        self.points = {"u1": 0, "u2": 50000, "u3": 50000, "u9": 0, "u8": 0}
        self.bonus = {}            # (user_id, day) -> points paid
        self.ledger = []           # (user_id, delta, reason, kind)
        self.picks = {}            # (user_id, day) -> [listing ids]
        self.candidate_calls = []  # (user_id, day, limit)
        self.notices = set()       # members already told they can spend points
        self.claims = {}
        self.tg = {"u1": 555001, "u2": 555002, "u3": 555003, "u9": 555009, "u8": 555008}
        self.language = {}
        self.listings = [
            self._ad("l1", "قناة أولى", "u2"),
            self._ad("l2", "جروب تاني", "u2"),
            self._ad("l3", "بوت تالت", "u2"),
            self._ad("l4", "قناة رابعة", "u2"),
            self._ad("l5", "إعلان صاحب الحساب", "u1"),
            self._ad("l6", "إعلان عملته قبل كده", "u2"),
            self._ad("l7", "إعلان موقوف", "u2", status="paused"),
        ]

    @staticmethod
    def _ad(listing_id, title, owner, status="active", slots=5, taken=0, reward=1000):
        return {"id": listing_id, "title": title, "type": "channel",
                "telegram_ref": "https://t.me/" + listing_id, "required_action": "انضم واستنى",
                "reward_points": reward, "is_pinned": False, "is_permanent": False,
                "status": status, "owner_id": owner, "held_points": reward * slots,
                "slots_total": slots, "slots_taken": taken}

    # ---------- people ----------
    def limits(self):
        return {"publish_cost": 10, "starter_points": 0, "referral_bonus": 1000, "max_listings": 5,
                "promo_reward": 50, "referral_cap": 0, "min_reward": 1000, "min_slots": 10,
                "auto_approve_hours": 24}

    def ensure_user(self, tg_id, username=None, first_name=None):
        for user_id, value in self.tg.items():
            if value == tg_id:
                return self.profile(user_id)
        return None

    def profile(self, user_id):
        if user_id not in self.points:
            return None
        return {"id": user_id, "display_name": "عضو " + user_id, "points": self.points[user_id],
                "invite_code": "CODE" + user_id, "is_banned": False,
                "language": self.language.get(user_id)}

    def linked_profile(self, tg_id):
        return None

    def telegram_id_for(self, user_id):
        return self.tg.get(user_id)

    def set_language(self, user_id, lang):
        self.language[user_id] = lang

    # ---------- the daily login bonus ----------
    def take_daily_bonus(self, user_id, day, points=30):
        key = (user_id, day)
        if key in self.bonus:
            return None
        self.bonus[key] = int(points)
        self.points[user_id] = self.points.get(user_id, 0) + int(points)
        self.ledger.append((user_id, int(points), "daily login bonus", "daily"))
        return self.points[user_id]

    # ---------- the day's three ads ----------
    def _usable(self, user_id, row):
        if row["status"] != "active" or row["owner_id"] == user_id:
            return False
        if row["slots_taken"] >= row["slots_total"]:
            return False
        return not self.has_claim(user_id, row["id"])

    def today_candidates(self, user_id, day, limit=3):
        self.candidate_calls.append((user_id, day, limit))
        rows = [row for row in self.listings if self._usable(user_id, row)]
        # the same seed the database uses: the member and the day
        import hashlib
        rows.sort(key=lambda row: hashlib.md5(
            ("%s:%s:%s" % (row["id"], day, user_id)).encode()).hexdigest())
        return [dict(row) for row in rows[:int(limit)]]

    def daily_picks(self, user_id, day):
        return list(self.picks.get((user_id, day)) or [])

    def save_daily_picks(self, user_id, day, listing_ids):
        self.picks.setdefault((user_id, day), list(listing_ids))
        return self.daily_picks(user_id, day)

    # ---------- ads and claims ----------
    def listing(self, listing_id):
        for row in self.listings:
            if row["id"] == listing_id:
                return dict(row)
        return None

    def has_claim(self, user_id, listing_id):
        return any(c["claimant_id"] == user_id and c["listing_id"] == listing_id
                   for c in self.claims.values())

    def claim(self, claim_id):
        claim = self.claims.get(claim_id)
        if not claim:
            return None
        row = self.listing(claim["listing_id"])
        out = dict(claim)
        out.update(owner_id=row["owner_id"], title=row["title"], reward_points=row["reward_points"],
                   listing_status=row["status"], display_name="عضو " + claim["claimant_id"])
        return out

    def approve_claim(self, claim_id, actor_id):
        claim = self.claims[claim_id]
        if claim["status"] != "pending_review":
            raise bot.StoreError("claim is already %s" % claim["status"])
        claim["status"] = "confirmed"
        claim["reviewed_at"] = "now"
        row = self.listing(claim["listing_id"])
        self.points[claim["claimant_id"]] += row["reward_points"]
        return dict(claim)

    def add_claim(self, claim_id, user_id, listing_id, status="pending_review"):
        self.claims[claim_id] = {"id": claim_id, "listing_id": listing_id, "claimant_id": user_id,
                                 "status": status, "proof_text": "proof", "reviewed_at": None}
        for row in self.listings:
            if row["id"] == listing_id and status == "pending_review":
                row["slots_taken"] += 1
        return self.claims[claim_id]

    def my_listings(self, user_id):
        return [dict(row) for row in self.listings if row["owner_id"] == user_id]

    def pending_claims(self, owner_id, limit=20):
        return []

    def referral_counts(self, user_id):
        return {}

    def notify_off(self, user_id):
        return False

    # ---------- the first approved claim ----------
    def first_task_notice_take(self, user_id, claim_id=None):
        if user_id in self.notices:
            return False
        self.notices.add(user_id)
        return True

    def first_task_pending(self, limit=50):
        out = []
        for user_id in dict.fromkeys(c["claimant_id"] for c in self.claims.values()
                                     if c["status"] == "confirmed"):
            if user_id not in self.notices:
                claim_id = [c["id"] for c in self.claims.values()
                            if c["claimant_id"] == user_id and c["status"] == "confirmed"][0]
                out.append({"user_id": user_id, "claim_id": claim_id})
        return out[:int(limit)]


STORE = FakeStore()
STORE.add_claim("c0", "u1", "l6")   # the member already claimed this one
bot.store = STORE
bot.limits = STORE.limits()
bot.gate_blocks = lambda *args, **kwargs: False


def fake_call(method, **payload):
    if method in ("sendMessage", "editMessageText", "sendPhoto"):
        OUT.append((method, payload.get("text") or payload.get("caption") or ""))
        KEYBOARDS.append(payload.get("reply_markup") or {})
    return {"message_id": 1}


bot.call = fake_call
bot.send_photo = lambda chat_id, file_id, caption, keyboard=None: fake_call(
    "sendPhoto", text=caption, reply_markup=keyboard)


MEMBER = {"id": 555001, "username": "member", "first_name": "عضو"}
OWNER = {"id": 555002, "username": "owner", "first_name": "صاحب"}
OTHER = {"id": 555003, "username": "other", "first_name": "تاني"}
NEWBIE = {"id": 555009, "username": "newbie", "first_name": "جديد"}
EMPTY = {"id": 555008, "username": "empty", "first_name": "فاضي"}


def check(name, ok, detail=""):
    CHECKS.append((name, bool(ok)))
    print(("PASS  " if ok else "FAIL  ") + name + (("  -- " + str(detail)) if detail and not ok else ""))


def texts(since=0):
    return "\n".join(text for _method, text in OUT[since:])


def cb(data, user, message_id=7):
    before = len(OUT)
    bot.on_callback({"id": "cb", "data": data, "from": user,
                     "message": {"chat": {"id": user["id"]}, "message_id": message_id}})
    return texts(before)


def last_keyboard():
    return (KEYBOARDS[-1] or {}).get("inline_keyboard") or []


def button_callbacks():
    return [button.get("callback_data") for row in last_keyboard() for button in row]


def reset():
    bot.SESSIONS.clear()
    bot.BONUS_SEEN.clear()


# The day the bot thinks it is: the whole feature hangs off the Cairo day.
bot.today_key = lambda: DAY["value"]

# ---------------------------------------------------------------- 1) daily bonus
reset()
t = cb("menu", MEMBER)
check("1a the first visit of the day pays 30 points",
      STORE.points["u1"] == 30 and "مكافأة الدخول" in t, (STORE.points["u1"], t[:80]))
check("1a2 the screen that follows shows the balance the bonus made",
      "رصيدك: <b>30</b>" in t, t[:200])
check("1b the ledger reason is the one the contest filters out",
      STORE.ledger == [("u1", 30, "daily login bonus", "daily")], STORE.ledger)

t = cb("menu", MEMBER)
check("1c a second visit the same day pays nothing",
      STORE.points["u1"] == 30 and "مكافأة الدخول" not in t, (STORE.points["u1"], t[:80]))

# the same member, another worker: the in-process cache is empty, the database
# row is what stops the second payment
bot.BONUS_SEEN.clear()
t = cb("today", MEMBER)
check("1d a second worker (cache cleared) still cannot pay twice",
      STORE.points["u1"] == 30 and "مكافأة الدخول" not in t, (STORE.points["u1"], t[:80]))
check("1e only one ledger row exists after three visits",
      len(STORE.ledger) == 1, STORE.ledger)

# a two-point tap: the handler runs twice before the first reply is even read
bot.BONUS_SEEN.clear()
bot.daily_bonus(555001, STORE.profile("u1"))
check("1f calling the bonus twice in a row pays once", STORE.points["u1"] == 30, STORE.points["u1"])

next_day("2026-12-27")
t = cb("menu", MEMBER)
check("1g the next Cairo day pays again",
      STORE.points["u1"] == 60 and "مكافأة الدخول" in t, (STORE.points["u1"], t[:80]))
check("1h one ledger row per day, both with the same reason",
      [row[2] for row in STORE.ledger] == ["daily login bonus", "daily login bonus"], STORE.ledger)
next_day("2026-12-26")

# the contest must not see these points
sql = open("sql/bot_extras.sql", encoding="utf-8").read()
body = sql.split("bot_week_earners", 1)[1].split("bot_top_members", 1)[0]
check("1i bot_week_earners leaves the login bonus out",
      "'daily login bonus'" in body, body[:200])
check("1j and still leaves the owner's account (1025) out", "member_code = 1025" in body)

# ---------------------------------------------------------------- 2) today's ads
reset()
t = cb("today", MEMBER)
picked = STORE.daily_picks("u1", DAY["value"])
check("2a three ads are picked and stored for the day", len(picked) == 3, picked)
check("2b none of them is the member's own ad", "l5" not in picked, picked)
check("2c none of them is one he already claimed", "l6" not in picked, picked)
check("2d none of them is paused", "l7" not in picked, picked)
shown = [listing_id for listing_id in picked if "card:%s" % listing_id in button_callbacks()]
check("2e the screen shows the three cards with the open button",
      "مهام النهاردة" in t and len(shown) == 3, (picked, button_callbacks()))
check("2f the day's list is the day's list, not the opening hour's",
      STORE.candidate_calls == [("u1", DAY["value"], 3)], STORE.candidate_calls)

# a new ad arrives at noon: today's three must not move
STORE.listings.append(STORE._ad("l8", "إعلان جديد النهاردة", "u2"))
t = cb("today", MEMBER)
check("2g a new ad at noon does not reshuffle today's three",
      STORE.daily_picks("u1", DAY["value"]) == picked and len(STORE.candidate_calls) == 1,
      STORE.candidate_calls)

# one of them fills up: the card is dropped, the other two stay
for row in STORE.listings:
    if row["id"] == picked[0]:
        row["slots_taken"] = row["slots_total"]
t = cb("today", MEMBER)
check("2h a card that filled up is dropped, the rest stay",
      "card:%s" % picked[0] not in button_callbacks()
      and "card:%s" % picked[1] in button_callbacks(), button_callbacks())
check("2i and the screen says there are fewer than three",
      "عدد المهام المتاحة" in t, t[:300])

# the member claims one of them: it must not come back today
STORE.add_claim("c9", "u1", picked[1])
t = cb("today", MEMBER)
check("2j an ad the member claimed is not offered again", "card:%s" % picked[1] not in button_callbacks(),
      button_callbacks())

# a new day, and a member with nothing to do
next_day("2026-12-27")
cb("today", MEMBER)
check("2k the next day picks again", STORE.candidate_calls[-1][1] == "2026-12-27",
      STORE.candidate_calls)
next_day("2026-12-26")

for row in STORE.listings:
    row["status"] = "paused"
t = cb("today", EMPTY)
check("2l nothing to do says so", "مفيش مهام متاحة ليك دلوقتي" in t, t[:200])
for row in STORE.listings:
    if row["id"] in ("l1", "l2"):
        row["status"] = "active"
t = cb("today", NEWBIE)
check("2m fewer than three shows what there is and says so",
      "عدد المهام المتاحة ليك 2 بس" in t, t[:300])

# the button exists on the main menu
reset()
t = cb("menu", MEMBER)
check("2n the main menu carries «مهام النهاردة»", "today" in button_callbacks(), button_callbacks())
for row in STORE.listings:
    row["status"] = "active" if row["id"] != "l7" else "paused"

# ------------------------------------------------- 3) the first-task message, once
reset()
STORE.add_claim("c1", "u1", "l1")
before = len(OUT)
cb("rvok:c1", OWNER)
sent = texts(before)
check("3a the first approved claim sends the message",
      "أول مهمة" in sent and "بقى عندك" in sent, sent[:200])
check("3b it carries the button that creates an ad", "new" in button_callbacks(), button_callbacks())
check("3c it says what he has now, from his real balance",
      "بقى عندك <b>%s نقطة</b>" % bot._num(STORE.points["u1"]) in sent,
      (STORE.points["u1"], sent[-200:]))

STORE.add_claim("c2", "u1", "l2")
before = len(OUT)
cb("rvok:c2", OWNER)
sent = texts(before)
check("3d the second approved claim sends it no more",
      "أول مهمة" not in sent and "اتقبل إثباتك" in sent, sent[:200])

before = len(OUT)
told = bot.first_task_sweep()
check("3e the sweep finds nobody left to tell", told == 0 and "أول مهمة" not in texts(before),
      (told, texts(before)[:120]))

# the website approves a claim without the bot: the sweep catches it, once
STORE.add_claim("c3", "u3", "l3", status="confirmed")
before = len(OUT)
told = bot.first_task_sweep()
check("3f an approval made on the website is told once by the sweep",
      told == 1 and "أول مهمة" in texts(before), (told, texts(before)[:200]))
before = len(OUT)
told = bot.first_task_sweep()
check("3g and never a second time", told == 0 and "أول مهمة" not in texts(before), told)

# ---------------------------------------------------------------- 4) translations
import i18n

ARABIC = re.compile(r"[\u0600-\u06FF]")
for lang in ("en", "ru"):
    i18n.set_lang(lang)
    today_screen = bot.today_text([], None) + bot.today_head() + bot.tr("النهاردة عدد المهام المتاحة ليك %s بس.") % "2"
    task_screen = bot.first_task_text(1000)
    bonus_screen = bot.tr("🎁 مكافأة الدخول النهاردة: <b>%s نقطة</b>\nرصيدك بقى <b>%s</b> نقطة.") % ("30", "1,030")
    check("4%s «مهام النهاردة» and the first-task message are translated" % lang,
          not ARABIC.search(today_screen) and not ARABIC.search(task_screen)
          and not ARABIC.search(bonus_screen),
          (today_screen[:80], task_screen[:80], bonus_screen[:80]))
i18n.set_lang("ar")

failed = [name for name, ok in CHECKS if not ok]
print("\n%d checks, %d failed" % (len(CHECKS), len(failed)))
if failed:
    print("failed:", failed)
    raise SystemExit(1)
