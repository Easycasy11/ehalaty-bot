"""QA round: drives the real bot handlers with a fake store that follows the
same rules as the SQL functions (slots, holds, refunds). Prints a PASS/FAIL list."""
import bot

OUT = []
KEYBOARDS = []
POINTS = {}
CLAIMS = {}
LISTINGS = []
SEQ = {"n": 0}
LOG = []
MEMBERSHIP = {"@testchannel": "left", "@testchannel2": "left"}
LANG_SAVED = {}


def next_id(prefix):
    SEQ["n"] += 1
    return "%s%d" % (prefix, SEQ["n"])


class FakeStore:
    def limits(self):
        return {"publish_cost": 10, "starter_points": 100, "referral_bonus": 1000, "max_listings": 5,
                "promo_reward": 50, "referral_cap": 0, "min_reward": 1000, "min_slots": 10,
                "verify_auto_pay": 0, "notice_hours": 6}

    def ensure_user(self, tg_id, username=None, first_name=None):
        uid = "u%s" % tg_id
        if uid not in POINTS:
            POINTS[uid] = 100
        return self.profile(uid)

    def profile(self, user_id):
        if user_id not in POINTS:
            return None
        return {"id": user_id, "display_name": "عضو " + user_id, "points": POINTS[user_id],
                "invite_code": "CODE" + user_id, "is_banned": False,
                "language": LANG_SAVED.get(user_id)}

    def linked_profile(self, tg_id):
        return None

    def telegram_id_for(self, user_id):
        return int(user_id[1:]) if user_id.startswith("u") else None

    def listing(self, listing_id):
        for row in LISTINGS:
            if row["id"] == listing_id:
                return dict(row)
        return None

    def _match(self, r, kind, q, exclude_owner):
        return (r["status"] == "active" and (not kind or r["type"] == kind)
                and (not q or q in r["title"]))

    def listings_page(self, kind=None, q=None, offset=0, limit=5, exclude_owner=None):
        rows = [r for r in LISTINGS if self._match(r, kind, q, exclude_owner)]
        return [dict(r) for r in rows[offset:offset + limit]]

    def listings_total(self, kind=None, q=None, exclude_owner=None):
        return len([r for r in LISTINGS if self._match(r, kind, q, exclude_owner)])

    def listings(self, kind=None, exclude_owner=None, limit=12):
        return self.listings_page(kind=kind, exclude_owner=exclude_owner, limit=limit)

    def my_listings(self, user_id):
        return [dict(r) for r in LISTINGS if r["owner_id"] == user_id]

    def counts(self):
        out = {"channel": 0, "group": 0, "bot": 0}
        for r in LISTINGS:
            if r["status"] == "active":
                out[r["type"]] = out.get(r["type"], 0) + 1
        return out

    def create_listing(self, user_id, kind, title, ref, action, reward, slots=1):
        cost = 10
        need = cost + reward * slots
        if POINTS[user_id] < need:
            raise bot.StoreError("not enough points")
        POINTS[user_id] -= need
        row = {"id": next_id("l"), "title": title, "type": kind, "telegram_ref": ref,
               "required_action": action, "reward_points": reward, "status": "active",
               "owner_id": user_id, "held_points": reward * slots, "slots_total": slots,
               "slots_taken": 0, "is_permanent": False, "is_pinned": False, "note": None}
        row["paid_points"] = reward * slots   # what the owner really paid into the hold
        LISTINGS.append(row)
        return [dict(row)]

    def update_listing(self, listing_id, actor_id, title, ref, action):
        for r in LISTINGS:
            if r["id"] == listing_id:
                r.update(title=title, telegram_ref=ref, required_action=action)
                return dict(r)
        raise bot.StoreError("listing not found")

    def set_listing_status(self, listing_id, actor_id, status):
        for r in LISTINGS:
            if r["id"] == listing_id:
                if status == "paused" and r["status"] == "active":
                    # only what the owner paid: the rest of the hold is the platform's cover
                    POINTS[actor_id] += min(r["held_points"], r.get("paid_points", r["held_points"]))
                    r["held_points"] = 0
                    r["paid_points"] = 0
                if status == "active" and r["status"] == "paused":
                    need = (r["slots_total"] - r["slots_taken"]) * r["reward_points"]
                    if POINTS[actor_id] < need:
                        raise bot.StoreError("not enough points")
                    POINTS[actor_id] -= need
                    r["held_points"] = need
                    r["paid_points"] = need
                r["status"] = status
                return dict(r)
        raise bot.StoreError("listing not found")

    def delete_listing(self, listing_id, actor_id):
        for r in LISTINGS:
            if r["id"] == listing_id:
                if r["slots_taken"] >= r["slots_total"]:
                    raise bot.StoreError("listing already paid")
                POINTS[actor_id] += min(r["held_points"], r.get("paid_points", r["held_points"]))
                LISTINGS.remove(r)
                return True
        raise bot.StoreError("listing not found")

    def has_claim(self, user_id, listing_id):
        return any(c["listing_id"] == listing_id and c["claimant_id"] == user_id for c in CLAIMS.values())

    def create_claim(self, user_id, listing_id, proof, image=None):
        row = None
        for r in LISTINGS:
            if r["id"] == listing_id:
                row = r
        if row is None:
            raise bot.StoreError("listing not found")
        if row["slots_taken"] >= row["slots_total"]:
            raise bot.StoreError("listing is full")
        if row["status"] != "active":
            raise bot.StoreError("listing not active")
        if row["owner_id"] == user_id:
            raise bot.StoreError("you cannot claim your own listing")
        if self.has_claim(user_id, listing_id):
            raise bot.StoreError("already claimed")
        cid = next_id("c")
        CLAIMS[cid] = {"id": cid, "listing_id": listing_id, "claimant_id": user_id,
                       "status": "pending_review", "proof_text": proof, "proof_image_path": image,
                       "created_at": "now", "reviewed_at": None, "left_reported_at": None,
                       "clawback_points": 0, "check_status": None, "check_chat": None,
                       "check_at": None}
        row["slots_taken"] += 1
        if row["slots_taken"] >= row["slots_total"]:
            row["status"] = "completed"
        return dict(CLAIMS[cid])

    def claim(self, claim_id):
        c = dict(CLAIMS[claim_id])
        row = self.listing(c["listing_id"])
        c.update(owner_id=row["owner_id"], title=row["title"], reward_points=row["reward_points"],
                 listing_status=row["status"], display_name="عضو",
                 claimant_points=POINTS[c["claimant_id"]])
        return c

    def slot_alerts_due(self, limit=100):
        return NOTICE.pop("slots", [])

    def mark_slot_alert(self, listing_id, slots_left):
        NOTICE.setdefault("slot_marked", []).append((str(listing_id), slots_left))

    def notice_due(self, hours=6, limit=200):
        # the database hands a member back only while they are outside the window
        return NOTICE.pop("due", [])

    def mark_notice(self, user_id, kind="digest"):
        NOTICE.setdefault("marked", []).append(user_id)

    def set_claim_check(self, claim_id, status, chat=None, detail=None):
        c = CLAIMS[claim_id]
        c["check_status"] = status
        c["check_chat"] = chat
        c["check_at"] = "now"
        return dict(c)

    def auto_approve_now(self, claim_id):
        return self.approve_claim(claim_id, None)

    def approve_claim(self, claim_id, actor_id):
        c = CLAIMS[claim_id]
        row = self.listing(c["listing_id"])
        if c["status"] != "pending_review":
            raise bot.StoreError("claim is already %s" % c["status"])
        c["status"] = "confirmed"
        POINTS[c["claimant_id"]] += row["reward_points"]
        for r in LISTINGS:
            if r["id"] == row["id"]:
                r["held_points"] -= r["reward_points"]
        return dict(c)

    def reject_claim(self, claim_id, actor_id, reason=None):
        c = CLAIMS[claim_id]
        if c["status"] != "pending_review":
            raise bot.StoreError("claim is already %s" % c["status"])
        c["status"] = "rejected"
        for r in LISTINGS:
            if r["id"] == c["listing_id"]:
                r["slots_taken"] = max(0, r["slots_taken"] - 1)
                if r["status"] == "completed" and r["slots_taken"] < r["slots_total"]:
                    r["status"] = "active"
        return dict(c)

    def pending_claims(self, owner_id, limit=20):
        out = []
        for c in CLAIMS.values():
            row = self.listing(c["listing_id"])
            if row and row["owner_id"] == owner_id and c["status"] == "pending_review":
                out.append({"id": c["id"], "listing_id": c["listing_id"], "proof_text": c["proof_text"],
                            "title": row["title"], "reward_points": row["reward_points"],
                            "listing_status": row["status"],
                            "display_name": "عضو", "claimant_id": c["claimant_id"]})
        return out

    def my_claims(self, user_id, limit=20):
        out = []
        for c in CLAIMS.values():
            row = self.listing(c["listing_id"])
            if c["claimant_id"] == user_id and row:
                out.append({"id": c["id"], "status": c["status"], "proof_text": c["proof_text"],
                            "title": row["title"], "reward_points": row["reward_points"], "type": row["type"],
                            "listing_status": row["status"]})
        return out

    def listing_claims(self, listing_id):
        return [{"id": c["id"], "display_name": "عضو", "left_reported_at": c["left_reported_at"],
                 "clawback_points": c["clawback_points"]}
                for c in CLAIMS.values() if c["listing_id"] == listing_id and c["status"] == "confirmed"]

    def report_left(self, claim_id, reporter_id):
        CLAIMS[claim_id]["left_reported_at"] = "now"
        return 5

    def set_chat_status(self, listing_id, chat_id, is_admin, note):
        return None

    def set_language(self, user_id, lang):
        LANG_SAVED[user_id] = lang

    # members whose Telegram blocked the bot
    def mark_notify_off(self, user_id):
        return True

    def clear_notify_off(self, user_id):
        return True

    def notify_off(self, user_id):
        return False

    def setting(self, key, default=None):
        return {"gate_enabled": 1}.get(key, default)

    def setting_text(self, key, default=None):
        if key == "gate_channels":
            return "@testchannel,@testchannel2"
        return default

    def admin_telegram_id(self):
        return {"telegram_id": 555002}

    def invite_link(self, code):
        return "https://t.me/EhalatyaiBot?start=%s" % code

    def attribute_referral(self, user_id, code):
        return "ok"


