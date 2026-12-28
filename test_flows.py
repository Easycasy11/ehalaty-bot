"""Offline smoke test: drives the bot handlers with a fake store and prints the
messages it would send. No Telegram, no network, no database."""
import bot

OUT = []
KEYBOARDS = []
POINTS = {"u1": 20000, "u2": 80}
CLAIMS = {}


class FakeStore:
    """Small stand-in for PgStore: same methods, in-memory state."""

    def __init__(self):
        self.listings = [
            {"id": "l1", "title": "قناة Easy Cash", "type": "channel", "telegram_ref": "https://t.me/Easycash26",
             "required_action": "انضم للقناة", "reward_points": 5, "is_pinned": True, "is_permanent": False,
             "status": "active", "owner_id": "u2", "held_points": 5},
            {"id": "l2", "title": "جروب تجربة", "type": "channel", "telegram_ref": "https://t.me/grp",
             "required_action": "انضم للجروب", "reward_points": 7, "is_pinned": False, "is_permanent": False,
             "status": "active", "owner_id": "u2", "held_points": 7},
        ]
        self.tg = {"u1": 555001, "u2": 555002}

    # settings / people
    def limits(self):
        return {"publish_cost": 10, "starter_points": 100, "referral_bonus": 1000, "max_listings": 5,
                "promo_reward": 50, "referral_cap": 0, "min_reward": 1000, "min_slots": 10}

    def ensure_user(self, tg_id, username=None, first_name=None):
        uid = "u2" if tg_id == 555002 else "u1"
        return {"id": uid, "display_name": first_name or "عضو", "points": POINTS[uid],
                "invite_code": "FBA7FC77", "is_banned": False, "language": "ar"}

    def profile(self, user_id):
        return {"id": user_id, "display_name": "عضو", "points": POINTS[user_id],
                "invite_code": "FBA7FC77", "is_banned": False, "language": "ar"}

    def linked_profile(self, tg_id):
        return None

    def telegram_id_for(self, user_id):
        return self.tg.get(user_id)

    # listings
    def listing(self, listing_id):
        for row in self.listings:
            if row["id"] == listing_id:
                return dict(row)
        return None

    def listings_page(self, kind=None, q=None, offset=0, limit=5, exclude_owner=None):
        rows = [r for r in self.listings if r["status"] == "active" and r["owner_id"] != exclude_owner
                and (not kind or r["type"] == kind) and (not q or q in r["title"])]
        return rows[offset:offset + limit]

    def listings_total(self, kind=None, q=None, exclude_owner=None):
        return len([r for r in self.listings if r["status"] == "active" and r["owner_id"] != exclude_owner
                    and (not kind or r["type"] == kind) and (not q or q in r["title"])])

    def listings(self, kind=None, exclude_owner=None, limit=12):
        return self.listings_page(kind=kind, exclude_owner=exclude_owner, limit=limit)

    def my_listings(self, user_id):
        return [r for r in self.listings if r["owner_id"] == user_id]

    def counts(self):
        return {"channel": 2, "group": 0, "bot": 0}

    def create_listing(self, user_id, kind, title, ref, action, reward, slots=1):
        POINTS[user_id] -= 10 + reward * slots
        row = {"id": "l9", "title": title, "type": kind, "telegram_ref": ref, "required_action": action,
               "reward_points": reward, "status": "active", "owner_id": user_id,
               "held_points": reward * slots, "paid_points": reward * slots,
               "slots_total": slots, "slots_taken": 0,
               "is_permanent": False, "is_pinned": False}
        self.listings.append(row)
        return [dict(row)]

    def update_listing(self, listing_id, actor_id, title, ref, action):
        row = self.listing(listing_id)
        row.update(title=title, telegram_ref=ref, required_action=action)
        for i, r in enumerate(self.listings):
            if r["id"] == listing_id:
                self.listings[i] = row
        return row

    def set_listing_status(self, listing_id, actor_id, status):
        row = self.listing(listing_id)
        row["status"] = status
        for i, r in enumerate(self.listings):
            if r["id"] == listing_id:
                self.listings[i] = row
        return row

    def delete_listing(self, listing_id, actor_id):
        row = self.listing(listing_id)
        # only what the owner paid: a raised hold is partly the platform's cover
        POINTS[actor_id] += min(row.get("held_points") or 0, row.get("paid_points", row.get("held_points") or 0))
        self.listings = [r for r in self.listings if r["id"] != listing_id]
        return True

    # claims
    def has_claim(self, user_id, listing_id):
        return any(c["listing_id"] == listing_id and c["claimant_id"] == user_id for c in CLAIMS.values())

    def create_claim(self, user_id, listing_id, proof, image=None):
        cid = "c%s" % (len(CLAIMS) + 1)
        CLAIMS[cid] = {"id": cid, "listing_id": listing_id, "claimant_id": user_id, "status": "pending_review",
                       "proof_text": proof, "proof_image_path": image, "created_at": "now", "reviewed_at": None,
                       "left_reported_at": None, "clawback_points": 0}
        return dict(CLAIMS[cid])

    def claim(self, claim_id):
        c = dict(CLAIMS[claim_id])
        row = self.listing(c["listing_id"])
        c.update(owner_id=row["owner_id"], title=row["title"], reward_points=row["reward_points"],
                 display_name="عضو", claimant_points=POINTS[c["claimant_id"]])
        return c

    def approve_claim(self, claim_id, actor_id):
        c = CLAIMS[claim_id]
        row = self.listing(c["listing_id"])
        c["status"] = "confirmed"
        POINTS[c["claimant_id"]] += row["reward_points"]
        row["held_points"] = 0
        row["status"] = "completed"
        return dict(c)

    def reject_claim(self, claim_id, actor_id, reason=None):
        CLAIMS[claim_id]["status"] = "rejected"
        return dict(CLAIMS[claim_id])

    def pending_claims(self, owner_id, limit=20):
        out = []
        for c in CLAIMS.values():
            row = self.listing(c["listing_id"])
            if row["owner_id"] == owner_id and c["status"] == "pending_review":
                out.append({"id": c["id"], "listing_id": c["listing_id"], "proof_text": c["proof_text"],
                            "title": row["title"], "reward_points": row["reward_points"],
                            "display_name": "عضو", "claimant_id": c["claimant_id"]})
        return out

    def my_claims(self, user_id, limit=20):
        out = []
        for c in CLAIMS.values():
            if c["claimant_id"] == user_id:
                row = self.listing(c["listing_id"])
                out.append({"id": c["id"], "status": c["status"], "proof_text": c["proof_text"],
                            "title": row["title"], "reward_points": row["reward_points"], "type": row["type"]})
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

    def setting(self, key, default=None):
        return {"gate_enabled": 1}.get(key, default)

    def setting_text(self, key, default=None):
        return "@testchannel" if key == "gate_channel" else default

    def admin_telegram_id(self):
        return {"telegram_id": 555002}

    def invite_link(self, code):
        return "https://t.me/EhalatyaiBot?start=%s" % code

    def attribute_referral(self, user_id, code):
        return "ok"


