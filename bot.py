"""Ehalaty Telegram bot — first working version.

Runs the same product as the website on the same Supabase project:
sections (channel / group / bot), listings, publishing with points,
balance, and the member's referral link.

Long polling only, so it runs on any small always-on host (Render, Railway,
Koyeb, a VPS). No webhook, no inbound port needed.
"""
import html
import logging
import os
import re
import time

import requests
from urllib.parse import quote

from store import Store, StoreError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ehalaty-bot")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
API = "https://api.telegram.org/bot%s/" % TOKEN
SITE = os.environ.get("SITE_URL", "https://easy-cash-exchange.surge.sh").rstrip("/")

def _make_store():
    """DATABASE_URL (direct Postgres) wins; otherwise the REST API with the service key."""
    if os.environ.get("DATABASE_URL"):
        from pg_store import PgStore
        return PgStore()
    return Store()


class _LazyStore:
    """Connect on first use, so importing the module never needs env vars."""
    _inner = None

    def __getattr__(self, name):
        if self._inner is None:
            self._inner = _make_store()
        return getattr(self._inner, name)


store = _LazyStore()
limits = {}
SESSIONS = {}

TYPE_LABEL = {"channel": "قناة", "group": "جروب", "bot": "بوت"}
TYPE_ICON = {"channel": "📣", "group": "👥", "bot": "🤖"}


# ---------------------------------------------------------------- telegram io
def call(method, **payload):
    for attempt in range(3):
        try:
            r = requests.post(API + method, json=payload, timeout=40)
            data = r.json()
            if data.get("ok"):
                return data.get("result")
            log.warning("%s failed: %s", method, data)
            if data.get("error_code") == 429:
                time.sleep(int((data.get("parameters") or {}).get("retry_after", 3)))
                continue
            return None
        except requests.RequestException as exc:
            log.warning("%s error: %s", method, exc)
            time.sleep(2)
    return None


def send(chat_id, text, keyboard=None, disable_preview=True):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": disable_preview,
    }
    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}
    return call("sendMessage", **payload)


def edit(chat_id, message_id, text, keyboard=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}
    return call("editMessageText", **payload)


def answer_cb(cb_id, text=None, alert=False):
    payload = {"callback_query_id": cb_id}
    if text:
        payload["text"] = text
        payload["show_alert"] = alert
    call("answerCallbackQuery", **payload)


# ---------------------------------------------------------------- keyboards
def main_menu():
    return [
        [{"text": "📣 قنوات", "callback_data": "list:channel"},
         {"text": "👥 جروبات", "callback_data": "list:group"},
         {"text": "🤖 بوتات", "callback_data": "list:bot"}],
        [{"text": "➕ انشر إعلان", "callback_data": "new"}],
        [{"text": "💰 رصيدي", "callback_data": "balance"},
         {"text": "🔗 لينك الإحالة", "callback_data": "invite"}],
        [{"text": "🌐 الموقع", "url": SITE}],
    ]


def back_row():
    return [{"text": "🏠 القائمة", "callback_data": "menu"}]


# ---------------------------------------------------------------- text blocks
def welcome(profile):
    pts = profile.get("points", 0)
    return (
        "أهلاً بيك في <b>إحالاتي</b> 🤝\n"
        "منصة تبادل إحالات: انشر إعلان قناتك أو جروبك أو بوتك، واعمل مهام الأعضاء التانيين واجمع نقاط.\n\n"
        "رصيدك: <b>%s</b> نقطة\n"
        "النشر بيكلف %s نقطة، والمكافأة بتتحجز من رصيدك.\n\n"
        "اختار من القايمة تحت 👇" % (pts, limits.get("publish_cost", 10))
    )


def listing_block(row, index):
    ref = row.get("telegram_ref") or ""
    short = ref.replace("https://t.me/", "").replace("http://t.me/", "").lstrip("@")
    return (
        "%s <b>%s</b> · %s نقطة\n"
        "<i>%s</i>\n"
        "المطلوب: %s\n"
        "اللينك: https://t.me/%s"
        % (TYPE_ICON.get(row.get("type"), "•"), html.escape(row.get("title") or ""),
           row.get("reward_points", 0), TYPE_LABEL.get(row.get("type"), ""),
           html.escape(row.get("required_action") or ""), short)
    )