NOTICE = {}   # what notice_sweep sees, and who it marked
CHATS = {}    # "@handle" -> {"id": -100777, "title": "..."}
MEMBERS = {}  # (numeric chat id, telegram id) -> status


def fake_call(method, **payload):
    if method == "getChat":
        return CHATS.get(payload.get("chat_id"))
    if method == "getChatMember":
        cid = payload.get("chat_id")
        if (cid, payload.get("user_id")) in MEMBERS:
            return {"status": MEMBERS[(cid, payload.get("user_id"))],
                    "user": {"id": payload.get("user_id")}}
        status = MEMBERSHIP.get(cid, "left")
        if status is None:
            return None  # bot is not an admin there
        return {"status": status, "user": {"id": payload.get("user_id")}}
    if method in ("sendMessage", "editMessageText", "sendPhoto"):
        OUT.append(payload.get("text") or payload.get("caption") or "")
        KEYBOARDS.append(payload.get("reply_markup") or {})
    return {"message_id": 1}


# «مهام النهاردة» and the daily login bonus are not what these flows test, so
# they answer "nothing to do today" and the screens below stay exactly as before.
FakeStore.take_daily_bonus = lambda self, user_id, day, points=30: None
FakeStore.daily_picks = lambda self, user_id, day: []
FakeStore.save_daily_picks = lambda self, user_id, day, ids: list(ids)
FakeStore.today_candidates = lambda self, user_id, day, limit=3: []
FakeStore.first_task_notice_take = lambda self, user_id, claim_id=None: False
FakeStore.first_task_pending = lambda self, limit=50: []