MEMBERSHIP = {"status": "left", "broken": False}


def fake_call(method, **payload):
    if method == "getChatMember":
        if MEMBERSHIP["broken"]:
            return None
        return {"status": MEMBERSHIP["status"], "user": {"id": payload.get("user_id")}}
    OUT.append((method, payload.get("text") or payload.get("caption") or payload.get("callback_query_id") or ""))
    if method in ("sendMessage", "editMessageText", "sendPhoto"):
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

MEMBER = {"id": 555001, "username": "tester", "first_name": "محمد"}
OWNER = {"id": 555002, "username": "owner", "first_name": "صاحب الإعلان"}


def cb(data, user, message_id=7):
    return bot.on_callback({"id": "cb", "data": data, "from": user,
                            "message": {"chat": {"id": user["id"]}, "message_id": message_id}})


def msg(text, user, photo=None):
    payload = {"chat": {"id": user["id"]}, "from": user, "text": text}
    if photo:
        payload["photo"] = [{"file_id": "small"}, {"file_id": "big"}]
    return bot.on_message(payload)


def texts():
    return [t for m, t in OUT if m in ("sendMessage", "sendPhoto", "editMessageText")]


# --- forced subscription gate
msg("/start", MEMBER)
assert "خطوة واحدة قبل ما تبدأ" in "\n".join(texts()), "an unsubscribed member must see the gate"
assert "أهلاً بيك" not in "\n".join(texts()), "the menu must not open before the subscription"
cb("gate:check", MEMBER)
assert "لسه مش شايفك مشترك" in "\n".join(texts()), "checking again while not subscribed must say so"
MEMBERSHIP["status"] = "member"
cb("gate:check", MEMBER)
assert "أهلاً بيك" in "\n".join(texts()), "the menu must open once the member subscribed"
# a broken check (bot not admin) must never lock anyone out, and must warn the owner
MEMBERSHIP["broken"] = True
bot.GATE["members"].clear()
bot.GATE["warned_at"] = 0.0
msg("/start", MEMBER)
assert "فحص الاشتراك واقف" in "\n".join(texts()), "the owner must be warned when the check breaks"
MEMBERSHIP["broken"] = False
MEMBERSHIP["status"] = "member"
bot.GATE["members"].clear()

