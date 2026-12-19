"""Offline checks for the promo-order notifications: a fake store, no database."""
import sys
sys.path.insert(0, '/downloads/work/bot')
import bot
from i18n import set_lang

SENT, EDITED = [], []


class FakeStore:
    def __init__(self):
        self.orders = {}
        self.tg = {1: 999, 2: 777}          # profile 1 -> admin telegram
        self.lang = {1: "ar", 2: "en"}
        self.admin_ids = [2087148835]

    def admin_telegram_ids(self):
        return self.admin_ids

    def promo_orders_to_notify(self):
        out = []
        for o in self.orders.values():
            if o["status"] == "pending" and not o.get("admin_notified_at"):
                out.append(dict(o))
            elif o["status"] in ("approved", "rejected", "paid") and not o.get("customer_notified_at"):
                out.append(dict(o))
        return out

    def mark_promo_notified(self, oid, side):
        self.orders[oid][side + "_notified_at"] = "now"

    def promo_order(self, oid):
        o = self.orders.get(oid)
        return dict(o) if o else None

    def set_promo_order_status(self, oid, status, reason=None):
        o = self.orders[oid]
        o["status"] = status
        o["reject_reason"] = reason
        return dict(o)

    def promo_payment_info(self):
        return {"network": "BEP20", "wallet": "0x322fe31448096d1428250e0d8e62646ab53b140d",
                "note": "بعد التحويل ابعت صورة التحويل (TxID) وهنأكد الطلب يدويًا."}

    def telegram_id_for(self, uid):
        return self.tg.get(uid)

    def linked_profile(self, tg_id):
        return None

    def profile(self, uid):
        return {"id": uid, "language": self.lang.get(uid, "ar")}


def fake_send(chat_id, text, keyboard=None, disable_preview=True):
    SENT.append({"chat": chat_id, "text": bot.localise(text), "kb": keyboard})
    return {"ok": True, "result": {"message_id": len(SENT)}}


def fake_edit(chat_id, message_id, text, keyboard=None):
    EDITED.append({"chat": chat_id, "mid": message_id, "text": text, "kb": keyboard})
    return {"ok": True}


bot.store = FakeStore()
bot.send = fake_send
bot.edit = fake_edit
bot.call = lambda *a, **k: {"ok": True}

def order(oid, status="pending", uid=1):
    bot.store.orders[oid] = {"id": oid, "user_id": uid, "channel_name": "قناة تجريبية",
                             "channel_link": "https://t.me/fixture", "package_size": 500,
                             "price_usd": 20, "contact": "@fixture", "status": status,
                             "reject_reason": None, "admin_notified_at": None,
                             "customer_notified_at": None}

def cb(action, oid, tg=2087148835):
    return {"id": "cb1", "data": "promo:%s:%s" % (action, oid),
            "message": {"chat": {"id": tg}, "message_id": 7}, "from": {"id": tg}}

ok = 0
def check(name, cond, extra=""):
    global ok
    print(("PASS " if cond else "FAIL ") + name + (("  <- " + str(extra)) if not cond and extra else ""))
    if cond: ok += 1

# 1. new order reaches the admin with the two buttons
SENT.clear(); order("o1")
a, c = bot.promo_sweep()
check("admin told about a new order", a == 1 and c == 0, (a, c))
check("admin message goes to the admin telegram", SENT and SENT[0]["chat"] == 2087148835)
kb = SENT[0]["kb"] if SENT else None
check("approve/reject buttons", kb and kb[0][0]["callback_data"] == "promo:ok:o1"
      and kb[0][1]["callback_data"] == "promo:noreason:o1", kb)
check("order summary in the admin message", "500" in SENT[0]["text"] and "20" in SENT[0]["text"])

# 2. approve -> customer gets the wallet, the network and the warning
SENT.clear(); EDITED.clear()
bot.promo_decide(cb("ok", "o1"), ["promo", "ok", "o1"], 2087148835, 7, {"id": 2087148835})
check("order is approved", bot.store.orders["o1"]["status"] == "approved")
check("admin card is edited", EDITED and "approved" not in EDITED[0]["text"] and "اتوافق" in EDITED[0]["text"], EDITED[:1])
cust = [m for m in SENT if m["chat"] == 999]
check("customer told it was approved", bool(cust) and "اتوافق" in cust[0]["text"], SENT)
body = cust[0]["text"] if cust else ""
check("payment network shown", "BEP20" in body)
check("wallet shown", "0x322fe31448096d1428250e0d8e62646ab53b140d" in body)
check("BEP20 warning shown", "أي شبكة تانية الفلوس بتضيع" in body)