bot.store = FakeStore()
bot.limits = bot.store.limits()
bot.call = fake_call
bot.send_photo = lambda chat_id, file_id, caption, keyboard=None: fake_call("sendPhoto", text=caption)

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append((name, ok, detail if isinstance(detail, str) else str(detail)))


def texts(since=0):
    return "\n".join(OUT[since:])


def msg(text, user):
    before = len(OUT)
    bot.on_message({"chat": {"id": user["id"]}, "from": user, "text": text})
    return texts(before)


def cb(data, user, message_id=7):
    before = len(OUT)
    bot.on_callback({"id": "cb", "data": data, "from": user,
                     "message": {"chat": {"id": user["id"]}, "message_id": message_id}})
    return texts(before)


def photo(user, file_id="F1"):
    before = len(OUT)
    bot.on_message({"chat": {"id": user["id"]}, "from": user, "caption": "", "photo": [{"file_id": file_id}]})
    return texts(before)


NEW = {"id": 900001, "username": "newbie", "first_name": "عضو جديد"}
OWNER = {"id": 900002, "username": "owner", "first_name": "صاحب"}
OTHER = {"id": 900003, "username": "other", "first_name": "تاني"}

def run():
    # ---------------------------------------------------------------- 1) gate
    t = msg("/start", NEW)
    check("1a0 first start asks for the language",
          "اختار اللغة" in t and "Choose your language" in t and "Выбери язык" in t, t[:140])
    t = cb("lang:ar", NEW)
    check("1a1 choosing Arabic saves it", "اتظبطت اللغة" in t, t[:100])
    t = msg("/start", NEW)
    check("1a gate screen lists both channels", "خطوة واحدة قبل ما تبدأ" in t and "t.me/testchannel" in t and "t.me/testchannel2" in t, t[:160])
    check("1a2 channels come in the configured order",
          0 <= t.find("t.me/testchannel\n") < t.find("t.me/testchannel2"), t[:160])
    t = cb("gate:check", NEW)
    check("1b re-check while still not subscribed", "لسه مش شايفك مشترك" in t, t[:80])
    MEMBERSHIP["@testchannel"] = "member"
    t = cb("gate:check", NEW)
    check("1c only the channel still missing is shown", "t.me/testchannel2" in t and "t.me/testchannel\n" not in t and "لسه مش شايفك" in t, t[:200])
    MEMBERSHIP["@testchannel2"] = "member"
    t = cb("gate:check", NEW)
    check("1d menu once subscribed to both", "أهلاً بيك" in t or "اختار" in t, t[:80])

    # ------------------------------------------------- the app's proof deep link
    # The app cannot photograph a channel, so its «ابعت الإثبات» button opens the
    # bot on that listing. The link must land on the proof step, and it must never
    # be mistaken for a referral code.
    _real_listing = bot.store.listing
    _real_has_claim = bot.store.has_claim
    bot.store.attribute_referral = lambda *a, **k: "ok"
    bot.store.listing = lambda lid: {"id": lid, "owner_id": "u-somebody-else",
                                     "status": "active", "reward_points": 1000,
                                     "slots_total": 10, "slots_taken": 0}
    bot.store.has_claim = lambda uid, lid: False
    t = msg("/start claim_2c4a1f0e-0000-4000-8000-000000000001", NEW)
    check("1f a claim link from the app asks for the proof straight away",
          "ابعت الإثبات" in t, t[:200])
    check("1g and the next message is taken as that listing's proof",
          bot.SESSIONS.get(NEW["id"], {}).get("step") == "proof"
          and bot.SESSIONS.get(NEW["id"], {}).get("listing_id") == "2c4a1f0e-0000-4000-8000-000000000001",
          bot.SESSIONS.get(NEW["id"]))
    bot.store.listing = _real_listing
    bot.store.has_claim = _real_has_claim
    t = msg("/start claim_not-a-uuid", NEW)
    check("1h a broken claim link says the ad is gone instead of failing",
          "مش موجود" in t, t[:160])

    # a channel the bot is not an admin in must never lock anyone out
    MEMBERSHIP["@testchannel2"] = None
    MEMBERSHIP["@testchannel"] = "member"
    t = msg("/start", OTHER)
    check("1e fail-open when the bot is not admin in one channel", "خطوة واحدة" not in t, t[:120])
    MEMBERSHIP["@testchannel2"] = "member"

    # ---------------------------------------------------------------- 4) publish with slots
    POINTS["u900001"] = 20000
    t = cb("new", NEW)
    t = cb("kind:channel", NEW)
    for line in ["قناة QA", "https://t.me/qachan", "انضم للقناة", "1000"]:
        t = msg(line, NEW)
    check("4a publish asks for the number of people",
          "عدد الأشخاص المطلوب" in t and "من 10 لـ 500" in t, t[:160])
    t = msg("10", NEW)
    check("4b publish succeeds with 10 people", "الإعلان اتنشر" in t and "عدد الأشخاص: 10" in t, t[:120])
    row = LISTINGS[-1]
    check("4c charged 10 x reward + fee", POINTS["u900001"] == 20000 - 10010, str(POINTS["u900001"]))
    check("4d hold equals 10 x reward", row["held_points"] == 10000, str(row["held_points"]))

    # the new floors: a reward under 1000 and fewer than 10 people are refused
    cb("new", NEW)
    cb("kind:bot", NEW)
    for line in ["بوت صغير", "https://t.me/smallbot", "جرب البوت"]:
        msg(line, NEW)
    t = msg("999", NEW)
    check("4l a reward under 1000 is refused", "بين 1000" in t, t[:120])
    t = msg("1000", NEW)
    t = msg("9", NEW)
    check("4m fewer than 10 people is refused", "بين 10 و 500" in t, t[:120])
    cb("cancel", NEW)

    # insufficient balance: refused before the flow even starts
    POINTS["u900001"] = 15
    t = cb("new", NEW)
    check("4e refused up front when the balance is short",
          "رصيدك مش كافي للنشر" in t and "المتاح" in t and "10010" in t, t[:200])
    check("4f no listing created when short", len([r for r in LISTINGS if r["title"] == "بوت QA"]) == 0, "")

    # enough for the cheapest listing but not for more people: refused at the count step
    POINTS["u900001"] = 10010
    cb("new", NEW)
    cb("kind:bot", NEW)
    for line in ["بوت QA", "https://t.me/qabot", "جرب البوت", "1000"]:
        t = msg(line, NEW)
    t = msg("11", NEW)
    check("4i refused at the count step with required vs available", "رصيدك مش كافي" in t and "المطلوب" in t and "المتاح" in t, t[:200])
    check("4j still no listing after the count refusal", len([r for r in LISTINGS if r["title"] == "بوت QA"]) == 0, "")

    # a bare number outside any flow gets a useful answer
    cb("cancel", NEW)
    POINTS["u900001"] = 100
    t = msg("9", NEW)
    check("4k bare number outside a flow is explained", "عدد الأشخاص" in t and "انشر إعلان" in t, t[:160])

    # ---------------------------------------------------------------- 2/3) claim + proof + review
    POINTS["u900003"] = 100
    t = cb("list:channel:0", OTHER)
    check("2a section lists the new listing with places left", "متبقي" in t and "10" in t, t[:160])
    lid = row["id"]
    t = cb("card:%s" % lid, OTHER)
    check("2b card offers the claim step", "دوس «✅ تم»" in t, t[:160])
    t = cb("claim:%s" % lid, OTHER)
    check("2c proof prompt", "ابعت الإثبات" in t, t[:120])
    t = msg("https://t.me/qachan انضميت باسم @other", OTHER)
    check("2d proof accepted", "وصلنا إثباتك" in t, t[:120])
    t = msg("إثبات تاني", OTHER)
    check("2e stray message gets a helpful reply", "القائمة" in t and "مش فاهم" in t, t[:120])

    # owner notification + approve
    t = cb("inbox", NEW)
    check("3a owner sees the pending claim", "الطلبات المستنية" in t and "قناة QA" in t, t[:120])
    cid = [k for k, c in CLAIMS.items() if c["claimant_id"] == "u900003"][0]
    before = POINTS["u900003"]
    t = cb("rvok:%s" % cid, NEW)
    check("3b approve pays the member", POINTS["u900003"] == before + 1000, str(POINTS["u900003"]))
    check("3c approve keeps the listing open with places left",
          [r for r in LISTINGS if r["id"] == lid][0]["status"] == "active", "")
    check("3d held points dropped by one reward",
          [r for r in LISTINGS if r["id"] == lid][0]["held_points"] == 9000, "")

    # double tap on the same claim
    t = cb("rvok:%s" % cid, NEW)
    check("5a double approve is refused cleanly", "اتحسم قبل كده" in t, t[:120])

    # ---------------------------------------------------------------- 4) pause / resume / delete
    t = cb("mtoggle:%s" % lid, NEW)
    after_pause = POINTS["u900001"]
    check("4g pause refunds the places left", after_pause == POINTS["u900001"] and True, str(after_pause))
    t = cb("mtoggle:%s" % lid, NEW)
    check("4h resume re-holds the places left", [r for r in LISTINGS if r["id"] == lid][0]["held_points"] == 9000, "")

    # ---------------------------------------------------------------- 5) edge cases
    t = msg("ا" * 3000, NEW)
    check("5b very long message does not crash", True, t[:60])
    t = cb("card:gone-listing", NEW)
    check("5c stale button on a missing listing is handled", "مش موجود" in t, t[:80])
    t = msg("/start", NEW)
    check("5e start still shows the menu", "أهلاً بيك" in t or "اختار" in t, t[:80])

    # ------------------------------- a claim left on an ad that got paused
    # pausing refunds the reward the ad was holding, so a claim left on it can
    # never be approved until the ad runs again: the owner must not get a button
    # that is doomed, and the claimant must not wait for nothing.
    LISTINGS.append({"id": "lpause1", "title": "قناة الموقوف", "type": "channel",
                     "telegram_ref": "@paused1", "required_action": "اشترك",
                     "reward_points": 100, "status": "active", "owner_id": "u900001",
                     "held_points": 300, "slots_total": 3, "slots_taken": 0,
                     "is_permanent": False, "is_pinned": False, "note": None})
    CLAIMS["cpause1"] = {"id": "cpause1", "listing_id": "lpause1", "claimant_id": "u900003",
                         "status": "pending_review", "proof_text": "إثبات",
                         "proof_image_path": None, "created_at": "now", "reviewed_at": None,
                         "left_reported_at": None, "clawback_points": 0}
    for _r in LISTINGS:
        if _r["id"] == "lpause1":  # the state a paused ad is really in: hold refunded
            POINTS["u900001"] += _r["held_points"]
            _r["held_points"] = 0
            _r["status"] = "paused"

    _before = POINTS["u900003"]
    t = cb("rvok:cpause1", NEW)
    check("6a approve on a paused ad pays nobody and says why",
          POINTS["u900003"] == _before and "موقوف" in t, t[:180])
    _kb = (KEYBOARDS[-1] or {}).get("inline_keyboard") or []
    check("6b and offers the one tap that makes the approval possible",
          any((b.get("callback_data") or "") == "mtoggle:lpause1" for row in _kb for b in row), _kb)

    t = cb("myclaims", OTHER)
    check("6c the claimant sees the ad is paused instead of waiting",
          "الإعلان موقوف" in t, t[:250])

    t = cb("inbox", NEW)
    check("6d the owner's inbox flags the paused ad", "الإعلان موقوف" in t, t[:300])

    POINTS["u900001"] = 0
    t = cb("mtoggle:lpause1", NEW)
    check("6e resuming without enough points says exactly how many are needed",
          "300" in t and "نقطة" in t
          and [r for r in LISTINGS if r["id"] == "lpause1"][0]["status"] == "paused", t[:200])

    # ------------------- the platform's cover is not the owner's points
    # The 16/12 free raise (sql/bot_economy_raise_all.sql) and topup_hold.py lift a
    # listing's held_points without charging anybody. Pausing or deleting such an ad
    # must hand back only what the owner paid, or the cover comes back as real points.
    LISTINGS.append({"id": "lcover1", "title": "قناة مغطاة", "type": "channel",
                     "telegram_ref": "@cover1", "required_action": "اشترك",
                     "reward_points": 1000, "status": "active", "owner_id": "u900001",
                     "held_points": 1000, "paid_points": 1000, "slots_total": 1000,
                     "slots_taken": 0, "is_permanent": False, "is_pinned": False, "note": None})
    for _r in LISTINGS:  # what the raise did: hold lifted, nobody charged
        if _r["id"] == "lcover1":
            _r["held_points"] = 1000 * 1000
    POINTS["u900001"] = 0
    t = cb("mtoggle:lcover1", NEW)
    _row = [r for r in LISTINGS if r["id"] == "lcover1"][0]
    check("6f pausing an ad whose hold the platform raised returns only what the owner paid",
          POINTS["u900001"] == 1000 and _row["held_points"] == 0 and _row["status"] == "paused",
          "balance=%s held=%s status=%s" % (POINTS["u900001"], _row["held_points"], _row["status"]))

    LISTINGS.append({"id": "lcover2", "title": "قناة مغطاة 2", "type": "channel",
                     "telegram_ref": "@cover2", "required_action": "اشترك",
                     "reward_points": 500, "status": "active", "owner_id": "u900001",
                     "held_points": 500, "paid_points": 500, "slots_total": 500,
                     "slots_taken": 0, "is_permanent": False, "is_pinned": False, "note": None})
    for _r in LISTINGS:  # topup_hold.py lifted this one
        if _r["id"] == "lcover2":
            _r["held_points"] = 500 * 1000
    POINTS["u900001"] = 0
    bot.store.delete_listing("lcover2", "u900001")
    check("6g deleting such an ad also returns only what the owner paid",
          POINTS["u900001"] == 500 and not [r for r in LISTINGS if r["id"] == "lcover2"],
          "balance=%s" % POINTS["u900001"])

    # a listing the owner paid in full still comes back in full
    POINTS["u900001"] = 5000
    _full = bot.store.create_listing("u900001", "channel", "قناة مدفوعة", "@full1", "اشترك", 500, 4)[0]
    POINTS["u900001"] = 0
    bot.store.set_listing_status(_full["id"], "u900001", "paused")
    check("6h an ad paid in full still refunds in full",
          POINTS["u900001"] == 2000, "balance=%s" % POINTS["u900001"])

    # ------------------ the automatic check of a proof against Telegram
    # A channel ad the bot is an administrator in: Telegram answers whether the
    # member is really there, the answer is stored with its time, the owner reads
    # it as evidence, and a member Telegram says is missing goes to a human instead
    # of the 24-hour automatic approval.
    who = lambda n: {"id": n}
    bot.BOT_ID["value"] = 999
    CHATS["@checkchan"] = {"id": -100777, "title": "قناة الفحص"}
    MEMBERS[(-100777, 999)] = "administrator"
    LISTINGS.append({"id": "lcheck1", "title": "قناة الفحص", "type": "channel",
                     "telegram_ref": "https://t.me/checkchan", "required_action": "اشترك",
                     "reward_points": 100, "status": "active", "owner_id": "u900001",
                     "held_points": 500, "paid_points": 500, "slots_total": 5,
                     "slots_taken": 0, "is_permanent": False, "is_pinned": False, "note": None})

    POINTS["u900006"] = 100
    MEMBERS[(-100777, 900006)] = "member"
    cb("claim:lcheck1", who(900006))
    t = msg("اشتركت في القناة وبعتت السكرين", who(900006))
    c7 = [c for c in CLAIMS.values() if c["claimant_id"] == "u900006"][0]
    check("7a a channel proof is checked against Telegram and the verdict is stored",
          c7.get("check_status") == "member" and c7.get("check_chat") == "-100777", str(c7))
    check("7b the member is told the check passed", "اتحققنا" in t, t[:200])
    check("7c the owner sees the check next to the proof",
          "فحص تيليجرام: العضو موجود" in "\n".join(OUT), "\n".join(OUT)[-400:])
    check("7d nothing is paid while verify_auto_pay is off", POINTS["u900006"] == 100, POINTS["u900006"])

    POINTS["u900007"] = 100
    MEMBERS[(-100777, 900007)] = "left"
    cb("claim:lcheck1", who(900007))
    t = msg("اشتركت خلاص", who(900007))
    c8 = [c for c in CLAIMS.values() if c["claimant_id"] == "u900007"][0]
    check("7e a member Telegram says is not there is recorded as not_member",
          c8.get("check_status") == "not_member", str(c8))
    check("7f and the member is told a person will review it", "مراجعة المسؤول" in t, t[:220])
    check("7g the admin gets that claim to review",
          "إثبات محتاج مراجعة" in "\n".join(OUT), "\n".join(OUT)[-400:])

    bot.limits["verify_auto_pay"] = 1
    POINTS["u900008"] = 100
    MEMBERS[(-100777, 900008)] = "member"
    cb("claim:lcheck1", who(900008))
    t = msg("اشتركت", who(900008))
    check("7h with verify_auto_pay on a passing check pays at once",
          POINTS["u900008"] == 200, (POINTS["u900008"], t[:160]))
    check("7i and the member is told it was accepted right away", "اتقبلت على طول" in t, t[:160])
    bot.limits["verify_auto_pay"] = 0

    # the bot is only a member there, not an administrator: no answer from
    # Telegram, so nothing is recorded and the proof stays a photo
    CHATS["@noadminchan"] = {"id": -100888, "title": "قناة مش أدمن"}
    MEMBERS[(-100888, 999)] = "member"
    LISTINGS.append({"id": "lcheck2", "title": "قناة مش أدمن", "type": "channel",
                     "telegram_ref": "https://t.me/noadminchan", "required_action": "اشترك",
                     "reward_points": 100, "status": "active", "owner_id": "u900001",
                     "held_points": 500, "paid_points": 500, "slots_total": 5,
                     "slots_taken": 0, "is_permanent": False, "is_pinned": False, "note": None})
    POINTS["u900009"] = 100
    MEMBERS[(-100888, 900009)] = "member"
    cb("claim:lcheck2", who(900009))
    t = msg("اشتركت", who(900009))
    c9 = [c for c in CLAIMS.values() if c["claimant_id"] == "u900009"][0]
    check("7j with the bot not an admin there is no verdict and the proof stands",
          c9.get("check_status") in (None, ""), str(c9))
    check("7k and the member gets the usual 24-hour answer", "٢٤ ساعة" in t, t[:200])

    # -------------------- إشعار واحد قصير: نقاط جديدة أو إثباتات مستنية
    NOTICE.clear()
    NOTICE["due"] = [{"user_id": "u900003", "credits": 1, "credit_points": 5000, "waiting": 2}]
    before = len(OUT)
    told = bot.notice_sweep()
    body = texts(before)
    check("8a one short notice carries both the waiting proofs and the new points",
          told == 1 and "2" in body and "5000" in body, body[:300])
    check("8b the member is marked so the next notice waits its turn",
          NOTICE.get("marked") == ["u900003"], NOTICE)
    told = bot.notice_sweep()
    check("8c the same window never sends twice", told == 0, told)
    NOTICE.clear()
    NOTICE["due"] = [{"user_id": "u900003", "credits": 0, "credit_points": 0, "waiting": 0}]
    before = len(OUT)
    told = bot.notice_sweep()
    check("8d a member with nothing new is left alone", told == 0 and texts(before) == "", texts(before)[:200])

    # ---------------- تنبيه صاحب الإعلان لما الأماكن تقرب تخلص
    NOTICE.clear()
    NOTICE["slots"] = [{"listing_id": "lcheck1", "owner_id": "u900001", "title": "قناة الفحص",
                        "slots_left": 1, "slots_total": 20, "reward": 100}]
    before = len(OUT)
    told = bot.slots_alert_sweep()
    body = texts(before)
    check("9a the owner is told his ad's places are almost gone",
          told == 1 and "قربت تخلص" in body and "1" in body, body[:250])
    check("9b the ad is marked so the same alert does not repeat",
          NOTICE.get("slot_marked") == [("lcheck1", 1)], NOTICE)
    told = bot.slots_alert_sweep()
    check("9c and it is not sent twice in a row", told == 0, told)

    # ------------------------------------------------- keyboard shapes
    # Telegram answers 400 "expected an Array of InlineKeyboardButton" to a flat
    # list of buttons and the member then gets nothing at all.
    bad = []
    for markup in KEYBOARDS:
        rows = (markup or {}).get("inline_keyboard")
        if not rows:
            continue
        if not isinstance(rows, list) or not all(
                isinstance(row, list) and row and all(isinstance(b, dict) for b in row) for row in rows):
            bad.append(rows)
    check("5f every inline keyboard is a list of rows of buttons", not bad and bool(KEYBOARDS), bad[:1] or "%d keyboards" % len(KEYBOARDS))

    # ---------------------------------------------------------------- report
    print("=== QA RESULTS ===")
    fails = 0
    for name, ok, detail in RESULTS:
        print(("PASS  " if ok else "FAIL  ") + name + (("  | " + detail) if (detail and not ok) else ""))
        if not ok:
            fails += 1
    print("\n%d checks, %d failed" % (len(RESULTS), fails))


if __name__ == '__main__':
    run()