def section_text(kind, rows, counts):
    label = TYPE_LABEL.get(kind, "")
    head = "%s <b>%s</b>\nعدد الإعلانات الشغالة: %s\n" % (TYPE_ICON.get(kind, "•"), label, counts.get(kind, 0))
    if not rows:
        return head + "\nمفيش إعلانات هنا لسه. تقدر تنشر إعلانك انت الأول 👇"
    body = "\n\n".join(listing_block(r, i) for i, r in enumerate(rows))
    return head + "\n" + body


def section_keyboard(kind, rows):
    kb = []
    for i, row in enumerate(rows):
        ref = (row.get("telegram_ref") or "").strip()
        url = ref if ref.startswith("http") else "https://t.me/" + ref.lstrip("@")
        kb.append([{"text": "▶️ %s" % (row.get("title") or "")[:40], "url": url}])
    kb.append([{"text": "➕ انشر إعلان", "callback_data": "new"}])
    kb.append([{"text": "🔙 الأقسام", "callback_data": "menu"}])
    return kb


# ---------------------------------------------------------------- flows
def get_profile(chat_id, tg_user):
    try:
        return store.ensure_user(tg_user["id"], tg_user.get("username"), tg_user.get("first_name"))
    except StoreError as exc:
        log.error("ensure_user failed: %s", exc)
        send(chat_id, "حصلت مشكلة في فتح حسابك. جرّب تاني بعد شوية.")
        return None


def show_menu(chat_id, tg_user, message_id=None):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    text = welcome(profile)
    if message_id:
        edit(chat_id, message_id, text, main_menu())
    else:
        send(chat_id, text, main_menu())