# 3. a second approve click does nothing
SENT.clear()
bot.promo_decide(cb("ok", "o1"), ["promo", "ok", "o1"], 2087148835, 7, {"id": 2087148835})
check("double approve is refused", not [m for m in SENT if m["chat"] == 999])

# 4. paid -> customer told
SENT.clear(); order("o2", status="approved")
bot.promo_decide(cb("paid", "o2"), ["promo", "paid", "o2"], 2087148835, 9, {"id": 2087148835})
check("paid recorded", bot.store.orders["o2"]["status"] == "paid")
check("customer told payment is confirmed", any("اتأكد دفعك" in m["text"] for m in SENT if m["chat"] == 999), SENT)

# 5. reject -> customer told with the reason
SENT.clear(); order("o3")
bot.promo_decide(cb("no", "o3"), ["promo", "no", "o3"], 2087148835, 11, {"id": 2087148835})
check("rejected recorded", bot.store.orders["o3"]["status"] == "rejected")
check("customer told it was rejected", any("اترفض" in m["text"] for m in SENT if m["chat"] == 999), SENT)
check("reject reason stored", bot.store.orders["o3"]["reject_reason"] == "مرفوض من الإدارة")

# 5b. the reject button offers ready-made reasons instead of typing
SENT.clear(); EDITED.clear(); order("o7")
bot.promo_decide(cb("noreason", "o7"), ["promo", "noreason", "o7"], 2087148835, 21, {"id": 2087148835})
kb = EDITED[0]["kb"] if EDITED else None
codes = [row[0]["callback_data"] for row in (kb or [])]
check("reject opens the reason menu", "promo:rx:o7:photo" in codes and "promo:rx:o7:join" in codes
      and "promo:rx:o7:dup" in codes and "promo:rx:o7:missing" in codes, codes)
check("the reason menu offers a typed reason and a way back",
      "promo:rxt:o7" in codes and "promo:back:o7" in codes, codes)
check("nothing is rejected before a reason is picked", bot.store.orders["o7"]["status"] == "pending")

# 5c. picking a reason stores it and tells the customer
SENT.clear()
bot.promo_decide(cb("rx", "o7"), ["promo", "rx", "o7", "photo"], 2087148835, 21, {"id": 2087148835})
check("picked reason is stored", bot.store.orders["o7"]["reject_reason"] == "الصورة/الإثبات مش واضح",
      bot.store.orders["o7"]["reject_reason"])
cust = [m["text"] for m in SENT if m["chat"] == 999]
check("customer is told the reason", bool(cust) and "الصورة/الإثبات مش واضح" in cust[0], cust)

# 5d. a typed reason goes through the same door
SENT.clear(); order("o8")
bot.promo_decide(cb("rxt", "o8"), ["promo", "rxt", "o8"], 2087148835, 23, {"id": 2087148835})
check("typing a reason is asked for", bot.SESSIONS.get(2087148835, {}).get("step") == "promo_reason",
      bot.SESSIONS.get(2087148835))
bot.on_message({"chat": {"id": 2087148835, "type": "private"}, "from": {"id": 2087148835},
                "text": "اللينك مش شغال"})
check("typed reason is stored", bot.store.orders["o8"]["reject_reason"] == "اللينك مش شغال",
      bot.store.orders["o8"])
check("typed reason clears the waiting state", not bot.SESSIONS.get(2087148835))

# 6. someone who is not an admin cannot decide
SENT.clear(); order("o4")
bot.promo_decide(cb("ok", "o4", tg=555), ["promo", "ok", "o4"], 555, 13, {"id": 555})
check("non-admin is refused", bot.store.orders["o4"]["status"] == "pending")

# 7. an English customer gets English
SENT.clear(); order("o5", uid=2); bot.store.tg[2] = 777
bot.promo_sweep()
SENT.clear()
bot.promo_decide(cb("ok", "o5"), ["promo", "ok", "o5"], 2087148835, 15, {"id": 2087148835})
en = [m["text"] for m in SENT if m["chat"] == 777]
check("english customer gets english", bool(en) and "approved" in en[0].lower(), en)

# 8. a customer with no Telegram link is not retried forever
SENT.clear(); order("o6", uid=99)
bot.promo_sweep()
bot.promo_decide(cb("ok", "o6"), ["promo", "ok", "o6"], 2087148835, 17, {"id": 2087148835})
check("unlinked customer marked, no crash", bot.store.orders["o6"]["customer_notified_at"] == "now")

print("\n%d checks passed" % ok)
sys.exit(0 if ok == 16 else 1)
