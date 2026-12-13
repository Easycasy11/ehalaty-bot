"""Offline smoke test: drives the bot handlers with a fake store and prints
the messages it would send. No Telegram, no network."""
import types, json
import bot

OUT = []

class FakeStore:
    def __init__(self):
        self.points = {"u1": 100}
        self.created = []
    def limits(self):
        return {"publish_cost": 10, "starter_points": 100, "referral_bonus": 10, "max_listings": 5, "promo_reward": 50}
    def ensure_user(self, tg_id, username=None, first_name=None):
        return {"id": "u1", "display_name": first_name or "عضو", "points": self.points["u1"], "invite_code": "FBA7FC77", "is_banned": False}
    def profile(self, user_id):
        return {"id": "u1", "display_name": "عضو", "points": self.points["u1"], "invite_code": "FBA7FC77", "is_banned": False}
    def listings(self, kind=None, exclude_owner=None, limit=12):
        return [{"id": "l1", "title": "قناة Easy Cash", "type": kind or "channel", "telegram_ref": "https://t.me/Easycash26",
                 "required_action": "انضم للقناة", "reward_points": 5, "is_pinned": True}]
    def counts(self):
        return {"channel": 2, "group": 1, "bot": 10}
    def my_listings(self, user_id):
        return self.created
    def invite_link(self, code):
        return "https://easy-cash-exchange.surge.sh/?ref=%s" % code
    def create_listing(self, user_id, kind, title, ref, action, reward):
        cost = 15
        self.points["u1"] -= cost
        self.created.append({"id": "l9", "title": title, "type": kind, "reward_points": reward, "status": "active", "held_points": reward})
        return [{"id": "l9", "title": title, "type": kind, "reward_points": reward}]

def fake_call(method, **payload):
    OUT.append((method, payload.get("text") or payload.get("callback_query_id") or ""))
    return {"message_id": 1}

bot.store = FakeStore()
bot.limits = bot.store.limits()
bot.call = fake_call

user = {"id": 555001, "username": "tester", "first_name": "محمد"}
bot.on_message({"chat": {"id": 1}, "from": user, "text": "/start"})
bot.on_callback({"id": "cb1", "data": "list:bot", "from": user, "message": {"chat": {"id": 1}, "message_id": 7}})
bot.on_callback({"id": "cb2", "data": "balance", "from": user, "message": {"chat": {"id": 1}, "message_id": 7}})
bot.on_callback({"id": "cb3", "data": "invite", "from": user, "message": {"chat": {"id": 1}, "message_id": 7}})
bot.on_callback({"id": "cb4", "data": "new", "from": user, "message": {"chat": {"id": 1}, "message_id": 7}})
bot.on_callback({"id": "cb5", "data": "kind:group", "from": user, "message": {"chat": {"id": 1}, "message_id": 7}})
for line in ["قناة تجربة", "https://t.me/testchan", "انضم للقناة", "5"]:
    bot.on_message({"chat": {"id": 1}, "from": user, "text": line})

print("=== messages the bot produced ===")
for method, text in OUT:
    if method == "sendMessage":
        print("--- sendMessage ---")
        print(text)

print("\n=== assertions ===")
texts = [t for m, t in OUT if m == "sendMessage"]
assert any("أهلاً بيك" in t for t in texts), "welcome missing"
assert any("الإعلان اتنشر" in t for t in texts), "publish confirmation missing"
assert bot.store.points["u1"] == 85, bot.store.points
print("welcome, section, balance, invite, publish flow OK; balance 100 ->", bot.store.points["u1"])