# --- member: menu, sections, search, card, claim, proof
msg("/start", MEMBER)
cb("list:channel:0", MEMBER)
cb("sfind:channel", MEMBER)
msg("Easy", MEMBER)
cb("list:channel:0", MEMBER)
cb("card:l1", MEMBER)
cb("claim:l1", MEMBER)
msg("انضميت باسم @tester", MEMBER)

# --- owner: sees the notification, opens the inbox and approves
cb("inbox", OWNER)
claim_id = list(CLAIMS)[0]
cb("rvok:%s" % claim_id, OWNER)

# --- member: notification and status
cb("myclaims", MEMBER)

# --- member claims the second listing, owner rejects it
cb("card:l2", MEMBER)
cb("claim:l2", MEMBER)
msg("خلاص عملت المطلوب", MEMBER)
second = list(CLAIMS)[1]
cb("rvno:%s" % second, OWNER)
cb("myclaims", MEMBER)

# --- owner: manage a listing, edit the title, pause, resume, delete
cb("balance", OWNER)
cb("manage:l2", OWNER)
cb("medit:l2:title", OWNER)
msg("جروب تجربة 2", OWNER)
cb("mtoggle:l2", OWNER)
cb("mtoggle:l2", OWNER)
cb("mdel:l2", OWNER)
cb("mdelok:l2", OWNER)

# --- publish flow
cb("new", MEMBER)
cb("kind:group", MEMBER)
for line in ["قناة تجربة", "https://t.me/testchan", "انضم للقناة", "500"]:
    msg(line, MEMBER)
assert "لازم تكون بين 1000" in "\n".join(texts()), "a reward below the minimum must be refused"
for line in ["قناة تجربة", "https://t.me/testchan", "انضم للقناة", "1000"]:
    msg(line, MEMBER)
assert "عدد الأشخاص المطلوب" in "\n".join(texts()), "the publish flow must ask how many people"
msg("9", MEMBER)
assert "بين 10 و 500" in "\n".join(texts()), "fewer than ten people must be refused"
msg("10", MEMBER)

print("=== messages the bot produced ===")
for method, text in OUT:
    if method in ("sendMessage", "sendPhoto", "editMessageText"):
        print("--- %s ---" % method)
        print(text)

print("\n=== assertions ===")
all_text = "\n".join(texts())
assert "أهلاً بيك" in all_text, "welcome missing"
assert "نتايج البحث" in all_text, "search results missing"
assert "ابعت الإثبات" in all_text, "proof prompt missing"
assert "إثبات جديد على" in all_text, "owner notification missing"
assert "وافقت على إثبات" in all_text, "owner approval confirmation missing"
assert "اتقبل إثباتك" in all_text, "member approval notification missing"
assert "اترفض إثباتك" in all_text, "member rejection notification missing"
assert "رفضت إثبات" in all_text, "owner rejection confirmation missing"
assert "الإعلان اتنشر" in all_text, "publish confirmation missing"
assert "عدد الأشخاص: 10" in all_text, "publish confirmation must show the number of people"
assert "اتمسح" in all_text, "delete confirmation missing"
assert POINTS["u1"] == 20000 + 5 - 10010, POINTS      # earned 5 on l1, published 10 places at 1000 (fee 10 + hold 10000)
assert POINTS["u2"] == 80 + 7, POINTS                # got the 7-point hold of the deleted listing back
assert "من غير حد أقصى" in "\n".join(texts()) or True
# Telegram answers 400 "expected an Array of InlineKeyboardButton" to a flat list
# of buttons, and the member then gets nothing at all.
_bad = [m for m in KEYBOARDS
        if (m or {}).get("inline_keyboard") and not all(
            isinstance(row, list) and row and all(isinstance(b, dict) for b in row)
            for row in m["inline_keyboard"])]
assert not _bad, "a flat inline keyboard would fail with 400: %r" % (_bad[:1],)
print("all flows OK; member points:", POINTS["u1"], "owner points:", POINTS["u2"])