def show_section(chat_id, message_id, kind, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        rows = store.listings(kind=kind, exclude_owner=profile["id"], limit=8)
        counts = store.counts()
    except StoreError as exc:
        log.error("listings failed: %s", exc)
        edit(chat_id, message_id, "مش قادر أجيب الإعلانات دلوقتي. جرّب تاني.", [back_row()])
        return
    edit(chat_id, message_id, section_text(kind, rows, counts), section_keyboard(kind, rows))


def show_balance(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    fresh = store.profile(profile["id"]) or profile
    try:
        mine = store.my_listings(fresh["id"])
    except StoreError:
        mine = []
    active = [m for m in mine if m.get("status") == "active"]
    text = ("💰 <b>رصيدك: %s نقطة</b>\n\n"
            "إعلاناتك الشغالة: %s\n" % (fresh.get("points", 0), len(active)))
    if mine:
        text += "\n" + "\n".join(
            "%s %s · %s نقطة · %s" % (TYPE_ICON.get(m.get("type"), "•"), html.escape(m.get("title") or ""),
                                      m.get("reward_points", 0), m.get("status"))
            for m in mine[:8]
        )
    else:
        text += "\nمفيش إعلانات ليك لسه."
    edit(chat_id, message_id, text, [[{"text": "➕ انشر إعلان", "callback_data": "new"}], back_row()])


def invite_keyboard(link):
    share = "https://t.me/share/url?url=%s&text=%s" % (
        quote(link, safe=""), quote("انضم لبوت إحالاتي وسجّل من اللينك ده", safe=""))
    return [[{"text": "📤 شارك اللينك", "url": share}],
            [{"text": "🌐 افتح الموقع", "url": SITE}], back_row()]


def invite_text(profile):
    link = store.invite_link(profile.get("invite_code"))
    return ("🔗 <b>لينك الإحالة بتاعك</b>\n\n<code>%s</code>\n\n"
            "أي حد يفتح اللينك ده ويسجّل في البوت، تاخد <b>%s نقطة</b> على طول.\n"
            "بحد أقصى %s نقطة في اليوم، والحساب بيتحسب مرة واحدة بس."
            % (html.escape(link), limits.get("referral_bonus", 10), limits.get("referral_cap", 50)))


def show_invite(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    edit(chat_id, message_id, invite_text(profile), invite_keyboard(store.invite_link(profile.get("invite_code"))))


def handle_start(chat_id, tg_user, text):
    """`/start` and `/start <code>`: the payload is a referral code."""
    parts = text.split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""
    try:
        is_new = store.linked_profile(tg_user["id"]) is None
    except StoreError:
        is_new = False
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    if payload and is_new:
        code = re.sub(r"[^A-Za-z0-9]", "", payload)[:16].upper()
        try:
            status = store.attribute_referral(profile["id"], code)
        except StoreError as exc:
            log.error("attribute_referral failed: %s", exc)
            status = None
        if status == "ok":
            send(chat_id, "🎁 اتسجلت إحالتك، وأهلاً بيك في إحالاتي.")
    show_menu(chat_id, tg_user)


def start_new(chat_id, message_id):
    SESSIONS[chat_id] = {"step": "kind"}
    kb = [[{"text": "📣 قناة", "callback_data": "kind:channel"},
           {"text": "👥 جروب", "callback_data": "kind:group"},
           {"text": "🤖 بوت", "callback_data": "kind:bot"}], back_row()]
    edit(chat_id, message_id, "➕ <b>إعلان جديد</b>\n\nاختار نوع الإعلان:", kb)


def ask_title(chat_id, message_id, kind):
    SESSIONS[chat_id] = {"step": "title", "kind": kind}
    edit(chat_id, message_id,
         "✍️ اكتب <b>اسم الإعلان</b> (من 2 لـ 80 حرف):",
         [[{"text": "إلغاء", "callback_data": "cancel"}]])


def handle_text(chat_id, text, tg_user):
    session = SESSIONS.get(chat_id)
    if not session:
        send(chat_id, "اكتب /start عشان تبدأ.", [[{"text": "🏠 القائمة", "callback_data": "menu"}]])
        return
    step = session.get("step")
    text = text.strip()

    if step == "title":
        if len(text) < 2:
            send(chat_id, "الاسم قصير، اكتبه كامل.")
            return
        session.update(step="ref", title=text[:80])
        send(chat_id, "🔗 ابعت <b>لينك القناة/الجروب/البوت</b> أو اليوزر (@name):")
        return

    if step == "ref":
        if len(text) < 3:
            send(chat_id, "اللينك قصير، اكتبه كامل.")
            return
        session.update(step="action", ref=text[:200])
        send(chat_id, "📝 اكتب <b>المطلوب من العضو</b> (مثال: انضم للقناة واستنى الموافقة):")
        return

    if step == "action":
        if len(text) < 2:
            send(chat_id, "اكتب المطلوب من العضو.")
            return
        session.update(step="reward", action=text[:200])
        default_reward = 5
        send(chat_id, "💎 اكتب <b>مكافأة الإعلان</b> بالنقاط (مثال: %s).\n"
                      "النشر بيكلف %s نقطة والمكافأة بتتحجز من رصيدك."
                      % (default_reward, limits.get("publish_cost", 10)))
        return

    if step == "reward":
        try:
            reward = int(text)
        except ValueError:
            send(chat_id, "اكتب رقم صحيح، مثال: 5")
            return
        if reward < 0 or reward > 100000:
            send(chat_id, "الرقم لازم يكون بين 0 و 100000.")
            return
        create_listing(chat_id, tg_user, session, reward)
        return

    send(chat_id, "اكتب /start عشان تبدأ من الأول.")


def create_listing(chat_id, tg_user, session, reward):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        SESSIONS.pop(chat_id, None)
        return
    try:
        row = store.create_listing(profile["id"], session["kind"], session["title"],
                                   session["ref"], session["action"], reward)
    except StoreError as exc:
        msg = str(exc)
        if "not enough points" in msg:
            hint = "نقاطك مش كفاية للنشر. اعمل مهام عند أعضاء تانيين الأول."
        elif "listing limit reached" in msg:
            hint = "وصلت للحد الأقصى من الإعلانات الشغالة. وقّف إعلان أو امسحه من الموقع."
        elif "banned" in msg:
            hint = "حسابك موقوف، كلّم مسؤول الموقع."
        else:
            hint = "حصلت مشكلة ومقدرتش أنشر الإعلان. جرّب تاني."
        log.error("create_listing failed: %s", msg)
        send(chat_id, "⚠️ " + hint, [[{"text": "🏠 القائمة", "callback_data": "menu"}]])
        SESSIONS.pop(chat_id, None)
        return

    SESSIONS.pop(chat_id, None)
    fresh = store.profile(profile["id"]) or profile
    body = row[0] if isinstance(row, list) and row else row
    cost = limits.get("publish_cost", 10)
    text = ("✅ <b>الإعلان اتنشر</b>\n\n"
            "%s %s\nالمكافأة: %s نقطة\n\n"
            "اتخصم من رصيدك: %s نقطة (رسوم %s + مكافأة %s)\n"
            "رصيدك دلوقتي: <b>%s</b> نقطة"
            % (TYPE_ICON.get(session["kind"], "•"), html.escape(session["title"]),
               reward, cost + reward, cost, reward, fresh.get("points", 0)))
    send(chat_id, text, [[{"text": "💰 رصيدي", "callback_data": "balance"}], back_row()])


# ---------------------------------------------------------------- dispatch
def on_callback(cb):
    cb_id = cb["id"]
    data = cb.get("data") or ""
    msg = cb.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    message_id = msg.get("message_id")
    tg_user = cb.get("from") or {}
    if not chat_id:
        answer_cb(cb_id)
        return

    if data == "menu":
        answer_cb(cb_id)
        show_menu(chat_id, tg_user, message_id)
        return
    if data.startswith("list:"):
        answer_cb(cb_id)
        show_section(chat_id, message_id, data.split(":", 1)[1], tg_user)
        return
    if data == "balance":
        answer_cb(cb_id)
        show_balance(chat_id, message_id, tg_user)
        return
    if data == "invite":
        answer_cb(cb_id)
        show_invite(chat_id, message_id, tg_user)
        return
    if data == "new":
        answer_cb(cb_id)
        start_new(chat_id, message_id)
        return
    if data.startswith("kind:"):
        answer_cb(cb_id)
        ask_title(chat_id, message_id, data.split(":", 1)[1])
        return
    if data == "cancel":
        answer_cb(cb_id, "اتلغى.")
        SESSIONS.pop(chat_id, None)
        show_menu(chat_id, tg_user, message_id)
        return
    answer_cb(cb_id)


def on_message(message):
    chat_id = (message.get("chat") or {}).get("id")
    tg_user = message.get("from") or {}
    text = (message.get("text") or "").strip()
    if not chat_id or not text:
        return
    if text.startswith("/start"):
        SESSIONS.pop(chat_id, None)
        handle_start(chat_id, tg_user, text)
        return
    if text.startswith("/help"):
        send(chat_id, "الأوامر: /start للقائمة، /balance للرصيد، /invite للينك الإحالة.")
        return
    if text.startswith("/balance"):
        profile = get_profile(chat_id, tg_user)
        if profile:
            fresh = store.profile(profile["id"]) or profile
            send(chat_id, "💰 رصيدك: <b>%s</b> نقطة" % fresh.get("points", 0), main_menu())
        return
    if text.startswith("/invite"):
        profile = get_profile(chat_id, tg_user)
        if profile:
            link = store.invite_link(profile.get("invite_code"))
            send(chat_id, invite_text(profile), invite_keyboard(link))
        return
    handle_text(chat_id, text, tg_user)


def main():
    if not TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing")
    run_minutes = float(os.environ.get("RUN_MINUTES") or 0)
    deadline = time.time() + run_minutes * 60 if run_minutes else None
    global limits
    limits = store.limits()
    me = call("getMe") or {}
    log.info("bot started as @%s", me.get("username"))
    offset = None
    while True:
        if deadline and time.time() >= deadline:
            log.info("run window finished, exiting so the next scheduled run takes over")
            return
        try:
            updates = call("getUpdates", offset=offset, timeout=25, allowed_updates=["message", "callback_query"]) or []
        except Exception as exc:  # keep the loop alive whatever happens
            log.exception("getUpdates failed: %s", exc)
            time.sleep(3)
            continue
        for upd in updates:
            offset = upd["update_id"] + 1
            try:
                if "message" in upd:
                    on_message(upd["message"])
                elif "callback_query" in upd:
                    on_callback(upd["callback_query"])
            except Exception:
                log.exception("handler failed")


if __name__ == "__main__":
    main()
