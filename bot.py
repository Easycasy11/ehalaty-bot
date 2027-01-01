"""Ehalaty Telegram bot.

Runs the same product as the website on the same Supabase project: sections
(channel / group / bot), listings, publishing with points, the reward loop
(member sends proof, owner approves or rejects, points move in the site's own
ledger), managing your own listings, search, balance and the referral link.

Long polling only, so it runs on any small always-on host, or from a scheduled
CI runner (see worker.py).
"""
import ast
import datetime
import html
import logging
import os
import re
import time
import uuid

import requests
from urllib.parse import quote

from store import Store, StoreError
from i18n import (tr, set_lang, current_lang, localise, ru_form, Labels, LANG_LABEL,
                  LANGS, DEFAULT_LANG)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ehalaty-bot")

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()


def api_base(token, test_env=False):
    """The Bot API root. Telegram's test environment lives under /test/.

    A token from @BotFather inside the test environment only answers there, and
    a production token is unknown there, so the two can never be mixed up."""
    return "https://api.telegram.org/bot%s%s/" % (token, "/test" if test_env else "")


API = api_base(TOKEN, os.environ.get("TELEGRAM_TEST", "") not in ("", "0", "false", "no"))
SITE = os.environ.get("SITE_URL", "https://easy-cash-exchange.surge.sh").rstrip("/")
PAGE = 5
MAX_SLOTS = 500  # matches the listings_slots_check constraint in the database (1..500)
MIN_SLOTS_FALLBACK = 10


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

TYPE_LABEL = Labels({"channel": "قناة", "group": "جروب", "bot": "بوت"})
TYPE_ICON = {"channel": "📣", "group": "👥", "bot": "🤖"}
STATUS_LABEL = Labels({"active": "شغال", "paused": "موقوف", "completed": "خلص"})
CLAIM_LABEL = Labels({"pending_review": "مستني صاحب الإعلان (٢٤ ساعة)",
                      "confirmed": "اتقبل ✅", "rejected": "اترفض ❌"})
PENDING_CLAIM_TEXT = ("عندك طلب مستني على الإعلان ده — راجعه الأول، وبعدها تقدر تحذف/توقف.")


def auto_note():
    """The 24h review notice, in the language of whoever is reading it."""
    return tr("⏰ صاحب الإعلان عنده ٢٤ ساعة يراجع، وبعدها بيتوافق تلقائي.")


# ---------------------------------------------------------------- telegram io
LAST_ERROR = {"value": None}


NOTIFY_OFF_CACHE = set()   # Telegram ids this process already marked
SEND_METHODS = ("sendMessage", "sendPhoto", "editMessageText", "editMessageCaption")


def note_blocked(method, payload, description):
    """A 403 "bot was blocked by the user" means that member cannot be reached.

    The bot has no way to tell him anything until he opens it again, so the fact
    is kept and shown once on his balance screen with a button that opens the
    bot."""
    if method not in SEND_METHODS or "blocked" not in (description or "").lower():
        return
    try:
        chat_id = int(payload.get("chat_id"))
    except (TypeError, ValueError):
        return
    if chat_id <= 0 or chat_id in NOTIFY_OFF_CACHE:
        return
    try:
        profile = store.linked_profile(chat_id) or {}
        if profile.get("id"):
            store.mark_notify_off(profile["id"])
            NOTIFY_OFF_CACHE.add(chat_id)
            log.info("notify off: %s blocked the bot, marked", chat_id)
    except StoreError as exc:
        log.warning("notify off: could not mark %s: %s", chat_id, exc)


def note_reachable(chat_id):
    """A message that went through means he is reachable again."""
    try:
        chat_id = int(chat_id)
    except (TypeError, ValueError):
        return
    if chat_id not in NOTIFY_OFF_CACHE:
        return
    NOTIFY_OFF_CACHE.discard(chat_id)
    try:
        profile = store.linked_profile(chat_id) or {}
        if profile.get("id"):
            store.clear_notify_off(profile["id"])
    except StoreError as exc:
        log.warning("notify off: could not clear %s: %s", chat_id, exc)


def call(method, **payload):
    LAST_ERROR["value"] = None
    for attempt in range(3):
        try:
            r = requests.post(API + method, json=payload, timeout=40)
            data = r.json()
            if data.get("ok"):
                if method in SEND_METHODS:
                    note_reachable(payload.get("chat_id"))
                return data.get("result")
            log.warning("%s failed: %s", method, data)
            LAST_ERROR["value"] = str(data.get("description") or "")
            note_blocked(method, payload, LAST_ERROR["value"])
            if data.get("error_code") == 429:
                time.sleep(int((data.get("parameters") or {}).get("retry_after", 3)))
                continue
            return None
        except requests.RequestException as exc:
            log.warning("%s error: %s", method, exc)
            time.sleep(2)
    return None


def kb_rows(keyboard):
    """Telegram wants a list of rows, and every row a list of buttons.

    A flat list of buttons, or a row mixed with bare buttons, comes back from
    the API as 400 "expected an Array of InlineKeyboardButton" and the member
    gets nothing at all. Normalise here so one wrong shape can't silence a
    message."""
    if not keyboard:
        return None
    rows = []
    for item in keyboard:
        if item is None:
            continue
        row = list(item) if isinstance(item, (list, tuple)) else [item]
        row = [button for button in row if isinstance(button, dict)]
        if row:
            rows.append(row)
    return rows or None


def send(chat_id, text, keyboard=None, disable_preview=True):
    payload = {
        "chat_id": chat_id,
        "text": localise(text),
        "parse_mode": "HTML",
        "disable_web_page_preview": disable_preview,
    }
    rows = kb_rows(keyboard)
    if rows:
        payload["reply_markup"] = {"inline_keyboard": rows}
    return call("sendMessage", **payload)


def send_photo(chat_id, file_id, caption, keyboard=None):
    payload = {"chat_id": chat_id, "photo": file_id, "caption": localise(caption[:1000]), "parse_mode": "HTML"}
    rows = kb_rows(keyboard)
    if rows:
        payload["reply_markup"] = {"inline_keyboard": rows}
    return call("sendPhoto", **payload)


def edit(chat_id, message_id, text, keyboard=None):
    payload = {"chat_id": chat_id, "message_id": message_id, "text": localise(text), "parse_mode": "HTML",
               "disable_web_page_preview": True}
    rows = kb_rows(keyboard)
    if rows:
        payload["reply_markup"] = {"inline_keyboard": rows}
    result = call("editMessageText", **payload)
    error = LAST_ERROR["value"] or ""
    if result is None and "no text in the message to edit" in error:
        # The member pressed a button under a photo (a claim notification carries
        # the proof image), so the same words belong in the caption.
        caption = dict(payload)
        caption["caption"] = caption.pop("text")
        caption.pop("disable_web_page_preview", None)
        result = call("editMessageCaption", **caption)
        error = LAST_ERROR["value"] or ""
        if result is not None:
            log.info("edit: message %s in %s has no text, its caption was edited instead", message_id, chat_id)
            return result
    if result is None and error and ("no caption in the message" in error
                                     or "message to edit not found" in error
                                     or "message can't be edited" in error):
        log.info("edit: message %s in %s cannot be edited (%s), sending it as a new message",
                 message_id, chat_id, error)
        return send(chat_id, text, keyboard)
    return result


def answer_cb(cb_id, text=None, alert=False):
    payload = {"callback_query_id": cb_id}
    if text:
        payload["text"] = text
        payload["show_alert"] = alert
    call("answerCallbackQuery", **payload)


# ------------------------------------------------------- automatic clawback
BOT_ID = {"value": None}
BOT_USERNAME = {"value": "EhalatyaiBot"}


def bot_id():
    if not BOT_ID["value"]:
        me = call("getMe") or {}
        BOT_ID["value"] = me.get("id")
    return BOT_ID["value"]


def chat_handle(ref):
    """@handle for a t.me link, a bare @name, or a plain username."""
    ref = (ref or "").strip()
    if not ref:
        return None
    if ref.startswith("http"):
        m = re.search(r"t\.me/(?:joinchat/)?([A-Za-z0-9_+\-]+)", ref)
        return "@" + m.group(1) if m else None
    if ref.startswith("@"):
        return ref
    if re.fullmatch(r"[A-Za-z0-9_]{4,}", ref):
        return "@" + ref
    return None


def refresh_chat(listing, listing_id=None):
    """Resolve the channel behind a listing and whether the bot is an admin there."""
    lid = listing_id or listing.get("listing_id") or listing.get("id")
    handle = chat_handle(listing.get("telegram_ref"))
    if not handle:
        store.set_chat_status(lid, None, False, tr("مفيش لينك قناة صالح"))
        return None
    chat = call("getChat", chat_id=handle)
    if not chat or not chat.get("id"):
        store.set_chat_status(lid, None, False, tr("مش قادر أوصل للقناة (%s)") % handle)
        return None
    cid = chat["id"]
    member = call("getChatMember", chat_id=cid, user_id=bot_id())
    status = (member or {}).get("status")
    if status in ("administrator", "creator"):
        store.set_chat_status(lid, cid, True, tr("البوت أدمن في القناة"))
        return cid
    note = {
        "left": tr("البوت مش عضو في القناة"),
        "kicked": tr("البوت متطرد من القناة"),
        "member": tr("البوت عضو بس مش أدمن"),
    }.get(status, tr("البوت مش عضو أو مش أدمن في القناة"))
    store.set_chat_status(lid, cid, False, note)
    return None


def slots_alert_sweep(limit=100):
    """Tell an ad's owner when its places are about to run out.

    One message per ad every three days, and only when the places left are inside
    the last tenth: the point is to let the owner top the reward up before the ad
    stalls, not to fill his chat."""
    try:
        rows = store.slot_alerts_due(limit=limit)
    except StoreError as exc:
        log.error("slot_alerts_due failed: %s", exc)
        return 0
    told = 0
    for row in rows or []:
        left = int(row.get("slots_left") or 0)
        total = int(row.get("slots_total") or 0)
        if left <= 0:
            continue
        text = tr("⏳ <b>أماكن إعلانك «%s» قربت تخلص</b>\n\n"
                  "فاضل <b>%s</b> من %s مكان. زوّد المكافأة أو زوّد الأماكن من «إعلاناتي» "
                  "قبل ما الإعلان يقف.") % (html.escape(row.get("title") or ""), left, total)
        if notify(row.get("owner_id"), text, [webapp_row()]):
            try:
                store.mark_slot_alert(row.get("listing_id"), left)
            except StoreError as exc:
                log.error("mark_slot_alert failed for %s: %s", row.get("listing_id"), exc)
            told += 1
    if told:
        log.info("slot alert sweep: %s owner(s) told", told)
    return told


def notice_sweep(limit=200):
    """One short notice per member: points that arrived, or proofs waiting on them.

    At most one message per member per notice_hours (6 by default), so a busy ad
    never turns into spam. Returns how many members were told."""
    hours = int(limits.get("notice_hours") or 6)
    try:
        rows = store.notice_due(hours=hours, limit=limit)
    except StoreError as exc:
        log.error("notice_due failed: %s", exc)
        return 0
    told = 0
    for row in rows or []:
        uid = row.get("user_id")
        waiting = int(row.get("waiting") or 0)
        credits = int(row.get("credits") or 0)
        points = int(row.get("credit_points") or 0)
        if not uid or (not waiting and not credits):
            continue
        lines = []
        if waiting:
            lines.append(tr("📥 عندك <b>%s</b> إثبات مستني موافقتك.") % waiting)
        if credits and points > 0:
            lines.append(tr("✨ اتضاف لرصيدك <b>%s نقطة</b>.") % points)
        text = (tr("🔔 <b>عندك جديد على إحالاتي</b>\n\n%s\n\n%s")
                % ("\n".join(lines), tr("افتح التطبيق تشوف التفاصيل.")))
        if notify(uid, text, [webapp_row()]):
            try:
                store.mark_notice(uid, "digest")
            except StoreError as exc:
                log.error("mark_notice failed for %s: %s", uid, exc)
            told += 1
    if told:
        log.info("notice sweep: %s member(s) told", told)
    return told


def auto_approve_sweep():
    """Approve the claims an owner left unreviewed for the auto-approve window.

    The database does the work (public.auto_approve_due_claims calls the site's own
    approve_claim), so a claim can never be paid twice and the ledger stays the
    single record. This function only tells the two people involved.
    """
    hours = int(limits.get("auto_approve_hours") or 24)
    try:
        rows = store.auto_approve_due(hours=hours, limit=50)
    except StoreError as exc:
        log.error("auto_approve_due failed: %s", exc)
        return 0
    for row in rows or []:
        reward = row.get("reward_points") or 0
        title = html.escape(row.get("title") or "")
        log.info("auto approve: claim %s on listing %s approved, %s points to the member",
                 row.get("claim_id"), row.get("listing_id"), reward)
        notify(row.get("claimant_id"),
               tr("⏰ <b>اتوافق على إثباتك تلقائيًا</b>\n\n"
               "إعلان «%s»: صاحب الإعلان مامراجعش خلال %s ساعة، فالنظام قبل إثباتك "
               "واتضاف لرصيدك <b>%s نقطة</b>.") % (title, hours, reward))
        notify(row.get("owner_id"),
               tr("⏰ <b>طلب اتوافق تلقائيًا على «%s»</b>\n\n"
               "عدّت %s ساعة من غير مراجعة، فاتوافق على إثبات العضو تلقائيًا "
               "واتخصم <b>%s نقطة</b> من المبلغ المحجوز.") % (title, hours, reward))
        first_task_notice(row.get("claimant_id"), row.get("claim_id"))
    return len(rows or [])


STALE_CLAIM_SWEEP = {"day": None}


def close_stale_claims_sweep(today=None):
    """Close claims left on an ad that has stayed paused for the setting's days.

    The database picks them and rejects each one through the same wrapper the
    owner's own X button uses, so the slot is freed the same way and no points
    move. This only tells the claimant why their claim is gone. Once a day, and
    the query itself only ever sees claims that are still pending on a paused ad,
    so a second run closes nothing.
    """
    day = today or today_key()
    if STALE_CLAIM_SWEEP["day"] == day:
        return 0
    days = int(limits.get("stale_paused_claim_days") or 14)
    try:
        rows = store.close_stale_paused_claims(days=days, limit=50)
    except StoreError as exc:
        log.error("close_stale_paused_claims failed: %s", exc)
        return 0
    STALE_CLAIM_SWEEP["day"] = day
    for row in rows or []:
        log.info("stale claim closed: claim %s on listing %s, paused %s day(s)",
                 row.get("claim_id"), row.get("listing_id"), row.get("paused_days"))
        notify(row.get("claimant_id"),
               tr("\u23f8\ufe0f <b>طلبك اتقفل</b>\n\n"
                  "إعلان «%s» فضل موقوف %s يوم، فطلبك اتقفل. مفيش أي نقاط اتحركت. "
                  "لو الإعلان رجع شغال، تقدر تقدم تاني.") % (html.escape(row.get("title") or ""),
                                                             _num(row.get("paused_days") or days)))
    return len(rows or [])


def check_listing_members(listing):
    """For one listing the bot polices: charge members who left, and return how many."""
    lid = listing.get("listing_id") or listing.get("id")
    cid = listing.get("chat_id")
    if not cid:
        return 0
    member = call("getChatMember", chat_id=cid, user_id=bot_id())
    status = (member or {}).get("status")
    if status not in ("administrator", "creator"):
        store.set_chat_status(lid, cid, False, tr("البوت مش أدمن في القناة دلوقتي"))
        log.info("clawback: bot is no longer admin on %s", cid)
        return 0
    try:
        claims = store.pending_clawback_claims(lid)
    except StoreError as exc:
        log.error("pending_clawback_claims failed: %s", exc)
        return 0
    moved = 0
    for claim in claims:
        tg = claim.get("telegram_id")
        if not tg:
            continue
        m = call("getChatMember", chat_id=cid, user_id=tg)
        st = (m or {}).get("status")
        if st in ("left", "kicked"):
            try:
                amount = store.report_left_auto(claim["id"])
            except StoreError as exc:
                log.error("auto clawback failed for claim %s: %s", claim["id"], exc)
                continue
            moved += 1
            log.info("auto clawback: %s left, %s points returned to the owner",
                     claim.get("display_name"), amount)
            notify(listing.get("owner_id"),
                   tr("🚫 <b>%s</b> غادر «%s»\n\nاتخصم منه <b>%s نقطة</b> ورجعت لرصيدك تلقائيًا.")
                   % (html.escape(claim.get("display_name") or tr("عضو")),
                      html.escape(listing.get("title") or ""), amount))
    store.set_chat_status(lid, cid, True, tr("البوت أدمن في القناة"))
    return moved


def clawback_sweep():
    """Every 6 hours per listing: claw back from members who left the channel."""
    moved = 0
    # First: ask Telegram again about listings the bot was not an admin in last time,
    # so adding the bot as an admin starts the automatic check without a re-publish.
    # A listing that just turned admin is checked for left members in the same run.
    try:
        for listing in store.listings_to_recheck():
            try:
                cid = refresh_chat(listing)
            except Exception as exc:
                log.error("recheck failed for listing %s: %s", listing.get("id"), exc)
                continue
            if not cid:
                continue
            log.info("recheck: bot is now admin on «%s» (%s)", listing.get("title"), cid)
            notify(listing.get("owner_id"),
                   tr("✅ <b>الفحص التلقائي بقى شغال على «%s»</b>\n\nالبوت بقى أدمن في القناة/الجروب، "
                      "فهنفحص المستلمين تلقائيًا ونخصم من أي حد غادر بعد ما ياخد المكافأة.")
                   % html.escape(listing.get("title") or ""))
            try:
                moved += check_listing_members({"id": listing.get("id"), "chat_id": cid,
                                                "title": listing.get("title"),
                                                "owner_id": listing.get("owner_id")})
            except Exception as exc:
                log.error("member check failed for listing %s: %s", listing.get("id"), exc)
    except StoreError as exc:
        log.error("listings_to_recheck failed: %s", exc)
    try:
        rows = store.listings_to_watch()
    except StoreError as exc:
        log.error("listings_to_watch failed: %s", exc)
        return moved
    for listing in rows or []:
        try:
            moved += check_listing_members(listing)
        except Exception as exc:
            log.error("member check failed for listing %s: %s", listing.get("listing_id"), exc)
    return moved


# --------------------------------------------------- forced channel subscription
# The bot can require a channel subscription. The channel lives in app_settings
# (gate_channel + gate_enabled) so it can be changed without a deploy, and the
# website never looks at it.
GATE = {"handles": [], "enabled": False, "loaded_at": 0.0, "members": {}, "warned": {}}
GATE_TTL = 60  # seconds a member's answer is reused before asking Telegram again


def gate_config():
    """Handles of the channels a member must join, in order, or [] when the gate is off.

    The list lives in app_settings as `gate_channels` (comma or newline separated),
    so the owner can add or remove a channel without a deploy. `gate_channel` is
    still read as a fallback for a single channel.
    """
    now = time.time()
    if now - GATE["loaded_at"] > 300:
        try:
            raw = store.setting_text("gate_channels")
            if not (raw or "").strip():
                raw = store.setting_text("gate_channel")
            enabled = int(store.setting("gate_enabled", 0) or 0) == 1
        except StoreError as exc:
            log.error("gate settings failed: %s", exc)
            return []
        # Entries are separated by commas, semicolons or newlines -- never by
        # spaces, because a private channel's entry carries a label that can
        # contain a space: `chat_id|Egypt Osint|https://t.me/+...`.
        handles = [h.strip() for h in re.split(r"[,;\r\n]+", raw or "") if h.strip()]
        GATE.update(handles=handles, enabled=bool(enabled and handles), loaded_at=now)
        log.info("gate settings: channels=%s enabled=%s", handles, GATE["enabled"])
    return list(GATE["handles"]) if GATE["enabled"] else []


def gate_parts(entry):
    """(label, chat reference, invite link) for one forced-subscription entry.

    An entry is a public handle (@name), a bare chat id, or
    `label|chat_id|link` for a private channel: a private channel has no
    @username, so it can only be checked by id and joined through its invite
    link. The label is what the member sees on the button.
    """
    entry = (entry or "").strip()
    parts = [p.strip() for p in entry.split("|")]
    if len(parts) >= 2 and parts[0]:
        # chat_id|label|invite link -- the id first, so a private channel reads
        # like any other entry and the label is only what the member sees.
        return (parts[1] or parts[0]), parts[0], (parts[2] if len(parts) > 2 and parts[2] else None)
    return entry, entry, None


def gate_link(handle):
    label, ref, link = gate_parts(handle)
    if link:
        return link
    if not ref:
        return None
    if ref.startswith("http"):
        return ref
    if ref.startswith("@"):
        return "https://t.me/" + ref[1:]
    if re.fullmatch(r"-?\d+", ref):
        return None  # a bare chat id has no public link to offer
    return "https://t.me/" + ref


def gate_label(handle):
    return gate_parts(handle)[0]


def warn_owner_once(key, text):
    """Tell the owner about one channel at most once every 6 hours (never spam him)."""
    now = time.time()
    if now - GATE["warned"].get(key, 0) < 6 * 3600:
        return
    GATE["warned"][key] = now
    try:
        row = store.admin_telegram_id()
    except StoreError as exc:
        log.error("admin_telegram_id failed: %s", exc)
        return
    tg = (row or {}).get("telegram_id") if isinstance(row, dict) else row
    if tg:
        send(tg, text)


def membership(tg_id, handle, force=False):
    """True = subscribed, False = not, None = can't tell (so never lock anyone out)."""
    if not handle or not tg_id:
        return True
    now = time.time()
    key = (tg_id, handle)
    cached = GATE["members"].get(key)
    if cached and not force and now - cached[1] < GATE_TTL:
        log.info("channel gate: user %s in %s -> %s (cached %ss ago)", tg_id, handle,
                 "ok" if cached[0] else "not subscribed", int(now - cached[1]))
        return cached[0]
    member = call("getChatMember", chat_id=gate_parts(handle)[1], user_id=tg_id)
    if member is None:
        log.warning("channel gate: cannot verify membership in %s (bot not admin?)", handle)
        warn_owner_once(handle, tr("⚠️ <b>فحص الاشتراك واقف في قناة</b>\n\n"
                        "مش قادر أشوف مين مشترك في <code>%s</code>. "
                        "ضيف @EhalatyaiBot أدمن في القناة دي عشان الفحص يشتغل.\n"
                        "لحد ما تعملها، القناة دي مش بتقفل حد.") % html.escape(handle))
        return None
    status = (member or {}).get("status")
    ok = status in ("member", "administrator", "creator") or (
        status == "restricted" and bool((member or {}).get("is_member")))
    log.info("channel gate: user %s in %s -> %s (%s)", tg_id, handle, status, "ok" if ok else "not subscribed")
    GATE["members"][key] = (ok, now)
    return ok


def missing_channels(tg_id, force=False):
    """Handles the member still has to join, in the configured order."""
    out = []
    for handle in gate_config():
        if membership(tg_id, handle, force=force) is False:
            out.append(handle)
    return out


def send_gate(chat_id, message_id=None, missing=None, again=False):
    missing = missing or []
    log.info("gate: blocked chat %s until it joins %s%s", chat_id, ", ".join(missing) or "?",
             " (re-check)" if again else "")
    lines = ["• %s" % html.escape(gate_link(h) or h) for h in missing]
    if again:
        text = (tr("لسه مش شايفك مشترك في:\n%s\n\nاشترك وبعدين دوس «✅ تحققت» تاني.")
                % "\n".join(lines))
    else:
        text = (tr("🔒 <b>خطوة واحدة قبل ما تبدأ</b>\n\n"
                "عشان تستخدم بوت إحالاتي، لازم تكون مشترك في:\n%s\n\n"
                "اشترك الأول، وبعدين دوس «✅ تحققت».") % "\n".join(lines))
    kb = []
    for handle in missing:
        link = gate_link(handle)
        if link:
            kb.append([{"text": tr("📣 اشترك: %s") % gate_label(handle), "url": link}])
    kb.append([{"text": tr("✅ تحققت"), "callback_data": "gate:check"}])
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def gate_blocks(chat_id, tg_user, message_id=None, force=False, fresh=False):
    """True when the member may not use the bot now (the gate message was sent)."""
    missing = missing_channels((tg_user or {}).get("id"), force=(force or fresh))
    if not missing:
        return False
    send_gate(chat_id, message_id, missing, again=force)
    return True


# ---------------------------------------------------------------- keyboards
def language_keyboard():
    return [[{"text": LANG_LABEL[code], "callback_data": "lang:%s" % code}] for code in LANGS]


def ask_language(chat_id, message_id=None):
    """First contact: the picker is written in all three languages at once."""
    text = "🌐 <b>اختار اللغة</b>\nChoose your language\nВыбери язык"
    if message_id:
        edit(chat_id, message_id, text, language_keyboard())
    else:
        send(chat_id, text, language_keyboard())


def tasks_keyboard():
    return [[{"text": tr("🎯 شوف المهام"), "callback_data": "tasks"}]]


def tasks_menu():
    """The three task lists, so the notice can point at one button."""
    return [
        [{"text": tr("📣 قنوات"), "callback_data": "list:channel:0"},
         {"text": tr("👥 جروبات"), "callback_data": "list:group:0"}],
        [{"text": tr("🤖 بوتات"), "callback_data": "list:bot:0"}],
        back_row(),
    ]


def maybe_task_notice(chat_id, profile):
    """A brand-new member hears how the signup reward is earned, once."""
    if not profile or not profile.get("id"):
        return
    try:
        if not store.needs_task_notice(profile["id"]):
            return
        store.mark_task_notice(profile["id"])
    except Exception as exc:  # a notice must never break /start
        log.warning("task notice: %s", exc)
        return
    send(chat_id, tr("🎁 للحصول على مكافأة التسجيل، اعمل مهمة واحدة على الأقل من قسم المهام"),
         tasks_keyboard())


def main_menu():
    """What a member needs on the first screen, and nothing else.

    Everything that used to sit here is one tap away in «المزيد»: the menu grew
    to fifteen buttons, and a member looking for tasks had to read past nine of
    them first."""
    return [
        [{"text": tr("📣 قنوات"), "callback_data": "list:channel:0"},
         {"text": tr("👥 جروبات"), "callback_data": "list:group:0"},
         {"text": tr("🤖 بوتات"), "callback_data": "list:bot:0"}],
        [{"text": tr("💰 رصيدي"), "callback_data": "balance"},
         {"text": tr("➕ انشر إعلان"), "callback_data": "new"}],
        [{"text": tr("⭐ TOP"), "callback_data": "top"},
         {"text": tr("🎯 مهام النهاردة"), "callback_data": "today"}],
        [{"text": tr("🧰 المزيد"), "callback_data": "more"}],
    ]


def more_menu():
    """The rest, in one place: nothing that was on the menu has been removed."""
    return [
        [{"text": tr("🏆 ترتيب المسابقة"), "callback_data": "contest"},
         {"text": tr("🔗 لينك الإحالة"), "callback_data": "invite"}],
        [{"text": tr("🪙 شراء نقاط"), "callback_data": "buy"},
         {"text": tr("📤 شارك البوت"), "callback_data": "share_bot"}],
        [{"text": tr("🧰 أدوات"), "callback_data": "tools"},
         {"text": tr("⏰ تذكير"), "callback_data": "remind"}],
        [{"text": tr("🌐 الموقع"), "url": SITE},
         {"text": tr("🌐 اللغة"), "callback_data": "lang"}],
        back_row(),
    ]


def back_row():
    return [{"text": tr("🏠 القائمة"), "callback_data": "menu"}]


# The Mini App: the same sections as a page inside Telegram. Telegram accepts a
# web_app button only in a member's own chat, so the row is added there and
# never to a keyboard a group can see.
WEBAPP_URL = "https://easy-cash-exchange.surge.sh/app/"


def webapp_url():
    try:
        url = (store.setting_text("miniapp_url") or "").strip()
    except Exception:
        url = ""
    return url if url.startswith("https://") else WEBAPP_URL


def webapp_row():
    return [{"text": tr("🌐 التطبيق"), "web_app": {"url": webapp_url()}}]


def pager(kind, page, pages, prefix="list"):
    """⬅️ 1 / 3 ➡️ — the arrows only appear when they lead somewhere."""
    row = []
    if page > 0:
        row.append({"text": "⬅️", "callback_data": "%s:%s:%s" % (prefix, kind, page - 1)})
    # LRM keeps «1 / 4» reading left to right inside an Arabic message
    row.append({"text": "\u200e%s / %s" % (page + 1, pages), "callback_data": "noop"})
    if page + 1 < pages:
        row.append({"text": "➡️", "callback_data": "%s:%s:%s" % (prefix, kind, page + 1)})
    return row


# ---------------------------------------------------------------- text blocks
def welcome(profile):
    pts = profile.get("points", 0)
    return (
        tr("أهلاً بيك في <b>إحالاتي</b> 🤝\n"
        "منصة تبادل إحالات: انشر إعلان قناتك أو جروبك أو بوتك، واعمل مهام الأعضاء التانيين واجمع نقاط.\n\n"
        "رصيدك: <b>%s</b> نقطة\n"
        "النشر بيكلف %s نقطة، والمكافأة بتتحجز من رصيدك.\n\n"
        "اختار من القايمة تحت 👇") % (pts, limits.get("publish_cost", 10))
    )


def ref_short(ref):
    return (ref or "").replace("https://t.me/", "").replace("http://t.me/", "").lstrip("@")


def slots_left(row):
    total = int(row.get("slots_total") or 1)
    taken = int(row.get("slots_taken") or 0)
    return max(0, total - taken), total


STATUS_ICON = {"active": "🟢", "paused": "⏸️", "completed": "✅"}
CARD_RULE = "─────"
TASK_LIMIT = 60


def cut_text(text, limit):
    """One line, cut at a word boundary when there is one, with «…» at the end."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    head = text[:limit]
    if " " in head[limit // 2:]:
        head = head[:head.rfind(" ")]
    return head.rstrip(" ،,") + "…"


def short_task(row, limit=TASK_LIMIT):
    """The required action on one line, cut at ~60 characters with «…»."""
    return cut_text(row.get("required_action"), limit)


def status_line(row):
    """«🟢 شغال · متبقي 3/5» — the one status line a single card shows."""
    left, total = slots_left(row)
    return "%s %s · %s" % (STATUS_ICON.get(row.get("status"), "•"),
                           STATUS_LABEL.get(row.get("status"), row.get("status") or ""),
                           tr("متبقي %s/%s") % (left, total))


def listing_block(row, index, me=None):
    """Two lines per listing in a list: name with reward, then the task and places left."""
    mine = tr(" 👤") if me and row.get("owner_id") == me else ""
    left, total = slots_left(row)
    parts = []
    task = short_task(row)
    if task:
        parts.append(html.escape(task))
    parts.append(tr("متبقي %s/%s") % (left, total))
    return (tr("%s <b>%s</b>%s · %s نقطة\n%s")
            % (TYPE_ICON.get(row.get("type"), "•"), html.escape(row.get("title") or ""),
               mine, row.get("reward_points", 0), " · ".join(parts)))


def listing_button(row, me=None):
    """The inline button under a list card: no long URL, just «افتح: …»."""
    icon = "👤" if me and row.get("owner_id") == me else TYPE_ICON.get(row.get("type"), "•")
    return {"text": tr("%s افتح: %s") % (icon, cut_text(row.get("title"), 22)),
            "callback_data": "card:%s" % row["id"]}


def listing_detail(row, me=None):
    """The full block, only for the single-listing card."""
    mine = tr(" 👤 <b>(إعلانك)</b>") if me and row.get("owner_id") == me else ""
    return "\n".join([
        tr("%s <b>%s</b>%s") % (TYPE_ICON.get(row.get("type"), "•"),
                                html.escape(row.get("title") or ""), mine),
        tr("💎 المكافأة: <b>%s</b> نقطة") % row.get("reward_points", 0),
        tr("🎯 المطلوب: %s") % html.escape(row.get("required_action") or ""),
        status_line(row),
    ])


def section_text(kind, rows, total, q=None, page=0, me=None):
    label = TYPE_LABEL.get(kind, "")
    if q:
        head = tr("🔎 <b>نتايج البحث</b> عن «%s» · %s نتيجة") % (html.escape(q), total)
    else:
        head = tr("%s <b>%s</b> · %s إعلان") % (TYPE_ICON.get(kind, "•"), label, total)
    if not rows:
        extra = tr("مفيش نتايج بالاسم ده. جرّب كلمة تانية.") if q else \
            tr("مفيش إعلانات في القسم ده لسه. تقدر تنشر إعلانك انت الأول 👇")
        return head + "\n\n" + extra
    cards = ("\n" + CARD_RULE + "\n").join(listing_block(r, i, me) for i, r in enumerate(rows))
    return head + "\n\n" + cards


def section_keyboard(kind, rows, page, pages, prefix="list", me=None):
    kb = []
    for row in rows:
        kb.append([listing_button(row, me)])
    if pages > 1:
        kb.append(pager(kind, page, pages, prefix))
    kb.append([{"text": tr("🔎 بحث"), "callback_data": "sfind:%s" % kind},
               {"text": tr("➕ انشر إعلان"), "callback_data": "new"}])
    if prefix == "spage":
        kb.append([{"text": tr("🔙 رجوع للقسم"), "callback_data": "list:%s:0" % kind}])
    else:
        kb.append(back_row())
    return kb


# ---------------------------------------------------------------- flows: menu
def load_lang(tg_user):
    """Set the reply language for this member before any text is built."""
    try:
        prof = store.linked_profile((tg_user or {}).get("id"))
    except StoreError as exc:
        log.error("linked_profile failed while loading the language: %s", exc)
        prof = None
    set_lang((prof or {}).get("language"))
    return (prof or {}).get("language")


def get_profile(chat_id, tg_user):
    try:
        profile = store.ensure_user(tg_user["id"], tg_user.get("username"), tg_user.get("first_name"))
        set_lang(profile.get("language"))
    except StoreError as exc:
        log.error("ensure_user failed: %s", exc)
        send(chat_id, tr("حصلت مشكلة في فتح حسابك. جرّب تاني بعد شوية."))
        return None
    daily_bonus(chat_id, profile)
    return profile


def show_menu(chat_id, tg_user, message_id=None):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    text = welcome(profile)
    kb = main_menu()
    if chat_id > 0:          # a private chat: the app button is allowed here
        kb = kb + [webapp_row()]
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def show_section(chat_id, message_id, kind, tg_user, page=0, q=None):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    page = max(0, int(page))
    try:
        rows = store.listings_page(kind=kind, q=q, offset=page * PAGE, limit=PAGE,
                                   )
        total = store.listings_total(kind=kind, q=q, )
    except StoreError as exc:
        log.error("listings_page failed: %s", exc)
        edit(chat_id, message_id, tr("مش قادر أجيب الإعلانات دلوقتي. جرّب تاني."), [back_row()])
        return
    pages = max(1, (total + PAGE - 1) // PAGE)
    if page >= pages:
        page = pages - 1
        rows = store.listings_page(kind=kind, q=q, offset=page * PAGE, limit=PAGE,
                                   )
    edit(chat_id, message_id, section_text(kind, rows, total, q, page, profile["id"]),
         section_keyboard(kind, rows, page, pages, me=profile["id"]))


def show_card(chat_id, message_id, listing_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        row = store.listing(listing_id)
    except StoreError as exc:
        log.error("listing failed: %s", exc)
        row = None
    if not row:
        edit(chat_id, message_id, tr("الإعلان ده مش موجود خلاص."), [back_row()])
        return
    kind = row.get("type")
    mine = row.get("owner_id") == profile["id"]
    claimed = False
    try:
        claimed = store.has_claim(profile["id"], listing_id)
    except StoreError:
        pass
    text = listing_detail(row, profile["id"]) + "\n\n"
    if row.get("status") != "active":
        text += tr("⚠️ الإعلان ده %s دلوقتي.") % STATUS_LABEL.get(row.get("status"), row.get("status"))
    elif mine:
        text += tr("ده إعلانك انت، مش هتقدر تستلم مكافأته.")
    elif claimed:
        text += tr("📨 انت بعت إثبات على الإعلان ده قبل كده، استنى صاحب الإعلان.")
    else:
        text += tr("لو عملت اللي مطلوب، دوس «✅ تم» وابعت الإثبات.\n\n") + auto_note()
    kb = []
    ref = (row.get("telegram_ref") or "").strip()
    url = ref if ref.startswith("http") else "https://t.me/" + ref.lstrip("@")
    kb.append([{"text": tr("🔗 افتح اللينك"), "url": url}])
    if row.get("status") == "active" and not mine and not claimed:
        kb.append([{"text": tr("✅ تم — هبعت الإثبات"), "callback_data": "claim:%s" % listing_id}])
    if mine:
        kb.append([{"text": tr("⚙️ إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}])
    kb.append([{"text": tr("🔙 رجوع للقسم"), "callback_data": "list:%s:0" % kind}])
    edit(chat_id, message_id, text, kb)


# ------------------------------------------------------ the short member number
# A member's number is a label for people to say out loud: "add 500 points to
# member 1042". Everything inside the bot keeps using the profile id, so points,
# the ledger and claims never depend on it.
MEMBERS_PAGE = 10
MAX_GRANT = 100000


def code_text(value):
    """A member number is typed by people, so never 1,042."""
    try:
        return str(int(value))
    except (TypeError, ValueError):
        return "—"


def member_card_text(row):
    text = (tr("🆔 <b>معرف العضو: %s</b>\n\n👤 %s\n💰 الرصيد: <b>%s</b> نقطة%s")
            % (code_text(row.get("member_code")), html.escape(row.get("display_name") or tr("عضو")),
               _num(row.get("points") or 0),
               tr("\n⛔ الحساب موقوف") if row.get("is_banned") else ""))
    if row.get("id"):
        try:
            counts = store.referral_counts(row["id"]) or {}
        except Exception as exc:  # a display line must never break the card
            log.warning("member card: could not read the invites: %s", exc)
            counts = {}
        if counts:
            text += tr("\n👥 الدعوات: <b>%s</b> (محسوبة: <b>%s</b> · مستنية أول مهمة: <b>%s</b>) · نشط ٧ أيام: <b>%s</b>") % (
                _num(counts.get("invited") or 0), _num(counts.get("paid") or 0),
                _num(counts.get("pending") or 0), _num(counts.get("active7") or 0))
    return text


def show_members(chat_id, message_id, tg_user, offset=0):
    """The admin's list: number, name, points."""
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للمسؤول بس."))
        return
    try:
        rows = store.members_page(offset=offset, limit=MEMBERS_PAGE)
        total = store.members_total()
    except StoreError as exc:
        log.error("members_page failed: %s", exc)
        rows, total = [], 0
    try:
        invite_counts = store.referral_counts_for([row.get("id") for row in rows]) or {}
    except Exception as exc:
        log.warning("members list: could not read the invite counts: %s", exc)
        invite_counts = {}
    lines = [tr("👥 <b>الأعضاء</b> — %s عضو\n") % _num(total)]
    for row in rows:
        lines.append(tr("%s · %s · <b>%s</b> نقطة · 👥 %s")
                     % (code_text(row.get("member_code")),
                        html.escape((row.get("display_name") or "")[:28]),
                        _num(row.get("points") or 0),
                        _num(invite_counts.get(row.get("id"), 0))))
    if not rows:
        lines.append(tr("مفيش أعضاء في الصفحة دي."))
    kb = [[{"text": tr("🔎 بحث بالمعرف"), "callback_data": "mem:find"}]]
    nav = []
    if offset > 0:
        nav.append({"text": tr("◀️ السابق"), "callback_data": "mem:page:%s" % max(0, offset - MEMBERS_PAGE)})
    if offset + MEMBERS_PAGE < total:
        nav.append({"text": tr("التالي ▶️"), "callback_data": "mem:page:%s" % (offset + MEMBERS_PAGE)})
    if nav:
        kb.append(nav)
    kb.append(back_row())
    edit(chat_id, message_id, "\n".join(lines), kb)


def ask_member_code(chat_id, message_id, tg_user):
    if not is_bot_admin(tg_user):
        return
    SESSIONS[chat_id] = {"step": "mem_find"}
    edit(chat_id, message_id, tr("🔎 <b>اكتب معرف العضو</b>\n\nرقم زي 1042."),
         [[{"text": tr("👥 الأعضاء"), "callback_data": "mem:page:0"}], back_row()])


def handle_member_code(chat_id, tg_user, text):
    if not is_bot_admin(tg_user):
        return
    digits = normalise_digits((text or "").strip())
    if not digits.isdigit():
        send(chat_id, tr("المعرف رقم. ابعت الرقم بس."),
             [[{"text": tr("🔎 بحث بالمعرف"), "callback_data": "mem:find"}], back_row()])
        return
    SESSIONS.pop(chat_id, None)
    show_member_card(chat_id, None, tg_user, int(digits))


def show_member_card(chat_id, message_id, tg_user, code):
    if not is_bot_admin(tg_user):
        return
    try:
        row = store.member_by_code(code)
    except StoreError as exc:
        log.error("member_by_code failed: %s", exc)
        row = None
    if not row:
        text = tr("مفيش عضو بالمعرف %s.") % code_text(code)
        kb = [[{"text": tr("🔎 بحث بالمعرف"), "callback_data": "mem:find"}], back_row()]
    else:
        text = member_card_text(row)
        kb = [[{"text": tr("➕ أضف نقاط"), "callback_data": "mem:add:%s" % code}],
              [{"text": tr("🔎 بحث بالمعرف"), "callback_data": "mem:find"}],
              back_row()]
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def ask_points_amount(chat_id, message_id, tg_user, code):
    if not is_bot_admin(tg_user):
        return
    SESSIONS[chat_id] = {"step": "mem_amount", "code": code}
    edit(chat_id, message_id,
         tr("➕ <b>إضافة نقاط للعضو %s</b>\n\nاكتب عدد النقاط، مثلاً 500.") % code_text(code),
         [[{"text": tr("إلغاء"), "callback_data": "mem:show:%s" % code}], back_row()])


def handle_points_amount(chat_id, tg_user, text):
    if not is_bot_admin(tg_user):
        return
    session = SESSIONS.get(chat_id) or {}
    code = session.get("code")
    amount = normalise_digits((text or "").strip())
    if not amount.isdigit() or not (0 < int(amount) <= MAX_GRANT):
        send(chat_id, tr("اكتب رقم من 1 لـ %s.") % _num(MAX_GRANT),
             [[{"text": tr("إلغاء"), "callback_data": "mem:show:%s" % code}], back_row()])
        return
    SESSIONS.pop(chat_id, None)
    try:
        row = store.member_by_code(code)
    except StoreError:
        row = None
    if not row:
        send(chat_id, tr("مفيش عضو بالمعرف %s.") % code_text(code),
             [[{"text": tr("👥 الأعضاء"), "callback_data": "mem:page:0"}], back_row()])
        return
    amount = int(amount)
    send(chat_id,
         tr("✅ <b>تأكيد</b>\n\nهتضيف <b>%s</b> نقطة للعضو <b>%s</b> (%s).\n"
            "رصيده دلوقتي <b>%s</b>، وبعد الإضافة <b>%s</b>.")
         % (_num(amount), code_text(code), html.escape(row.get("display_name") or ""),
            _num(row.get("points") or 0), _num((row.get("points") or 0) + amount)),
         [[{"text": tr("✅ أيوه، ضيف"), "callback_data": "mem:ok:%s:%s" % (code, amount)}],
          [{"text": tr("إلغاء"), "callback_data": "mem:show:%s" % code}]])


def grant_points(chat_id, message_id, tg_user, code, amount):
    """The admin adds points to a member found by their short number.

    The move itself is the database's own admin grant, so the ledger stays the
    single record of where points came from."""
    if not is_bot_admin(tg_user):
        return
    try:
        row = store.member_by_code(code)
    except StoreError:
        row = None
    if not row or amount <= 0:
        edit(chat_id, message_id, tr("مفيش عضو بالمعرف %s.") % code_text(code),
             [[{"text": tr("👥 الأعضاء"), "callback_data": "mem:page:0"}], back_row()])
        return
    try:
        store.add_points(row["id"], amount, tr("منحة من الأدمن"), "grant")
    except StoreError as exc:
        log.error("add_points failed for member %s: %s", code, exc)
        edit(chat_id, message_id, "⚠️ " + tr("مش قادر أضيف النقاط دلوقتي. جرّب تاني."), [back_row()])
        return
    fresh = store.profile(row["id"]) or row
    log.info("admin grant: %s points to member %s (%s)", amount, code, row["id"])
    edit(chat_id, message_id,
         tr("✅ <b>اتضافت %s نقطة</b>\n\n%s · المعرف %s\nرصيده دلوقتي <b>%s</b> نقطة.")
         % (_num(amount), html.escape(row.get("display_name") or ""), code_text(code),
            _num(fresh.get("points") or 0)),
         [[{"text": tr("➕ أضف كمان"), "callback_data": "mem:add:%s" % code}],
          [{"text": tr("👥 الأعضاء"), "callback_data": "mem:page:0"}], back_row()])
    notify(row["id"], tr("🎁 <b>اتضاف لرصيدك %s نقطة</b>\n\nرصيدك دلوقتي <b>%s</b> نقطة.")
           % (_num(amount), _num(fresh.get("points") or 0)),
           [[{"text": tr("💰 رصيدي"), "callback_data": "balance"}]])


def show_balance(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    fresh = store.profile(profile["id"]) or profile
    try:
        mine = store.my_listings(fresh["id"])
        pending = store.pending_claims(fresh["id"])
    except StoreError:
        mine, pending = [], []
    active = [m for m in mine if m.get("status") == "active"]
    text = (tr("💰 <b>رصيدك: %s نقطة</b>\n\n"
            "إعلاناتك الشغالة: %s\n") % (fresh.get("points", 0), len(active)))
    if fresh.get("member_code"):
        text += tr("🆔 معرفك: <b>%s</b>\n") % code_text(fresh["member_code"])
    try:
        invites = store.referral_counts(fresh["id"]) or {}
    except Exception as exc:  # a display line must never break the balance screen
        log.warning("balance: could not read the invites: %s", exc)
        invites = {}
    if invites:
        text += tr("👥 دعواتك: <b>%s</b>\n") % _num(invites.get("invited") or 0)
    if mine:
        text += "\n" + "\n".join(
            tr("%s %s · %s نقطة · %s") % (TYPE_ICON.get(m.get("type"), "•"), html.escape(m.get("title") or ""),
                                      m.get("reward_points", 0), STATUS_LABEL.get(m.get("status"), m.get("status")))
            for m in mine[:8]
        )
    else:
        text += tr("\nمفيش إعلانات ليك لسه.")
    if pending:
        text += tr("\n\n📥 عندك <b>%s</b> إثبات مستني موافقتك.") % len(pending)
    try:
        notify_off = store.notify_off(fresh["id"])
    except Exception as exc:  # a cosmetic line must never break the balance screen
        log.warning("balance: could not read the notify state: %s", exc)
        notify_off = False
    if notify_off:
        text += tr("\n\n🔔 <b>إشعارات البوت كانت متوقفة عندك</b>\n"
                   "يعني ممكن تكون رسايل من البوت ماحصلتكش. دوس تحت عشان تفتح البوت تاني.")
    kb = []
    if notify_off:
        kb.append([{"text": tr("🔔 افتح البوت"), "url": "https://t.me/EhalatyaiBot"}])
    if pending:
        kb.append([{"text": tr("📥 الطلبات المستنية (%s)") % len(pending), "callback_data": "inbox"}])
    kb.append([{"text": tr("🧾 مطالباتي"), "callback_data": "myclaims"}])
    for m in mine[:5]:
        kb.append([{"text": "⚙️ %s" % (m.get("title") or "")[:30], "callback_data": "manage:%s" % m["id"]}])
    kb.append([{"text": tr("➕ انشر إعلان"), "callback_data": "new"}])
    if is_bot_admin(tg_user):
        kb.append([{"text": tr("👥 الأعضاء"), "callback_data": "mem:page:0"}])
    kb.append(back_row())
    edit(chat_id, message_id, text, kb)


def invite_keyboard(link):
    share = "https://t.me/share/url?url=%s&text=%s" % (
        quote(link, safe=""), quote(tr("انضم لبوت إحالاتي وسجّل من اللينك ده"), safe=""))
    return [[{"text": tr("📤 شارك اللينك"), "url": share}],
            [{"text": tr("🌐 افتح الموقع"), "url": SITE}], back_row()]


def invite_text(profile):
    link = store.invite_link(profile.get("invite_code"))
    cap = limits.get("referral_cap", 0)
    limit_line = (tr("من غير حد أقصى لعدد الدعوات، وكل حساب بيتحسب مرة واحدة بس.") if not cap
                  else tr("بحد أقصى %s دعوة في اليوم، وكل حساب بيتحسب مرة واحدة بس.") % cap)
    return (tr("🔗 <b>لينك الإحالة بتاعك</b>\n\n<code>%s</code>\n\n"
            "أي حد يفتح اللينك ده ويسجّل في البوت ويعمل أول مهمة، تاخد <b>%s نقطة</b>.\n%s")
            % (html.escape(link), limits.get("referral_bonus", 0), limit_line))


def show_invite(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    edit(chat_id, message_id, invite_text(profile), invite_keyboard(store.invite_link(profile.get("invite_code"))))


def handle_start(chat_id, tg_user, text):
    """`/start`, `/start <code>` and `/start claim_<listing>`.

    The app links a member straight here with `claim_<listing>` so the proof can be
    sent in two taps instead of hunting for the listing in the bot's lists. Any
    other payload is a referral code."""
    parts = text.split(maxsplit=1)
    payload = parts[1].strip() if len(parts) > 1 else ""
    claim_listing = payload[6:].strip() if payload.startswith("claim_") else ""
    try:
        is_new = store.linked_profile(tg_user["id"]) is None
    except StoreError:
        is_new = False
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    if payload and is_new and not claim_listing:
        code = re.sub(r"[^A-Za-z0-9]", "", payload)[:16].upper()
        try:
            status = store.attribute_referral(profile["id"], code)
        except StoreError as exc:
            log.error("attribute_referral failed: %s", exc)
            status = None
        if status == "ok":
            send(chat_id, tr("🎁 اتسجلت إحالتك، وأهلاً بيك في إحالاتي."))
    if not profile.get("language"):
        ask_language(chat_id)
        return
    if gate_blocks(chat_id, tg_user, fresh=True):
        return
    if claim_listing:
        claim_from_app(chat_id, tg_user, claim_listing)
        return
    maybe_task_notice(chat_id, profile)
    show_menu(chat_id, tg_user)


# ---------------------------------------------------------------- reward loop
def start_claim(chat_id, message_id, listing_id, tg_user):
    """The member pressed «تم»: ask for the proof."""
    _claim_prompt(chat_id, tg_user, listing_id, message_id)


def claim_from_app(chat_id, tg_user, listing_id):
    """The member came from the app's «ابعت الإثبات» button.

    Same checks and the same words as the button inside the bot, so a member who
    arrives either way is asked for the proof exactly once and in the same way."""
    try:
        uuid.UUID(str(listing_id))
    except (ValueError, TypeError):
        send(chat_id, tr("الإعلان ده مش موجود خلاص."), [back_row()] + [webapp_row()])
        return
    _claim_prompt(chat_id, tg_user, str(listing_id), None)


def _claim_prompt(chat_id, tg_user, listing_id, message_id=None):
    """Ask for the proof, either on the message the member tapped or on a new one."""
    say = (lambda text, kb=None: edit(chat_id, message_id, text, kb)) if message_id \
        else (lambda text, kb=None: send(chat_id, text, kb))
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        row = store.listing(listing_id)
    except StoreError:
        row = None
    if not row:
        say(tr("الإعلان ده مش موجود خلاص."), [back_row()])
        return
    if row.get("owner_id") == profile["id"]:
        say(tr("ده إعلانك انت."), [back_row()])
        return
    if row.get("status") != "active":
        say(tr("الإعلان ده %s دلوقتي.") % STATUS_LABEL.get(row.get("status"), ""), [back_row()])
        return
    if store.has_claim(profile["id"], listing_id):
        say(tr("انت بعت إثبات على الإعلان ده قبل كده."), [back_row()])
        return
    SESSIONS[chat_id] = {"step": "proof", "listing_id": listing_id}
    send(chat_id,
         tr("📝 <b>ابعت الإثبات</b> على «%s»\n\n"
         "اكتب اللي عملته (مثال: انضميت باسم @username واستنيت الموافقة)، أو ابعت لينك، "
         "أو ابعت صورة سكرين شوت.\n\n"
         "أول ما تبعت، صاحب الإعلان هيوصله إشعار ويوافق أو يرفض.\n\n"
         "⏰ صاحب الإعلان عنده ٢٤ ساعة يراجع، وبعدها بيتوافق تلقائي.")
         % html.escape(row.get("title") or ""),
         [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])


VERIFY = {"chat": {}}   # listing id -> (chat id or None, when it was resolved)
VERIFY_TTL = 1800


def verify_chat_for(listing):
    """The chat id behind an ad when the bot is an administrator there, else None.

    Resolved once per listing every half hour, not once per claim, so a busy ad
    never turns into a stream of getChat/getChatMember calls."""
    lid = (listing or {}).get("id")
    if not lid:
        return None
    now = time.time()
    cached = VERIFY["chat"].get(lid)
    if cached and now - cached[1] < VERIFY_TTL:
        return cached[0]
    try:
        cid = refresh_chat(listing)
    except Exception as exc:
        log.error("verify: could not resolve the chat for listing %s: %s", lid, exc)
        cid = None
    VERIFY["chat"][lid] = (cid, now)
    return cid


def auto_verify_claim(listing, tg_user):
    """Ask Telegram whether the member is really inside the ad's channel or group.

    Returns (status, chat, detail) with status 'member' or 'not_member', or None when
    there is nothing to check: a bot ad, an ad with no channel link, or a bot that is
    not an administrator there -- Telegram gives no answer then, and the proof stays
    a photo. One getChatMember for the member and nothing else."""
    if (listing or {}).get("type") not in ("channel", "group"):
        return None
    tg_id = (tg_user or {}).get("id")
    if not tg_id:
        return None
    cid = verify_chat_for(listing)
    if not cid:
        return None
    member = call("getChatMember", chat_id=cid, user_id=tg_id)
    if member is None:
        return None
    status = (member or {}).get("status")
    ok = status in ("member", "administrator", "creator") or (
        status == "restricted" and bool((member or {}).get("is_member")))
    return ("member" if ok else "not_member", str(cid), status)


def notify_admins(text, keyboard=None):
    """Tell the bot's administrator something that needs a person."""
    try:
        row = store.admin_telegram_id()
    except StoreError as exc:
        log.error("admin_telegram_id failed: %s", exc)
        return False
    tg = (row or {}).get("telegram_id") if isinstance(row, dict) else row
    if not tg:
        return False
    send(tg, text, keyboard)
    return True


TICKET_KINDS = {"ad": "إعلان", "points": "نقاط", "proof": "إثبات",
                "app": "التطبيق", "other": "حاجة تانية"}


def ticket_kind_word(kind):
    return tr(TICKET_KINDS.get(kind, "حاجة تانية"))


def tickets_sweep(limit=20):
    """Hand the administrator the «عندي مشكلة» tickets the app wrote.

    One message per member with however many tickets they have open, then the
    queue is marked so the same member is not reported twice."""
    try:
        rows = store.tickets_due(limit=limit)
    except StoreError as exc:
        log.error("tickets_due failed: %s", exc)
        return 0
    told = 0
    for row in rows or []:
        kinds = ", ".join(ticket_kind_word(k.strip())
                          for k in str(row.get("kinds") or "").split(",") if k.strip())
        name = row.get("display_name") or ""
        code = row.get("member_code")
        text = tr("📨 <b>تذكرة جديدة من التطبيق</b>\n\n"
                  "العضو: %s · المعرف %s\nالنوع: %s\nعدد التذاكر المفتوحة: <b>%s</b>\n\n"
                  "آخر اللي كتبه:\n%s") % (
            html.escape(name), code_text(code) if code else "—", kinds or "—",
            _num(row.get("open_count") or 0), html.escape(str(row.get("newest") or "")[:600]))
        if notify_admins(text):
            try:
                store.ticket_mark(row.get("user_id"))
            except StoreError as exc:
                log.error("ticket_mark failed for %s: %s", row.get("user_id"), exc)
            told += 1
    if told:
        log.info("ticket sweep: %s member(s) reported", told)
    return told


def submit_proof(chat_id, tg_user, text, photo_file_id=None):
    session = SESSIONS.get(chat_id) or {}
    listing_id = session.get("listing_id")
    if not listing_id:
        return False
    profile = get_profile(chat_id, tg_user)
    if not profile:
        SESSIONS.pop(chat_id, None)
        return True
    proof = (text or "").strip()
    image = None
    if photo_file_id:
        image = "tg:%s" % photo_file_id
        if not proof:
            proof = tr("صورة إثبات مبعوتة على تيليجرام")
        else:
            proof = proof + tr(" (ومعاها صورة)")
    if len(proof) < 2:
        send(chat_id, tr("اكتب الإثبات أو ابعت صورة، لو سمحت."))
        return True
    try:
        claim = store.create_claim(profile["id"], listing_id, proof[:1000], image)
    except StoreError as exc:
        log.error("create_claim failed: %s", exc)
        msg = str(exc)
        if "already claimed" in msg:
            hint = tr("انت بعت إثبات على الإعلان ده قبل كده.")
        elif "listing not active" in msg:
            hint = tr("الإعلان ده اتقفل خلاص.")
        elif "listing is full" in msg:
            hint = tr("الإعلان ده خلص، عدد الأشخاص المطلوب اتكمل خلاص.")
        elif "own listing" in msg:
            hint = tr("ده إعلانك انت.")
        elif "banned" in msg:
            hint = tr("حسابك موقوف، كلّم مسؤول الموقع.")
        else:
            hint = tr("مش قادر أسجل الإثبات دلوقتي. جرّب تاني.")
        send(chat_id, "⚠️ " + hint, [back_row()])
        SESSIONS.pop(chat_id, None)
        return True
    SESSIONS.pop(chat_id, None)
    # Ask Telegram itself whether the member is there, and keep the answer with the
    # claim so the owner reads a verdict instead of a screenshot.
    try:
        listing = store.listing(listing_id)
    except StoreError as exc:
        log.error("could not read listing %s for the check: %s", listing_id, exc)
        listing = None
    check = None
    if listing:
        try:
            check = auto_verify_claim(listing, tg_user)
        except Exception as exc:
            log.error("auto verify failed for claim %s: %s", claim.get("id"), exc)
    if check:
        status, chat, detail = check
        try:
            store.set_claim_check(claim["id"], status, chat, detail)
            claim["check_status"] = status
            log.info("claim %s: telegram check -> %s (%s in %s)",
                     claim.get("id"), status, detail, chat)
        except StoreError as exc:
            log.error("could not store the check for claim %s: %s", claim.get("id"), exc)
    paid = False
    if claim.get("check_status") == "member" and int(limits.get("verify_auto_pay") or 0) == 1:
        try:
            store.auto_approve_now(claim["id"])
            paid = True
            log.info("claim %s paid on the spot: the check passed and verify_auto_pay is on",
                     claim.get("id"))
        except StoreError as exc:
            log.error("instant pay failed for claim %s: %s", claim.get("id"), exc)
    if claim.get("check_status") == "not_member":
        notify_admins(tr("⚠️ <b>إثبات محتاج مراجعة</b>\n\n"
                         "الإعلان: «%s»\n"
                         "العضو: %s (#%s)\n"
                         "فحص تيليجرام: مش موجود في المكان المطلوب (%s).\n"
                         "الإثبات: %s")
                      % (html.escape(listing.get("title") if listing else ""),
                         html.escape(profile.get("display_name") or tr("عضو")),
                         profile.get("member_code") or "-",
                         html.escape(str(claim.get("check_chat") or "")),
                         html.escape((claim.get("proof_text") or "")[:300])))
    send(chat_id, claim_received_text(claim, paid=paid), claim_received_keyboard())
    notify_new_claim(claim, profile)
    return True


def claim_received_text(claim=None, paid=False):
    """The confirmation a member gets the moment their proof is stored."""
    status = (claim or {}).get("check_status")
    if paid:
        return tr("✅ <b>اتحققنا من المهمة واتقبلت على طول</b>\n\n"
                  "لقيتك فعلاً في المكان المطلوب على تيليجرام، فالمكافأة اتحولت لرصيدك.")
    if status == "member":
        return tr("✅ <b>وصلنا إثباتك واتحققنا منه</b>\n\n"
                  "لقيتك فعلاً في المكان المطلوب على تيليجرام. صاحب الإعلان عنده ٢٤ ساعة يراجع، "
                  "ولو مامراجعش بيتوافق تلقائيًا والنقاط بتنزل في رصيدك.")
    if status == "not_member":
        return tr("📥 <b>وصلنا إثباتك</b>\n\n"
                  "الفحص التلقائي مالقاش حسابك جوه المكان المطلوب، فطلبك اتحول لمراجعة المسؤول "
                  "بدل الموافقة التلقائية.")
    return tr("✅ <b>وصلنا إثباتك</b>\n\nهيتم مراجعته خلال ٢٤ ساعة، وهنبلغك بالنتيجة. "
              "ولو صاحب الإعلان مامراجعش خلال ٢٤ ساعة، الطلب بيتوافق تلقائيًا والنقاط بتنزل في رصيدك.")


def claim_received_keyboard():
    return [[{"text": tr("💰 رصيدي"), "callback_data": "balance"}], webapp_row(), back_row()]


def claim_accepted_text(title, reward):
    """The notice a member gets when the owner approves their proof."""
    return tr("🎉 <b>اتقبل إثباتك</b> على «%s»\n\nاتضاف لرصيدك <b>%s نقطة</b>.") % (title, reward)


def claim_accepted_keyboard():
    return [[{"text": tr("💰 رصيدي"), "callback_data": "balance"}]]


def notify(user_id, text, keyboard=None, photo=None):
    """Send to a member's Telegram and log the outcome, so a miss is never silent."""
    if not user_id:
        return False
    try:
        tg = store.telegram_id_for(user_id)
    except StoreError as exc:
        log.error("notify: could not look up a Telegram id for %s: %s", user_id, exc)
        return False
    if not tg:
        log.info("notify: profile %s has no Telegram link, nothing sent", user_id)
        return False
    previous = current_lang()
    try:
        recipient = store.profile(user_id) or {}
        set_lang(recipient.get("language"))
    except StoreError as exc:
        log.error("notify: could not read the recipient's language: %s", exc)
    result = send_photo(tg, photo, text, keyboard) if photo else send(tg, text, keyboard)
    set_lang(previous)
    if not result:
        log.warning("notify: sending to %s (profile %s) failed", tg, user_id)
        return False
    return True


def notify_new_claim(claim, profile):
    """Tell the listing owner, in Telegram, with the two buttons that decide it."""
    try:
        listing = store.listing(claim["listing_id"])
    except StoreError:
        listing = None
    if not listing:
        return
    name = html.escape(profile.get("display_name") or tr("عضو"))
    caption = (tr("📥 <b>إثبات جديد على «%s»</b>\n\n"
               "من: <b>%s</b>\n"
               "الإثبات: %s\n\n"
               "المكافأة: %s نقطة (محجوزة بالفعل).\n"
               "لو الإثبات صح، وافق والنقاط هتنزل في رصيده على طول.")
               % (html.escape(listing.get("title") or ""), name,
                  html.escape((claim.get("proof_text") or "")[:600]),
                  listing.get("reward_points", 0)))
    status = claim.get("check_status") or ""
    if status == "member":
        caption += "\n" + tr("🔎 فحص تيليجرام: العضو موجود في القناة/الجروب (تم التحقق تلقائيًا).")
    elif status == "not_member":
        caption += "\n" + tr("⚠️ فحص تيليجرام: العضو مش موجود في القناة/الجروب — راجع الإثبات "
                              "قبل الموافقة. (الموافقة التلقائية متوقفة على الطلب ده)")
    kb = [[{"text": tr("✅ موافقة"), "callback_data": "rvok:%s" % claim["id"]},
           {"text": tr("❌ رفض"), "callback_data": "rvno:%s" % claim["id"]}]]
    image = claim.get("proof_image_path") or ""
    delivered = notify(listing.get("owner_id"), caption, kb,
                       photo=image[3:] if image.startswith("tg:") else None)
    log.info("claim %s on listing %s: owner notification %s",
             claim.get("id"), claim.get("listing_id"), "sent" if delivered else "not delivered")
    if not delivered:
        tg = store.telegram_id_for(profile["id"])
        if tg:
            send(tg, tr("ℹ️ اتسجل إثباتك، بس صاحب الإعلان مش متوصل بالبوت دلوقتي فمش هيوصله إشعار — "
                     "الطلب ظاهر له على الموقع وهيتراجع من هناك."))


# ------------------------------------------------------- paid promo packages
PROMO_LABEL = {"pending": "مستني المراجعة", "approved": "اتوافق — مستني الدفع",
               "paid": "مدفوع ✅", "rejected": "مرفوض"}


def promo_admin_chats():
    """Telegram ids of the site admins: the people who approve promo orders."""
    try:
        return store.admin_telegram_ids() or []
    except StoreError as exc:
        log.error("promo: admin lookup failed: %s", exc)
        return []


def promo_pay_info():
    try:
        return store.promo_payment_info() or {}
    except StoreError as exc:
        log.error("promo: payment info lookup failed: %s", exc)
        return {}


def promo_summary(row):
    return (tr("القناة: <b>%s</b>") % html.escape(row.get("channel_name") or "")
            + "\n" + tr("الباقة: %s مشترك") % row.get("package_size")
            + "\n" + tr("السعر: %s دولار") % row.get("price_usd"))


def promo_pay_block(info=None):
    """The wallet, the network and the warning, straight from app_settings."""
    info = info if info is not None else promo_pay_info()
    net = (info or {}).get("network") or ""
    wallet = (info or {}).get("wallet") or ""
    note = (info or {}).get("note") or ""
    lines = []
    if net:
        lines.append("⚠️ " + tr("ابعت USDT على شبكة %s بس — أي شبكة تانية الفلوس بتضيع.") % net)
        lines.append(tr("الشبكة: %s") % html.escape(net))
    if wallet:
        lines.append(tr("العنوان: <code>%s</code>") % html.escape(wallet))
    if note:
        lines.append(html.escape(note))
    return "\n".join(lines)


def promo_admin_card(row, status=None):
    status = status or row.get("status")
    text = ("📦 <b>طلب باقة ترويج</b>\n\n"
            + promo_summary(row) + "\n"
            + html.escape(row.get("channel_link") or "") + "\n")
    contact = row.get("contact")
    if contact:
        text += "تواصل: " + html.escape(contact) + "\n"
    text += "\nالحالة: <b>" + PROMO_LABEL.get(status, status or "") + "</b>"
    if status == "rejected" and row.get("reject_reason"):
        text += "\nالسبب: " + html.escape(row["reject_reason"])
    return text


def promo_admin_buttons(row, status=None):
    status = status or row.get("status")
    oid = row.get("id")
    if status == "pending":
        return [[{"text": "✅ موافقة", "callback_data": "promo:ok:%s" % oid},
                 {"text": "❌ رفض", "callback_data": "promo:noreason:%s" % oid}]]
    if status == "approved":
        return [[{"text": "💰 تم استلام الدفع", "callback_data": "promo:paid:%s" % oid}]]
    return None


# The four reasons an admin picks from, so a rejection never needs typing. The
# phrase itself is what gets stored, which keeps the admin card readable and
# lets the customer read it in their own language.
PROMO_REASONS = [
    ("photo", "الصورة/الإثبات مش واضح"),
    ("join", "الحساب مش دخل القناة"),
    ("dup", "إثبات مكرر"),
    ("missing", "البيانات الناقصة"),
]


def promo_reason_buttons(oid):
    rows = [[{"text": tr(text), "callback_data": "promo:rx:%s:%s" % (oid, code)}]
            for code, text in PROMO_REASONS]
    rows.append([{"text": tr("✍️ سبب تاني (اكتب)"), "callback_data": "promo:rxt:%s" % oid}])
    rows.append([{"text": tr("↩️ رجوع"), "callback_data": "promo:back:%s" % oid}])
    return rows


def promo_customer_text(row):
    status = row.get("status")
    summary = promo_summary(row)
    if status == "approved":
        pay = promo_pay_block()
        if not (promo_pay_info() or {}).get("note"):
            pay += "\n" + tr("بعد التحويل ابعتلنا صورة التحويل (TxID) وهنأكد الطلب يدويًا.")
        return tr("✅ <b>اتوافق على طلب الباقة</b>\n\n%s\n\n%s") % (summary, pay)
    if status == "paid":
        return (tr("💰 <b>اتأكد دفعك — شكرًا!</b>\n\n%s\n\n"
                   "هيبدأ عرض قناتك على %s مشترك في أقرب وقت.")
                % (summary, row.get("package_size")))
    reason = html.escape(tr(row.get("reject_reason") or ""))
    return (tr("❌ <b>طلب الباقة اترفض</b>\n\n%s\n\n%s")
            % (summary, reason or tr("لو حابب تعرف السبب، كلّمنا هنا.")))


def promo_text_for(row):
    """Build the customer message in their own language, not the caller's."""
    previous = current_lang()
    try:
        try:
            set_lang((store.profile(row.get("user_id")) or {}).get("language"))
        except StoreError:
            pass
        return promo_customer_text(row)
    finally:
        set_lang(previous)


def promo_sweep():
    """New orders go to the admin, decisions go to the customer. Returns (admin, customer) counts."""
    try:
        rows = store.promo_orders_to_notify() or []
    except StoreError as exc:
        log.error("promo_orders_to_notify failed: %s", exc)
        return 0, 0
    if not rows:
        return 0, 0
    admins = promo_admin_chats()
    told_admin = told_customer = 0
    for row in rows:
        oid = row.get("id")
        status = row.get("status")
        if status == "pending" and not row.get("admin_notified_at"):
            if not admins:
                log.warning("promo order %s: no admin has a Telegram link, nobody was told", oid)
                continue
            text = promo_admin_card(row)
            kb = promo_admin_buttons(row)
            delivered = False
            for tg in admins:
                if send(tg, text, kb):
                    delivered = True
            if delivered:
                store.mark_promo_notified(oid, "admin")
                told_admin += 1
            else:
                log.warning("promo order %s: admin notification failed", oid)
        elif status in ("approved", "rejected", "paid") and not row.get("customer_notified_at"):
            delivered = notify(row.get("user_id"), promo_text_for(row))
            if not delivered:
                log.info("promo order %s: customer %s has no Telegram link; the decision shows on the site",
                         oid, row.get("user_id"))
            store.mark_promo_notified(oid, "customer")
            told_customer += 1
    return told_admin, told_customer


def promo_decide(cb, parts, chat_id, message_id, tg_user):
    """The admin's three buttons: approve, reject, mark paid."""
    cb_id = cb["id"]
    action = parts[1] if len(parts) > 1 else ""
    oid = parts[2] if len(parts) > 2 else ""
    if tg_user.get("id") not in promo_admin_chats():
        answer_cb(cb_id, "الطلب ده للإدارة بس.", alert=True)
        return
    if not oid:
        answer_cb(cb_id)
        return
    try:
        row = store.promo_order(oid)
    except StoreError as exc:
        log.error("promo: could not read order %s: %s", oid, exc)
        answer_cb(cb_id, "مش قدرت أقرأ الطلب، جرّب تاني.", alert=True)
        return
    if not row:
        answer_cb(cb_id, "الطلب مش موجود.", alert=True)
        return
    status = row.get("status")
    if action == "noreason":
        if status not in ("pending", "approved"):
            answer_cb(cb_id, "الطلب ده اتقرر خلاص.", alert=True)
            return
        answer_cb(cb_id)
        edit(chat_id, message_id, promo_admin_card(row) + "\n\n" + tr("اختار سبب الرفض:"),
             promo_reason_buttons(oid))
        return
    if action == "back":
        answer_cb(cb_id)
        edit(chat_id, message_id, promo_admin_card(row), promo_admin_buttons(row))
        return
    if action == "rxt":
        if status not in ("pending", "approved"):
            answer_cb(cb_id, "الطلب ده اتقرر خلاص.", alert=True)
            return
        answer_cb(cb_id)
        SESSIONS[chat_id] = {"step": "promo_reason", "order": oid}
        edit(chat_id, message_id,
             promo_admin_card(row) + "\n\n" + tr("اكتب سبب الرفض في رسالة واحدة، وأنا هبعته للعميل."), None)
        return
    if action == "ok":
        if status != "pending":
            answer_cb(cb_id, "الطلب ده اتقرر خلاص.", alert=True)
            return
        new_status, note, reply = "approved", None, "اتوافق ✅"
    elif action in ("no", "rx"):
        if status not in ("pending", "approved"):
            answer_cb(cb_id, "الطلب ده اتقرر خلاص.", alert=True)
            return
        code = parts[3] if len(parts) > 3 else ""
        note = dict(PROMO_REASONS).get(code) or "مرفوض من الإدارة"
        new_status, reply = "rejected", "اترفض ❌"
    elif action == "paid":
        if status not in ("approved", "paid"):
            answer_cb(cb_id, "الطلب لسه مااتوافقش.", alert=True)
            return
        new_status, note, reply = "paid", None, "اتسجل الدفع 💰"
    else:
        answer_cb(cb_id)
        return
    try:
        updated = store.set_promo_order_status(oid, new_status, note) or row
    except StoreError as exc:
        log.error("promo: setting %s on order %s failed: %s", new_status, oid, exc)
        answer_cb(cb_id, "التحديث فشل، جرّب تاني.", alert=True)
        return
    answer_cb(cb_id, reply)
    log.info("promo order %s -> %s (admin %s)", oid, new_status, tg_user.get("id"))
    edit(chat_id, message_id, promo_admin_card(updated, new_status), promo_admin_buttons(updated, new_status))
    promo_sweep()


def promo_reject_typed(chat_id, tg_user, oid, reason):
    """The admin typed a reason: reject with it, in the same shape as the buttons."""
    try:
        row = store.promo_order(oid) if oid else None
    except StoreError as exc:
        log.error("promo: could not read order %s: %s", oid, exc)
        row = None
    if not row:
        send(chat_id, tr("الطلب مش موجود."))
        return
    if row.get("status") not in ("pending", "approved"):
        send(chat_id, tr("الطلب ده اتقرر خلاص."))
        return
    try:
        store.set_promo_order_status(oid, "rejected", reason)
    except StoreError as exc:
        log.error("promo: rejecting %s failed: %s", oid, exc)
        send(chat_id, tr("التحديث فشل، جرّب تاني."))
        return
    log.info("promo order %s -> rejected with a typed reason (admin %s)", oid, tg_user.get("id"))
    send(chat_id, tr("اترفض ❌ — والسبب: %s") % html.escape(reason))
    promo_sweep()


def show_inbox(chat_id, message_id, tg_user):
    """Every claim on the owner's listings that is waiting for a decision."""
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        rows = store.pending_claims(profile["id"])
    except StoreError as exc:
        log.error("pending_claims failed: %s", exc)
        rows = []
    if not rows:
        edit(chat_id, message_id, tr("📥 مفيش إثباتات مستنية منك دلوقتي."), [[{"text": tr("🔙 رصيدي"), "callback_data": "balance"}]])
        return
    lines, kb = [], []
    for r in rows:
        lines.append(tr("• <b>%s</b> على «%s» · %s نقطة\n   %s")
                     % (html.escape(r.get("display_name") or tr("عضو")), html.escape(r.get("title") or ""),
                        r.get("reward_points", 0), html.escape((r.get("proof_text") or "")[:160])))
        if r.get("listing_status") == "paused":
            lines[-1] += tr("\n   ⏸️ الإعلان موقوف — شغّله الأول عشان تقدر توافق.")
        kb.append([{"text": "✅ %s" % (r.get("display_name") or "")[:20], "callback_data": "rvok:%s" % r["id"]},
                   {"text": "❌", "callback_data": "rvno:%s" % r["id"]}])
    kb.append([{"text": tr("🔙 رصيدي"), "callback_data": "balance"}])
    edit(chat_id, message_id, tr("📥 <b>الطلبات المستنية</b>\n\n") + "\n\n".join(lines), kb)


def review(chat_id, message_id, claim_id, tg_user, approve):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        claim = store.claim(claim_id)
    except StoreError as exc:
        log.error("claim failed: %s", exc)
        claim = None
    if not claim or claim.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الطلب ده مش على إعلانك."), [back_row()])
        return
    if claim.get("status") != "pending_review":
        edit(chat_id, message_id, tr("الطلب ده اتحسم قبل كده (%s).") % CLAIM_LABEL.get(claim.get("status"), ""),
             [back_row()])
        return
    name = html.escape(claim.get("display_name") or tr("العضو"))
    title = html.escape(claim.get("title") or "")
    if approve and claim.get("listing_status") == "paused":
        # pausing an ad refunds the reward it was holding, so approving now can
        # only fail: offer the one tap that makes the approval possible instead
        edit(chat_id, message_id,
             tr("⏸️ <b>الإعلان «%s» موقوف</b>\n\n"
                "المكافأة مش محجوزة على إعلان موقوف، فمش هينفع أحوّل النقاط دلوقتي. "
                "شغّل الإعلان الأول، وبعدها الموافقة بتنفع عادي.") % title,
             [[{"text": tr("▶️ شغّل الإعلان"), "callback_data": "mtoggle:%s" % claim.get("listing_id")}],
              [{"text": tr("🔙 رصيدي"), "callback_data": "balance"}]])
        return
    if not approve:
        try:
            store.reject_claim(claim_id, profile["id"], tr("اترفض من صاحب الإعلان"))
        except StoreError as exc:
            log.error("reject_claim failed: %s", exc)
            edit(chat_id, message_id, tr("⚠️ مش قادر أرفض الطلب دلوقتي. جرّب تاني."), [back_row()])
            return
        edit(chat_id, message_id,
             tr("❌ <b>رفضت إثبات %s</b> على «%s»\n\n"
             "المكافأة لسه محجوزة على الإعلان، ولسه ممكن عضو تاني يستلمها. "
             "لو عايز ترجّع النقاط لرصيدك، امسح الإعلان من «رصيدي».")
             % (name, title), [[{"text": tr("🔙 رصيدي"), "callback_data": "balance"}]])
        notify(claim["claimant_id"],
               tr("❌ <b>اترفض إثباتك</b> على «%s»\n\nلو شايف إن ده غلط، كلّم صاحب الإعلان.") % title,
               [[{"text": tr("🧾 مطالباتي"), "callback_data": "myclaims"}]])
        return
    try:
        store.approve_claim(claim_id, profile["id"])
    except StoreError as exc:
        log.error("approve_claim failed: %s", exc)
        msg = str(exc)
        if "reward not held" in msg:
            hint = tr("المكافأة مش محجوزة على الإعلان ده، فمش هينفع أحوّلها.")
        elif "owner balance" in msg:
            hint = tr("رصيدك مش كافي لتغطية المكافأة.")
        else:
            hint = tr("مش قادر أوافق على الطلب دلوقتي. جرّب تاني.")
        edit(chat_id, message_id, "⚠️ " + hint, [back_row()])
        return
    reward = claim.get("reward_points") or 0
    fresh = store.profile(profile["id"]) or profile
    edit(chat_id, message_id,
         tr("✅ <b>وافقت على إثبات %s</b> على «%s»\n\n"
         "اتحول <b>%s نقطة</b> من رصيدك المحجوز ليه.\nرصيدك دلوقتي: <b>%s</b> نقطة")
         % (name, title, reward, fresh.get("points", 0)),
         [[{"text": tr("📥 المستني"), "callback_data": "inbox"}, {"text": tr("🔙 رصيدي"), "callback_data": "balance"}]])
    notify(claim["claimant_id"],
           claim_accepted_text(title, reward),
           claim_accepted_keyboard())
    first_task_notice(claim["claimant_id"], claim_id)


def show_my_claims(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        rows = store.my_claims(profile["id"])
    except StoreError as exc:
        log.error("my_claims failed: %s", exc)
        rows = []
    if not rows:
        edit(chat_id, message_id,
             tr("🧾 لسه مابعتش أي إثبات.\n\nافتح قسم، اختار إعلان، وابعت إثباتك."),
             [[{"text": tr("📣 قنوات"), "callback_data": "list:channel:0"}], back_row()])
        return
    lines = []
    for r in rows[:12]:
        lines.append(tr("• %s — <b>%s</b>\n   %s · %s نقطة")
                     % (html.escape(r.get("title") or ""), CLAIM_LABEL.get(r.get("status"), r.get("status")),
                        TYPE_LABEL.get(r.get("type"), ""), r.get("reward_points", 0)))
        if r.get("status") == "pending_review" and r.get("listing_status") == "paused":
            lines[-1] += tr("\n   ⏸️ الإعلان موقوف دلوقتي — الاستلام مش هيتم لحد ما صاحبه يرجّعه.")
    edit(chat_id, message_id, tr("🧾 <b>مطالباتي</b>\n\n") + "\n\n".join(lines),
         [[{"text": tr("🔙 رصيدي"), "callback_data": "balance"}], back_row()])


# ---------------------------------------------------------------- owner edits
def boost_title(kind):
    return tr("📌 تثبيت في TOP") if kind == "pin" else tr("⭐ إعلان مميز")


def boost_until(value):
    """A timestamp from the database as an aware datetime, or None."""
    if isinstance(value, datetime.datetime):
        dt = value
    else:
        try:
            dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    return dt


def live_boosts(listing_id):
    """The boosts that are still running on one ad: {kind: datetime}."""
    try:
        rows = store.ad_boosts(listing_id) or {}
    except Exception as exc:
        log.warning("boost read failed for %s: %s", listing_id, exc)
        return {}
    now = datetime.datetime.now(datetime.timezone.utc)
    live = {}
    for kind, until in rows.items():
        dt = boost_until(until)
        if dt and dt > now:
            live[kind] = dt
    return live


def boost_line(kind, until):
    label = tr("📌 مثبت لحد %s") if kind == "pin" else tr("⭐ مميز لحد %s")
    return label % until.astimezone(CAIRO).strftime("%Y-%m-%d")


def show_boost(chat_id, message_id, listing_id, kind, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        row = store.listing(listing_id)
    except StoreError:
        row = None
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    if row.get("status") != "active":
        edit(chat_id, message_id, tr("الإعلان ده مش شغال، شغّله الأول وبعدين اعمل الترقية."),
             [[{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}]])
        return
    if kind in live_boosts(listing_id):
        edit(chat_id, message_id, tr("الترقية دي شغالة عندك بالفعل."),
             [[{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}]])
        return
    try:
        prices = (store.ad_boost_prices() or {}).get(kind) or {}
    except Exception as exc:
        log.warning("boost prices read failed: %s", exc)
        prices = {}
    if not prices:
        edit(chat_id, message_id, tr("مش قادر أنفّذ الترقية دلوقتي. جرّب تاني."), [back_row()])
        return
    fresh = store.profile(profile["id"]) or profile
    if kind == "pin":
        text = tr("📌 <b>تثبيت في TOP</b>\n\nإعلانك بيظهر في شريط مثبت فوق قايمة TOP.\n"
                  "رصيدك: <b>%s</b> نقطة.\n\nاختار المدة:") % _num(fresh.get("points") or 0)
    else:
        text = tr("⭐ <b>إعلان مميز</b>\n\nإعلانك بيظهر بإطار مميز في القايمة.\n"
                  "رصيدك: <b>%s</b> نقطة.\n\nاختار المدة:") % _num(fresh.get("points") or 0)
    kb = []
    for days in sorted(int(d) for d in prices):
        label = tr("يوم · %s نقطة") if days == 1 else tr("أسبوع · %s نقطة")
        kb.append([{"text": label % _num(prices.get(str(days)) or 0),
                    "callback_data": "boostbuy:%s:%s:%s" % (listing_id, kind, days)}])
    kb.append([{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}])
    edit(chat_id, message_id, text, kb)


def boost_error_text(err):
    """The member-facing reason a boost was refused."""
    if err == "already":
        return tr("الترقية دي شغالة عندك بالفعل.")
    if err == "not_active":
        return tr("الإعلان ده مش شغال، شغّله الأول وبعدين اعمل الترقية.")
    if err == "not_yours":
        return tr("الإعلان ده مش بتاعك.")
    if err == "missing":
        return tr("الإعلان ده مش موجود.")
    if err == "kind":
        return tr("نوع الترقية مش معروف.")
    if err == "days":
        return tr("المدة دي مش متاحة.")
    return tr("مش قادر أنفّذ الترقية دلوقتي. جرّب تاني.")


def do_boost_buy(chat_id, message_id, listing_id, kind, days, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 0
    if days <= 0:
        edit(chat_id, message_id, tr("المدة دي مش متاحة."),
             [[{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}]])
        return
    try:
        out = store.buy_ad_boost(profile["id"], listing_id, kind, days) or {}
    except StoreError as exc:
        log.warning("boost buy failed for listing %s: %s", listing_id, exc)
        edit(chat_id, message_id, tr("مش قادر أنفّذ الترقية دلوقتي. جرّب تاني."),
             [[{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}]])
        return
    back = [[{"text": tr("🔙 إدارة الإعلان"), "callback_data": "manage:%s" % listing_id}],
            [{"text": tr("💰 رصيدي"), "callback_data": "balance"}]]
    if not out.get("ok"):
        err = out.get("error")
        if err == "points":
            edit(chat_id, message_id,
                 tr("رصيدك مش كافي. المطلوب %s نقطة والمتاح %s نقطة.")
                 % (_num(out.get("need") or 0), _num(out.get("balance") or 0)), back)
            return
        edit(chat_id, message_id, boost_error_text(err), back)
        return
    until = boost_until(out.get("until"))
    log.info("boost: %s bought %s/%s days for listing %s", profile["id"], kind, days, listing_id)
    edit(chat_id, message_id,
         tr("✅ <b>%s اتفعّل</b>\n\nاتخصم <b>%s</b> نقطة من رصيدك.\n"
            "رصيدك دلوقتي: <b>%s</b> نقطة.\nشغال لحد <b>%s</b>.")
         % (boost_title(kind), _num(out.get("points") or 0),
            _num(out.get("balance") or 0),
            until.astimezone(CAIRO).strftime("%Y-%m-%d") if until else "—"), back)


def show_manage(chat_id, message_id, listing_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        row = store.listing(listing_id)
    except StoreError:
        row = None
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    text = (tr("⚙️ <b>%s</b>\n\n"
            "النوع: %s\nالحالة: %s\nالمكافأة: %s نقطة (مش قابلة للتعديل)\n"
            "المحجوز على الإعلان: %s نقطة\nاللينك: %s\n\nالمطلوب: %s")
            % (html.escape(row.get("title") or ""), TYPE_LABEL.get(row.get("type"), ""),
               STATUS_LABEL.get(row.get("status"), row.get("status")), row.get("reward_points", 0),
               row.get("held_points", 0), html.escape(row.get("telegram_ref") or ""),
               html.escape(row.get("required_action") or "")))
    kb = [[{"text": tr("✏️ تعديل الاسم"), "callback_data": "medit:%s:title" % listing_id},
           {"text": tr("📝 تعديل الوصف"), "callback_data": "medit:%s:action" % listing_id}],
          [{"text": tr("🔗 تعديل اللينك"), "callback_data": "medit:%s:ref" % listing_id}]]
    if row.get("status") in ("active", "paused") and not row.get("is_permanent"):
        if row.get("status") == "active":
            kb.append([{"text": tr("⏸️ إيقاف مؤقت"), "callback_data": "mtoggle:%s" % listing_id}])
        else:
            kb.append([{"text": tr("▶️ تشغيل تاني"), "callback_data": "mtoggle:%s" % listing_id}])
    boosts = live_boosts(listing_id)
    if boosts:
        text += "\n\n" + "\n".join(boost_line(k, v) for k, v in boosts.items())
    if row.get("status") == "active":
        if "pin" not in boosts:
            kb.append([{"text": tr("📌 ثبّت في TOP"), "callback_data": "boost:%s:pin" % listing_id}])
        if "feature" not in boosts:
            kb.append([{"text": tr("⭐ إعلان مميز"), "callback_data": "boost:%s:feature" % listing_id}])
    kb.append([{"text": tr("👥 المستلمون"), "callback_data": "recv:%s" % listing_id}])
    if row.get("is_permanent"):
        text += tr("\n\n🔒 ده إعلان دائم، مش بيتوقف ولا بيتمسح.")
    elif row.get("status") != "completed":
        kb.append([{"text": tr("🗑️ حذف الإعلان"), "callback_data": "mdel:%s" % listing_id}])
    kb.append([{"text": tr("🔙 رصيدي"), "callback_data": "balance"}])
    edit(chat_id, message_id, text, kb)


EDIT_FIELDS = {
    "title": (tr("اسم الإعلان"), 2, 80),
    "action": (tr("الوصف / المطلوب من العضو"), 2, 200),
    "ref": (tr("لينك القناة أو الجروب أو البوت"), 3, 200),
}


def ask_edit(chat_id, message_id, listing_id, field, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    row = store.listing(listing_id)
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    label, lo, hi = EDIT_FIELDS.get(field, (tr("القيمة"), 1, 200))
    current = {"title": row.get("title"), "action": row.get("required_action"), "ref": row.get("telegram_ref")}.get(field)
    SESSIONS[chat_id] = {"step": "edit", "listing_id": listing_id, "field": field}
    send(chat_id, tr("✏️ اكتب <b>%s</b> الجديد (من %s لـ %s حرف).\n\nالحالي: <code>%s</code>")
         % (label, lo, hi, html.escape(str(current or ""))),
         [[{"text": tr("إلغاء"), "callback_data": "manage:%s" % listing_id}]])


def save_edit(chat_id, tg_user, value):
    session = SESSIONS.get(chat_id) or {}
    listing_id, field = session.get("listing_id"), session.get("field")
    if not listing_id or not field:
        return False
    profile = get_profile(chat_id, tg_user)
    if not profile:
        SESSIONS.pop(chat_id, None)
        return True
    label, lo, hi = EDIT_FIELDS.get(field, (tr("القيمة"), 1, 200))
    value = (value or "").strip()
    if len(value) < lo:
        send(chat_id, tr("قصير أوي، اكتبه كامل (من %s حرف).") % lo)
        return True
    if len(value) > hi:
        send(chat_id, tr("طويل أوي، خليه في حدود %s حرف.") % hi)
        return True
    row = store.listing(listing_id)
    if not row or row.get("owner_id") != profile["id"]:
        send(chat_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        SESSIONS.pop(chat_id, None)
        return True
    title = value if field == "title" else row.get("title")
    action = value if field == "action" else row.get("required_action")
    ref = value if field == "ref" else row.get("telegram_ref")
    try:
        store.update_listing(listing_id, profile["id"], title, ref, action)
    except StoreError as exc:
        log.error("update_listing failed: %s", exc)
        send(chat_id, tr("⚠️ مش قادر أحفظ التعديل دلوقتي. جرّب تاني."), [back_row()])
        SESSIONS.pop(chat_id, None)
        return True
    SESSIONS.pop(chat_id, None)
    send(chat_id, tr("✅ اتحفظ التعديل."))
    show_manage(chat_id, None, listing_id, tg_user)
    return True


def toggle_listing(chat_id, message_id, listing_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    row = store.listing(listing_id)
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    target = "paused" if row.get("status") == "active" else "active"
    try:
        store.set_listing_status(listing_id, profile["id"], target)
    except StoreError as exc:
        log.error("set_listing_status failed: %s", exc)
        msg = str(exc)
        if "pending claim" in msg:
            edit(chat_id, message_id, "⚠️ " + tr(PENDING_CLAIM_TEXT),
                 [[{"text": tr("📥 المستني"), "callback_data": "inbox"}], back_row()])
            return
        if "not enough points" in msg:
            left = max(0, int(row.get("slots_total") or 0) - int(row.get("slots_taken") or 0))
            need = left * int(row.get("reward_points") or 0)
            hint = tr("محتاج %s نقطة عشان ترجّع الإعلان (%s مكان × %s نقطة). رصيدك %s.")
            hint = hint % (_num(need), _num(left), _num(row.get("reward_points") or 0),
                           _num(profile.get("points") or 0))
        elif "permanent listing" in msg:
            hint = tr("الإعلان ده دائم، مش بيتوقف.")
        elif "listing limit" in msg:
            hint = tr("وصلت للحد الأقصى من الإعلانات الشغالة، وقّف واحد تاني الأول.")
        else:
            hint = tr("مش قادر أغيّر حالة الإعلان دلوقتي.")
        edit(chat_id, message_id, "⚠️ " + hint, [back_row()])
        return
    show_manage(chat_id, message_id, listing_id, tg_user)


def ask_delete(chat_id, message_id, listing_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    row = store.listing(listing_id)
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    held = row.get("held_points") or 0
    edit(chat_id, message_id,
         tr("🗑️ متأكد إنك عايز تمسح «%s»؟\n\n"
         "المكافأة المحجوزة (%s نقطة) هترجع لرصيدك، والإعلان هيختفي من الأقسام.")
         % (html.escape(row.get("title") or ""), held),
         [[{"text": tr("أيوه امسحه"), "callback_data": "mdelok:%s" % listing_id}],
          [{"text": tr("لأ، رجوع"), "callback_data": "manage:%s" % listing_id}]])


def do_delete(chat_id, message_id, listing_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    row = store.listing(listing_id)
    if not row or row.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    held = row.get("held_points") or 0
    try:
        store.delete_listing(listing_id, profile["id"])
    except StoreError as exc:
        log.error("delete_listing failed: %s", exc)
        msg = str(exc)
        if "pending claim" in msg:
            edit(chat_id, message_id, "⚠️ " + tr(PENDING_CLAIM_TEXT),
                 [[{"text": tr("📥 المستني"), "callback_data": "inbox"}], back_row()])
            return
        if "listing already paid" in msg:
            hint = tr("الإعلان ده اتدفعت مكافأته لعضو، فمش بيتشال.")
        elif "permanent listing" in msg:
            hint = tr("الإعلان ده دائم، مش بيتمسح.")
        else:
            hint = tr("مش قادر أمسح الإعلان دلوقتي.")
        edit(chat_id, message_id, "⚠️ " + hint, [[{"text": tr("🔙 رصيدي"), "callback_data": "balance"}]])
        return
    fresh = store.profile(profile["id"]) or profile
    edit(chat_id, message_id,
         tr("🗑️ اتمسح «%s».\n\n%s\nرصيدك دلوقتي: <b>%s</b> نقطة")
         % (html.escape(row.get("title") or ""),
            (tr("رجعتلك <b>%s نقطة</b> كانت محجوزة.") % held) if held else tr("ماكانش في نقاط محجوزة عليه."),
            fresh.get("points", 0)),
         [[{"text": tr("🔙 رصيدي"), "callback_data": "balance"}], back_row()])


# ---------------------------------------------------------------- search
def start_search(chat_id, message_id, kind):
    SESSIONS[chat_id] = {"step": "search", "kind": kind}
    edit(chat_id, message_id,
         tr("🔎 اكتب كلمة تدور بيها في %s (اسم الإعلان أو المطلوب منك).") % TYPE_LABEL.get(kind, ""),
         [[{"text": tr("إلغاء"), "callback_data": "list:%s:0" % kind}]])


def run_search(chat_id, tg_user, query):
    session = SESSIONS.get(chat_id) or {}
    kind = session.get("kind")
    if not kind:
        return False
    SESSIONS.pop(chat_id, None)
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return True
    q = (query or "").strip()[:60]
    if len(q) < 2:
        send(chat_id, tr("اكتب كلمتين على الأقل للبحث."))
        return True
    try:
        rows = store.listings_page(kind=kind, q=q, offset=0, limit=PAGE, )
        total = store.listings_total(kind=kind, q=q, )
    except StoreError as exc:
        log.error("search failed: %s", exc)
        send(chat_id, tr("مش قادر أدور دلوقتي. جرّب تاني."))
        return True
    SESSIONS[chat_id] = {"step": "search_page", "kind": kind, "q": q, "page": 0}
    pages = max(1, (total + PAGE - 1) // PAGE)
    send(chat_id, section_text(kind, rows, total, q, me=profile["id"]),
         section_keyboard(kind, rows, 0, pages, prefix="spage", me=profile["id"]))
    return True


def search_page(chat_id, message_id, page, tg_user):
    session = SESSIONS.get(chat_id) or {}
    kind, q = session.get("kind"), session.get("q")
    if not kind or not q:
        show_section(chat_id, message_id, "channel", tg_user, 0)
        return
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        total = store.listings_total(kind=kind, q=q, )
        pages = max(1, (total + PAGE - 1) // PAGE)
        page = max(0, min(int(page), pages - 1))
        rows = store.listings_page(kind=kind, q=q, offset=page * PAGE, limit=PAGE,
                                   )
    except StoreError:
        edit(chat_id, message_id, tr("مش قادر أدور دلوقتي."), [back_row()])
        return
    session["page"] = page
    SESSIONS[chat_id] = session
    edit(chat_id, message_id, section_text(kind, rows, total, q, page, profile["id"]),
         section_keyboard(kind, rows, page, pages, prefix="spage", me=profile["id"]))



# ---------------------------------------------------------------- stars shop
# Telegram Stars: digital goods must be sold in XTR and sendInvoice takes no
# provider_token for them (core.telegram.org/bots/payments-stars). Every paid
# invoice is credited once, keyed by telegram_payment_charge_id.
STARS_PACKAGES = [
    ("p10000", 10000, 30),
    ("p50000", 50000, 130),
    ("p250000", 250000, 600),
]
STARS_BY_ID = {pack[0]: pack for pack in STARS_PACKAGES}


def _num(value):
    """10,000 reads better than 10000 for a price."""
    try:
        return "{:,}".format(int(value))
    except (TypeError, ValueError):
        return str(value)


def stars_shop_text():
    lines = [tr("🪙 <b>شراء نقاط بالنجوم</b>"), ""]
    for _, points, stars in STARS_PACKAGES:
        # \u200e keeps the numbers and the star in one left-to-right run
        lines.append("• <b>\u200e%s</b> %s = \u200e%s ⭐" % (_num(points), tr("نقطة"), stars))
    lines.append("")
    lines.append(tr("النجوم بتتحاسب من تيليجرام على حسابك، والنقاط بتنزل في رصيدك على طول بعد الدفع."))
    return "\n".join(lines)


def stars_shop_keyboard():
    rows = []
    for pack_id, points, stars in STARS_PACKAGES:
        rows.append([{"text": "\u200e%s %s · %s ⭐" % (_num(points), tr("نقطة"), stars),
                      "callback_data": "buy:%s" % pack_id}])
    rows.append(back_row())
    return rows


def show_stars_shop(chat_id, message_id, tg_user):
    if not get_profile(chat_id, tg_user):
        return
    edit(chat_id, message_id, stars_shop_text(), stars_shop_keyboard())


def send_stars_invoice(chat_id, tg_user, package_id):
    pack = STARS_BY_ID.get(package_id)
    profile = get_profile(chat_id, tg_user)
    if not pack or not profile:
        return
    _, points, stars = pack
    label = tr("%s نقطة") % _num(points)
    sent = call("sendInvoice",
                chat_id=chat_id,
                title=label,
                description=tr("شراء %s نقطة في إحالاتي") % _num(points),
                payload="stars:%s:%s" % (package_id, profile["id"]),
                currency="XTR",
                prices=[{"label": label, "amount": stars}])
    if not sent:
        send(chat_id, tr("مش قادر أفتح صفحة الدفع دلوقتي. جرّب تاني بعد شوية."), [back_row()])


def stars_package_from_payload(payload):
    parts = (payload or "").split(":")
    if len(parts) >= 2 and parts[0] == "stars":
        return STARS_BY_ID.get(parts[1])
    return None


def on_pre_checkout(q):
    """Approve only what we actually sell: a known package, in XTR, for its price."""
    load_lang(q.get("from") or {})
    qid = q.get("id")
    pack = stars_package_from_payload(q.get("invoice_payload"))
    currency = q.get("currency")
    total = q.get("total_amount")
    if pack and currency == "XTR" and int(total or 0) == pack[2]:
        call("answerPreCheckoutQuery", pre_checkout_query_id=qid, ok=True)
        return
    log.warning("pre_checkout refused: payload=%s currency=%s total=%s",
                q.get("invoice_payload"), currency, total)
    call("answerPreCheckoutQuery", pre_checkout_query_id=qid, ok=False,
         error_message=tr("الباقة مش معروفة، جرّب تاني من «شراء نقاط»."))


def record_payment_issue(payment, reason, package_id=None):
    """A charge we could not credit must not survive only in the Actions log."""
    charge = (payment.get("telegram_payment_charge_id") or "").strip()
    payload = payment.get("invoice_payload")
    if not charge:
        charge = "missing:%s:%s" % (payload, int(time.time()))
    try:
        store.record_payment_issue(
            charge, (payment.get("from") or {}).get("id"),
            package_id, int(payment.get("total_amount") or 0) or None,
            payment.get("provider_payment_charge_id"), payload, reason)
    except Exception as exc:
        log.error("could not record the payment issue for charge=%s: %s", charge, exc)
    log.error("stars payment needs a hand: charge=%s reason=%s payload=%s stars=%s",
              charge, reason, payload, payment.get("total_amount"))


def handle_stars_payment(chat_id, tg_user, payment):
    """Only a successful_payment update may deliver the points (Telegram's rule)."""
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    pack = stars_package_from_payload(payment.get("invoice_payload"))
    stars = int(payment.get("total_amount") or 0)
    charge = (payment.get("telegram_payment_charge_id") or "").strip()
    if not pack or stars != pack[2] or not charge:
        log.error("unknown stars payment payload=%s stars=%s charge=%s",
                  payment.get("invoice_payload"), stars, charge)
        record_payment_issue(payment, "unknown payload or amount")
        send(chat_id, tr("وصلنا الدفع بس مقدرناش نحدد الباقة. ابعت /paysupport وهنراجعها."),
             [back_row()])
        return
    package_id, points, _ = pack
    try:
        row = store.credit_stars_payment(
            profile["id"], tg_user.get("id"), package_id, points, stars, charge,
            payment.get("provider_payment_charge_id"), payment.get("invoice_payload"), payment)
    except StoreError as exc:
        log.error("credit_stars_payment failed: %s", exc)
        record_payment_issue(payment, "credit failed: %s" % exc, package_id)
        send(chat_id, tr("الدفع وصل بس حصلت مشكلة في إضافة النقاط. ابعت /paysupport وهنراجعها."),
             [back_row()])
        return
    fresh = store.profile(profile["id"]) or profile
    balance = (row or {}).get("balance", fresh.get("points", 0))
    if (row or {}).get("credited"):
        log.info("stars payment credited: user=%s package=%s points=%s charge=%s",
                 profile["id"], package_id, points, charge)
        send(chat_id, tr("✅ <b>تم الدفع</b>\n\nاتضاف <b>%s</b> نقطة لرصيدك.\n"
                         "رصيدك دلوقتي: <b>%s</b> نقطة.") % (_num(points), _num(balance)),
             [[{"text": tr("💰 رصيدي"), "callback_data": "balance"}],
              [{"text": tr("➕ انشر إعلان"), "callback_data": "new"}], back_row()])
    else:
        log.info("stars payment already credited: charge=%s", charge)
        send(chat_id, tr("الدفعة دي متسجلة عندنا قبل كده، ورصيدك زي ما هو: <b>%s</b> نقطة.")
             % balance, [[{"text": tr("💰 رصيدي"), "callback_data": "balance"}], back_row()])


def stars_support_text():
    admin = ""
    try:
        ids = store.admin_telegram_ids() or []
        if ids:
            admin = ' <a href="tg://user?id=%s">%s</a>' % (ids[0], tr("المسؤول"))
    except Exception:
        admin = ""
    return tr("📮 <b>مشكلة في دفعة؟</b>\n\nابعت لنا%s واكتب رقم العملية (بيظهر في الإيصال "
              "اللي في شات البوت). هنراجع الدفعة ونرجّع النجوم لو لزم.") % admin


def stars_terms_text():
    return tr("📄 <b>الشروط</b>\n\nالنقاط جوه البوت قيمة افتراضية للاستخدام في إحالاتي بس، "
              "مش فلوس ومش قابلة للسحب أو التحويل.\nالدفع بالنجوم بيتم من تيليجرام، "
              "والاسترجاع بيتم بنفس طريقة الدفع حسب سياسة تيليجرام.\nلأي مشكلة ابعت /paysupport.")


def show_stars_stats(chat_id):
    try:
        row = store.stars_stats() or {}
    except StoreError as exc:
        log.error("stars_stats failed: %s", exc)
        send(chat_id, tr("مش قادر أقرا أرقام النجوم دلوقتي."))
        return
    last = row.get("last_at")
    send(chat_id, tr("🪙 <b>مبيعات النجوم</b>\n\nعدد العمليات: <b>%s</b>\n"
                     "إجمالي النجوم: <b>%s</b>\nإجمالي النقاط: <b>%s</b>\n"
                     "عدد المشترين: <b>%s</b>\nآخر عملية: %s")
         % (row.get("payments", 0), row.get("stars", 0), row.get("points", 0),
            row.get("buyers", 0), last.strftime("%Y-%m-%d %H:%M") if last else "—"))


# ---------------------------------------------------------------- publish
def start_new(chat_id, message_id, tg_user=None):
    profile = get_profile(chat_id, tg_user) if tg_user else None
    if profile:
        fresh = store.profile(profile["id"]) or profile
        min_slots = limits.get("min_slots", MIN_SLOTS_FALLBACK)
        need = limits.get("publish_cost", 10) + limits.get("min_reward", 0) * min_slots
        have = int(fresh.get("points") or 0)
        if have < need:
            edit(chat_id, message_id,
                 tr("⚠️ <b>رصيدك مش كافي للنشر</b>\n\n"
                 "أقل إعلان بيكلف <b>%s</b> نقطة (رسوم %s + أقل عدد %s × أقل مكافأة %s).\n"
                 "المتاح: <b>%s</b> نقطة.\n\n"
                 "اعمل مهام عند أعضاء تانيين الأول، وبعدين ارجع انشر.")
                 % (need, limits.get("publish_cost", 10), min_slots,
                    limits.get("min_reward", 0), have),
                 [[{"text": tr("📣 قنوات"), "callback_data": "list:channel:0"}], back_row()])
            return
    SESSIONS[chat_id] = {"step": "kind"}
    kb = [[{"text": tr("📣 قناة"), "callback_data": "kind:channel"},
           {"text": tr("👥 جروب"), "callback_data": "kind:group"},
           {"text": tr("🤖 بوت"), "callback_data": "kind:bot"}], back_row()]
    edit(chat_id, message_id, tr("➕ <b>إعلان جديد</b>\n\nاختار نوع الإعلان:"), kb)


def ask_title(chat_id, message_id, kind):
    SESSIONS[chat_id] = {"step": "title", "kind": kind}
    edit(chat_id, message_id,
         tr("✍️ اكتب <b>اسم الإعلان</b> (من 2 لـ 80 حرف):"),
         [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])


# ---------------------------------------------------------------- the owner's AI key
# The owner sends the key once, in the bot chat, and the bot keeps it in the
# database. It is never echoed, never logged, never shown again: /aistatus tells
# him whether it is stored and when it last worked, nothing more.
AI_MODEL = "gemini-2.0-flash"
AI_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
AI_KEY_MIN = 20
AI_KEY_MAX = 200
AI_KEY_CACHE_SECONDS = 300
AI_COOLDOWN_SECONDS = 6 * 3600
AI_STATE = {"key": None, "loaded_at": 0.0, "cooldown_until": 0.0}


def guess_ai_provider(key):
    if key.startswith("AIza"):
        return "google"
    if key.startswith("sk-"):
        return "openai"
    return "unknown"


def ai_key():
    """The stored key, cached for a few minutes. Never logged, never shown."""
    now = time.time()
    if AI_STATE["key"] and now - AI_STATE["loaded_at"] < AI_KEY_CACHE_SECONDS:
        return AI_STATE["key"]
    try:
        row = store.ai_key_value() or {}
    except Exception as exc:
        log.warning("ai key read failed: %s", exc)
        return None
    AI_STATE["key"] = (row.get("api_key") or "").strip() or None
    AI_STATE["loaded_at"] = now
    return AI_STATE["key"]


def ai_cooling_down():
    return time.time() < AI_STATE["cooldown_until"]


def ai_ready():
    """True when a call has a key and the provider is not in a quota cool-down."""
    return bool(ai_key()) and not ai_cooling_down()


def _mark_ai(ok, error=None):
    try:
        store.mark_ai_use(ok, error)
    except Exception as exc:
        log.warning("ai status write failed: %s", exc)


def ai_call(prompt, model=AI_MODEL, timeout=20):
    """Ask the stored key and return the text, or None.

    None means no key, a provider cool-down, or a refusal. It never raises, so a
    caller always has its own plain reply to fall back on. The key travels in a
    header, so it cannot end up in a URL or in an error log.
    """
    key = ai_key()
    if not key or ai_cooling_down():
        return None
    try:
        r = requests.post(AI_ENDPOINT % model,
                          headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                          json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=timeout)
    except requests.RequestException as exc:
        log.warning("ai call failed: %s", type(exc).__name__)
        _mark_ai(False, "network: %s" % type(exc).__name__)
        return None
    if r.status_code in (403, 429):
        AI_STATE["cooldown_until"] = time.time() + AI_COOLDOWN_SECONDS
        log.warning("ai quota reached (%s): pausing calls for %s minutes",
                    r.status_code, AI_COOLDOWN_SECONDS // 60)
        _mark_ai(False, "quota %s" % r.status_code)
        return None
    if r.status_code != 200:
        log.warning("ai call refused: %s", r.status_code)
        _mark_ai(False, "http %s" % r.status_code)
        return None
    try:
        data = r.json()
        text = "".join(part.get("text", "") for part in
                       data["candidates"][0]["content"]["parts"])
    except Exception:
        _mark_ai(False, "unreadable answer")
        return None
    _mark_ai(True)
    return (text or "").strip() or None


AI_REPLY_MINUTE = 10
AI_REPLY_HOUR = 120
AI_REPLY_PER_MEMBER_HOUR = 10
AI_REPLY_MAX_CHARS = 900
AI_USAGE = {"minute": [], "hour": [], "members": {}}
AI_PROMPT = (
    "انت مساعد بوت إحالاتي (بوت تبادل إحالات ونقاط). "
    "جاوب باختصار جدا (ثلاث سطور كحد أقصى) وبنفس لغة السؤال (عربي، إنجليزي، روسي). "
    "ممنوع تقول أرقام من عندك عن النقاط أو الأسعار. "
    "ممنوع توعد بأي حاجة مالية أو تقرر في شكوى. "
    "لو معرفتش، قول إن المسؤول هيرد.\n\nالسؤال: %s")

AI_OWNER_WORDS = (
    "فلوس", "نقاط", "نقط", "سحب", "إثبات", "اثبات", "شكوى", "شكوة", "مشكلة", "دفع",
    "استرجاع", "رصيد", "مطالبة", "نجوم", "مديونية",
    "money", "points", "withdraw", "refund", "proof", "complaint", "problem",
    "payment", "paid", "charge", "stars", "balance",
    "деньги", "баллы", "вывод", "доказательство", "жалоба", "оплата", "возврат", "проблема",
)


def ai_needs_owner(text):
    """True when the message is about money, points, proofs or a complaint."""
    low = (text or "").lower()
    return any(word in low for word in AI_OWNER_WORDS)


def ai_take_token(member_id):
    """A per-minute, per-hour and per-member cap. False when the member waits."""
    now = time.time()
    AI_USAGE["minute"] = [t for t in AI_USAGE["minute"] if now - t < 60]
    AI_USAGE["hour"] = [t for t in AI_USAGE["hour"] if now - t < 3600]
    mine = [t for t in AI_USAGE["members"].get(member_id, []) if now - t < 3600]
    if (len(AI_USAGE["minute"]) >= AI_REPLY_MINUTE or len(AI_USAGE["hour"]) >= AI_REPLY_HOUR
            or len(mine) >= AI_REPLY_PER_MEMBER_HOUR):
        AI_USAGE["members"][member_id] = mine
        return False
    AI_USAGE["minute"].append(now)
    AI_USAGE["hour"].append(now)
    mine.append(now)
    AI_USAGE["members"][member_id] = mine
    return True


def tell_owner(chat_id, tg_user, text):
    """A question the model must not answer goes to the owner as a plain message."""
    try:
        ids = store.admin_telegram_ids() or []
    except Exception as exc:
        log.warning("ai: no owner to tell: %s", exc)
        return False
    if not ids:
        return False
    who = html.escape(str(tg_user.get("first_name") or tg_user.get("username") or chat_id))
    body = tr("📩 <b>رسالة محتاجة تدخلك</b>\n\nمن: %s (<code>%s</code>)\n\n%s") % (
        who, chat_id, html.escape((text or "")[:500]))
    for admin_id in ids:
        send(admin_id, body)
    return True


def ai_answer(chat_id, tg_user, text):
    """A short automatic answer to a plain question.

    Returns True when the bot answered, or handed the question to the owner, so the
    caller stops. Money, points, proofs and complaints are never answered here: they
    go to the owner. When the key is missing or its quota is spent, this returns
    False and the member gets the bot's ordinary reply.
    """
    if not growth_on("ai_replies_enabled"):
        return False
    if ai_needs_owner(text):
        if tell_owner(chat_id, tg_user, text):
            send(chat_id, tr("📨 وصلتني، وبلّغت المسؤول وهيرد عليك."),
                 [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
            return True
        return False
    if not ai_ready() or not ai_take_token(tg_user.get("id")):
        return False
    answer = ai_call(AI_PROMPT % (text or "")[:400])
    if not answer:
        return False
    send(chat_id, tr("🤖 <b>رد آلي</b>\n\n%s") % html.escape(answer[:AI_REPLY_MAX_CHARS]),
         [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
    return True


def ai_when_text(value):
    """A date for a person, or a dash when it is missing."""
    if not value:
        return tr("مفيش")
    try:
        return value.astimezone(CAIRO).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return str(value)[:16]


def ai_status_text():
    try:
        row = store.ai_key_status() or {}
    except Exception as exc:
        log.warning("ai status read failed: %s", exc)
        row = {}
    stored = bool(row)
    lines = [tr("🔑 <b>حالة مفتاح الذكاء الاصطناعي</b>"), ""]
    lines.append(tr("المفتاح: <b>%s</b>") %
                 tr("متخزن" if stored else "مش متخزن"))
    if stored:
        lines.append(tr("المزود: %s") % html.escape(str(row.get("provider") or "unknown")))
        lines.append(tr("اتخزن في: %s") % ai_when_text(row.get("updated_at")))
        lines.append(tr("آخر استخدام ناجح: %s") % (
            ai_when_text(row.get("last_ok_at")) if row.get("last_ok_at")
            else tr("لسه مستخدمش")))
        lines.append(tr("آخر خطأ: %s") % (
            html.escape(str(row.get("last_error"))[:120]) if row.get("last_error")
            else tr("مفيش")))
    if ai_cooling_down():
        left = int((AI_STATE["cooldown_until"] - time.time()) // 60)
        lines.append(tr("الحالة: واقف لحد ما حدود الـAPI ترجع (باقي %s دقيقة)") % _num(max(left, 1)))
    else:
        lines.append(tr("الحالة: شغال"))
    return "\n".join(lines)


def handle_setai(chat_id, tg_user, text, message_id=None):
    """Store the owner's API key. Admin only, never echoed, and the message that
    carried it is deleted so the key does not sit in the chat history."""
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للمسؤول بس."))
        return
    parts = text.split(None, 1)
    key = (parts[1].strip() if len(parts) > 1 else "")
    if message_id:
        call("deleteMessage", chat_id=chat_id, message_id=message_id)
    if not key:
        send(chat_id, tr("ابعت المفتاح كده: /setai وبعده المفتاح في نفس الرسالة."))
        return
    if len(key) < AI_KEY_MIN or len(key) > AI_KEY_MAX or any(ch.isspace() for ch in key):
        send(chat_id, tr("الشكل ده مش مفتاح. ابعت /setai وبعده المفتاح في نفس الرسالة."))
        return
    provider = guess_ai_provider(key)
    try:
        store.save_ai_key(key, provider)
    except Exception as exc:
        log.error("could not store the ai key: %s", exc)
        send(chat_id, tr("مقدرتش أخزن المفتاح. جرّب تاني."))
        return
    AI_STATE["key"] = key
    AI_STATE["loaded_at"] = time.time()
    AI_STATE["cooldown_until"] = 0.0
    log.info("ai key stored by admin %s (provider %s, length %s)",
             tg_user.get("id"), provider, len(key))
    send(chat_id, tr("تم. المفتاح متخزن ومش بيظهر في أي رسالة أو لوج. اكتب /aistatus تشوف حالته."))


def handle_aistatus(chat_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للمسؤول بس."))
        return
    send(chat_id, ai_status_text())


def handle_text(chat_id, text, tg_user):
    session = SESSIONS.get(chat_id)
    if not session:
        if is_reminder_request(text):
            handle_reminder_text(chat_id, tg_user, text)
            return
        if re.fullmatch(r"\d{1,6}", text):
            send(chat_id, tr("لو بتحدد <b>عدد الأشخاص</b>، لازم تكون جوّه «➕ انشر إعلان» الأول.\n\n"
                          "دوس «➕ انشر إعلان» وامشي في الخطوات، أو «🏠 القائمة» لو عايز تشوف الأقسام."),
                 [[{"text": tr("➕ انشر إعلان"), "callback_data": "new"}],
                  [{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
            return
        if ai_answer(chat_id, tg_user, text):
            return
        send(chat_id, tr("مش فاهم الرسالة دي 🤔\n\n"
                      "دوس «🏠 القائمة» تحت عشان تشوف الأقسام، أو اكتب /start."),
             [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
        return
    step = session.get("step")
    text = text.strip()

    if step == "proof":
        submit_proof(chat_id, tg_user, text)
        return
    if step == "edit":
        save_edit(chat_id, tg_user, text)
        return
    if step == "search":
        run_search(chat_id, tg_user, text)
        return
    if step in ("top_link", "top_desc", "top_order"):
        handle_top_text(chat_id, tg_user, session, text)
        return
    if step == "qr":
        SESSIONS.pop(chat_id, None)
        send_qr(chat_id, text, tg_user)
        return
    if step == "calc":
        SESSIONS.pop(chat_id, None)
        do_calc(chat_id, text, tg_user)
        return
    if step == "weather_city":
        handle_weather_text(chat_id, tg_user, text)
        return
    if step == "translate":
        handle_translate_text(chat_id, tg_user, text)
        return
    if step == "mem_find":
        handle_member_code(chat_id, tg_user, text)
        return
    if step == "mem_amount":
        handle_points_amount(chat_id, tg_user, text)
        return

    if step == "title":
        if len(text) < 2:
            send(chat_id, tr("الاسم قصير، اكتبه كامل."))
            return
        session.update(step="ref", title=text[:80])
        send(chat_id, tr("🔗 <b>خطوة 2 من 5 — اللينك</b>\n\n"
                      "ابعت لينك القناة/الجروب/البوت أو اليوزر (@name):"), [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])
        return

    if step == "ref":
        if len(text) < 3:
            send(chat_id, tr("اللينك قصير، اكتبه كامل."))
            return
        session.update(step="action", ref=text[:200])
        send(chat_id, tr("📝 <b>خطوة 3 من 5 — المطلوب</b>\n\n"
                      "اكتب المطلوب من العضو (مثال: انضم للقناة واستنى الموافقة):"), [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])
        return

    if step == "action":
        if len(text) < 2:
            send(chat_id, tr("اكتب المطلوب من العضو."))
            return
        session.update(step="reward", action=text[:200])
        min_reward = limits.get("min_reward", 0)
        example = max(1, min_reward)
        send(chat_id, tr("💎 <b>خطوة 4 من 5 — المكافأة</b>\n\n"
                      "اكتب مكافأة الفرد بالنقاط (أقل حاجة %s، مثال: %s).\n"
                      "النشر بيكلف %s نقطة، والمكافأة بتتحجز من رصيدك بعدد الأشخاص.")
                      % (min_reward, example, limits.get("publish_cost", 10)), [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])
        return

    if step == "reward":
        try:
            reward = int(text)
        except ValueError:
            send(chat_id, tr("اكتب رقم صحيح، مثال: %s") % max(1, limits.get("min_reward", 0)))
            return
        min_reward = limits.get("min_reward", 0)
        if reward < min_reward or reward > 100000:
            send(chat_id, tr("المكافأة لازم تكون بين %s و 100000 نقطة.") % min_reward)
            return
        session.update(step="slots", reward=reward)
        min_slots = limits.get("min_slots", MIN_SLOTS_FALLBACK)
        send(chat_id, tr("👥 <b>خطوة 5 من 5 — عدد الأشخاص</b>\n\n"
                      "اكتب عدد الأشخاص المطلوب (من %s لـ %s).\n"
                      "الإجمالي اللي هيتخصم = العدد × %s + %s رسوم نشر.\n"
                      "أقل إعلان = %s نقطة.")
                      % (min_slots, MAX_SLOTS, reward, limits.get("publish_cost", 10),
                         limits.get("publish_cost", 10) + reward * min_slots),
             [[{"text": tr("إلغاء"), "callback_data": "cancel"}]])
        return

    if step == "slots":
        try:
            slots = int(text)
        except ValueError:
            send(chat_id, tr("اكتب رقم صحيح من %s لـ %s.")
                 % (limits.get("min_slots", MIN_SLOTS_FALLBACK), MAX_SLOTS))
            return
        min_slots = limits.get("min_slots", MIN_SLOTS_FALLBACK)
        if slots < min_slots or slots > MAX_SLOTS:
            send(chat_id, tr("العدد لازم يكون بين %s و %s.") % (min_slots, MAX_SLOTS))
            return
        reward = int(session.get("reward") or 0)
        cost = limits.get("publish_cost", 10)
        need = cost + reward * slots
        profile = get_profile(chat_id, tg_user)
        fresh = store.profile(profile["id"]) if profile else None
        have = int((fresh or profile or {}).get("points") or 0)
        if have < need:
            send(chat_id, tr("⚠️ <b>رصيدك مش كافي</b>\n\n"
                          "المطلوب: <b>%s</b> نقطة (%s رسوم + %s × %s مكافأة)\n"
                          "المتاح: <b>%s</b> نقطة\n\n"
                          "أقل عدد مسموح %s. لو محتاج أكثر، اعمل مهام عند أعضاء تانيين "
                          "الأول وزوّد رصيدك.")
                          % (need, cost, slots, reward, have,
                             limits.get("min_slots", MIN_SLOTS_FALLBACK)))
            return
        create_listing(chat_id, tg_user, session, reward, slots)
        return

    send(chat_id, tr("اكتب /start عشان تبدأ من الأول."))


def create_listing(chat_id, tg_user, session, reward, slots=1):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        SESSIONS.pop(chat_id, None)
        return
    try:
        row = store.create_listing(profile["id"], session["kind"], session["title"],
                                   session["ref"], session["action"], reward, slots)
    except StoreError as exc:
        msg = str(exc)
        if "not enough points" in msg:
            hint = (tr("رصيدك مش كافي. المطلوب %s نقطة والمتاح %s نقطة.")
                    % (limits.get("publish_cost", 10) + reward * slots,
                       (store.profile(profile["id"]) or profile).get("points", 0)))
        elif "reward below minimum" in msg:
            hint = tr("أقل مكافأة مسموحة للمهمة %s نقطة.") % limits.get("min_reward", 0)
        elif "slots below minimum" in msg:
            hint = tr("أقل عدد أشخاص في الإعلان %s.") % limits.get("min_slots", MIN_SLOTS_FALLBACK)
        elif "listing limit reached" in msg:
            hint = tr("وصلت للحد الأقصى من الإعلانات الشغالة. وقّف إعلان أو امسحه من «رصيدي».")
        elif "banned" in msg:
            hint = tr("حسابك موقوف، كلّم مسؤول الموقع.")
        else:
            hint = tr("حصلت مشكلة ومقدرتش أنشر الإعلان. جرّب تاني.")
        log.error("create_listing failed: %s", msg)
        send(chat_id, "⚠️ " + hint, [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
        SESSIONS.pop(chat_id, None)
        return

    SESSIONS.pop(chat_id, None)
    fresh = store.profile(profile["id"]) or profile
    body = row[0] if isinstance(row, list) and row else row
    # trust what the database stored, not what the session asked for
    info = body if isinstance(body, dict) else {}
    slots = int(info.get("slots_total") or slots)
    reward = int(info.get("reward_points") or reward)
    cost = limits.get("publish_cost", 10)
    text = (tr("✅ <b>الإعلان اتنشر</b>\n\n"
            "%s %s\nالمكافأة: %s نقطة للفرد\nعدد الأشخاص: %s\n\n"
            "اتخصم من رصيدك: %s نقطة (رسوم %s + %s × %s مكافأة)\n"
            "رصيدك دلوقتي: <b>%s</b> نقطة")
            % (TYPE_ICON.get(session["kind"], "•"), html.escape(session["title"]),
               reward, slots, cost + reward * slots, cost, slots, reward, fresh.get("points", 0)))
    kb = []
    if isinstance(body, dict) and body.get("id"):
        kb.append([{"text": tr("⚙️ إدارة الإعلان"), "callback_data": "manage:%s" % body["id"]}])
    kb.append([{"text": tr("💰 رصيدي"), "callback_data": "balance"}])
    kb.append(back_row())
    send(chat_id, text, kb)
    if session["kind"] in ("channel", "group"):
        try:
            cid = refresh_chat({"id": body.get("id") if isinstance(body, dict) else None,
                                "telegram_ref": session["ref"]})
            if not cid:
                send(chat_id, tr("ℹ️ لو ضفت @EhalatyaiBot أدمن في القناة، هنفحص المستلمين تلقائيًا "
                              "ونخصم من أي حد غادر. غير كده تقدر تبلّغ يدويًا من «رصيدي»."))
        except StoreError as exc:
            log.error("refresh_chat failed: %s", exc)


# ---------------------------------------------------------------- clawback UI
def show_claims(chat_id, message_id, listing_id, tg_user):
    """Who took the reward on this listing, and who has been reported as gone."""
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        listing = store.listing(listing_id)
        rows = store.listing_claims(listing_id)
    except StoreError as exc:
        log.error("listing_claims failed: %s", exc)
        edit(chat_id, message_id, tr("مش قادر أجيب المستلمين دلوقتي."), [back_row()])
        return
    if not listing or listing.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    if not rows:
        edit(chat_id, message_id, tr("لسه محدش استلم مكافأة الإعلان ده."),
             [[{"text": tr("🔙 رجوع"), "callback_data": "manage:%s" % listing_id}]])
        return
    lines, kb = [], []
    for r in rows:
        name = html.escape(r.get("display_name") or tr("عضو"))
        if r.get("left_reported_at"):
            lines.append(tr("• <b>%s</b> — غادر · اتخصم %s نقطة") % (name, r.get("clawback_points") or 0))
        else:
            lines.append(tr("• <b>%s</b> — استلم %s نقطة") % (name, listing.get("reward_points") or 0))
            kb.append([{"text": tr("🚫 %s غادر") % (r.get("display_name") or "")[:24],
                        "callback_data": "leftask:%s" % r["id"]}])
    kb.append([{"text": tr("🔙 رجوع"), "callback_data": "manage:%s" % listing_id}])
    text = (tr("👥 <b>مستلمو «%s»</b>\n\n%s\n\n"
            "لو حد فيهم غادر القناة/الجروب بعد ما خد المكافأة، دوس على اسمه: هنخصم منه "
            "ونرجّعلك النقاط، والبلاغ بيتسجل مرة واحدة لكل عضو.") %
            (html.escape(listing.get("title") or ""), "\n".join(lines)))
    edit(chat_id, message_id, text, kb)


def ask_left(chat_id, message_id, claim_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        c = store.claim(claim_id)
    except StoreError as exc:
        log.error("claim failed: %s", exc)
        c = None
    if not c or c.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    if c.get("left_reported_at"):
        edit(chat_id, message_id, tr("البلاغ ده اتسجل قبل كده."), [back_row()])
        return
    if c.get("status") != "confirmed":
        edit(chat_id, message_id, tr("العضو ده ما استلمش مكافأة الإعلان ده."), [back_row()])
        return
    text = (tr("متأكد إن <b>%s</b> غادر؟\n\nهنخصم %s نقطة من رصيده (أو اللي متاح عنده لو أقل) "
            "وترجعلك، والبلاغ بيتسجل مرة واحدة.") %
            (html.escape(c.get("display_name") or tr("العضو")), c.get("reward_points") or 0))
    kb = [[{"text": tr("أيوه، غادر"), "callback_data": "left:%s" % claim_id}],
          [{"text": tr("🔙 رجوع"), "callback_data": "recv:%s" % c["listing_id"]}]]
    edit(chat_id, message_id, text, kb)


def do_left(chat_id, message_id, claim_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        c = store.claim(claim_id)
    except StoreError:
        c = None
    if not c or c.get("owner_id") != profile["id"]:
        edit(chat_id, message_id, tr("الإعلان ده مش بتاعك."), [back_row()])
        return
    try:
        amount = store.report_left(claim_id, profile["id"])
    except StoreError as exc:
        log.error("report_left failed: %s", exc)
        msg = str(exc)
        if "already reported" in msg:
            msg = tr("البلاغ ده اتسجل قبل كده.")
        elif "no paid reward" in msg:
            msg = tr("العضو ده ما استلمش مكافأة الإعلان ده.")
        else:
            msg = tr("مش قادر أسجل البلاغ دلوقتي.")
        edit(chat_id, message_id, html.escape(msg), [back_row()])
        return
    text = (tr("✅ اتسجل إن <b>%s</b> غادر.\n\nاتخصم <b>%s نقطة</b> ورجعت لرصيدك.")
            % (html.escape(c.get("display_name") or tr("العضو")), amount))
    edit(chat_id, message_id, text,
         [[{"text": tr("👥 المستلمين"), "callback_data": "recv:%s" % c["listing_id"]}], back_row()])


# ------------------------------------------------------------ free daily tools
# Everything here costs nothing: no API key and no monthly fee. The verse and the
# dollar rate come from free public endpoints and are cached for the whole day,
# the QR image from a free renderer, and the calculator runs in this process.
try:
    from zoneinfo import ZoneInfo
    CAIRO = ZoneInfo("Africa/Cairo")
except Exception:  # no tzdata on a very small host
    import datetime as _dt
    CAIRO = _dt.timezone(_dt.timedelta(hours=2), "Egypt")

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# well-known verses as references only; the text itself always comes from the source
AYAH_REFS = ["2:255", "94:5", "94:6", "3:139", "2:286", "65:3", "13:28", "8:46", "3:200",
             "39:53", "2:152", "14:7", "55:60", "6:17", "9:51", "57:4", "2:216", "3:159",
             "41:30", "49:13", "17:80", "20:114", "25:74", "28:24", "40:44", "59:19",
             "63:9", "64:11", "76:8", "90:4"]
AYAH_CACHE = {"day": None, "row": None}
RATE_CACHE = {"day": None, "rate": None, "updated": None}
# Crypto sits on the same screen as the dollar. Ten minutes of cache keeps the
# keyless free sources far below their limits, and the last known prices are kept
# so an outage shows an old price with the time it was taken instead of an error.
CRYPTO_CACHE = {"at": 0.0, "prices": {}, "source": None, "stale": False, "retry_at": 0.0}
CRYPTO_TTL = 600
CRYPTO_COINS = (("BTC", "bitcoin", "XXBTZUSD"),
                ("TON", "the-open-network", "TONUSD"),
                ("ETH", "ethereum", "XETHZUSD"))


def local_now():
    """Now in the owner's timezone, so «الساعة ٥» means 5 where Mohamed lives."""
    return datetime.datetime.now(CAIRO)


def normalise_digits(text):
    return (text or "").translate(AR_DIGITS)


def today_key():
    return local_now().date().isoformat()


# --------------------------------------- «مهام النهاردة» + the daily login bonus
# Three ads a day, the same three for the whole Cairo day, and 30 points for the
# first visit of the day. Both are stored per member and per day, so the cards
# stay put and the points can never be paid twice.
DAILY_BONUS = 30
TODAY_LIMIT = 3
BONUS_SEEN = set()


def daily_bonus(chat_id, profile):
    """The 30 points of the member's first visit of the Cairo day.

    The database row (member + day) is the guard: a second tap, a retried update
    or a second worker finds the row and pays nothing. A failure here must never
    break the screen the member just opened.
    """
    if not profile or not profile.get("id"):
        return 0
    day = today_key()
    key = (profile["id"], day)
    if key in BONUS_SEEN:
        return 0
    try:
        balance = store.take_daily_bonus(profile["id"], day, DAILY_BONUS)
    except StoreError as exc:
        log.error("daily bonus failed: %s", exc)
        return 0
    except Exception:
        log.exception("daily bonus crashed")
        return 0
    BONUS_SEEN.add(key)
    if balance is None:
        return 0
    if isinstance(profile, dict):
        profile["points"] = balance   # the screen that follows shows the new balance
    send(chat_id, tr("🎁 مكافأة الدخول النهاردة: <b>%s نقطة</b>\nرصيدك بقى <b>%s</b> نقطة.")
         % (_num(DAILY_BONUS), _num(balance)))
    return DAILY_BONUS


def today_head():
    return tr("🎯 <b>مهام النهاردة</b>\n\n٣ مهام مختارين ليك النهاردة، وبيتغيروا بعد نص الليل.")


def today_picks(profile):
    """The day's three ads for this member: decided once, then reused all day.

    The first open of the day stores the three, so a new ad arriving at noon or
    one filling up cannot shuffle the list under the member, and a worker
    restart does not re-pick either.
    """
    user_id = profile["id"]
    day = today_key()
    try:
        saved = store.daily_picks(user_id, day)
    except StoreError as exc:
        log.error("daily picks failed: %s", exc)
        saved = []
    if saved:
        return saved
    try:
        rows = store.today_candidates(user_id, day, TODAY_LIMIT)
        ids = [row["id"] for row in rows or []]
        if ids:
            saved = store.save_daily_picks(user_id, day, ids) or ids
    except StoreError as exc:
        log.error("today candidates failed: %s", exc)
        return []
    return saved


def today_rows(profile, listing_ids):
    """The stored picks, minus any that stopped being doable for this member."""
    out = []
    for listing_id in listing_ids:
        try:
            row = store.listing(listing_id)
        except StoreError as exc:
            # A card must never vanish without a trace: this is how a bad id
            # turned into a silently empty screen once already.
            log.warning("today: listing %r could not be read: %s", listing_id, exc)
            row = None
        if not row or row.get("status") != "active":
            continue
        left, _total = slots_left(row)
        if left <= 0 or row.get("owner_id") == profile["id"]:
            continue
        try:
            if store.has_claim(profile["id"], listing_id):
                continue
        except StoreError as exc:
            log.warning("today: claim check for %r failed: %s", listing_id, exc)
            continue
        out.append(row)
    return out


def today_text(rows, me=None):
    head = today_head()
    if not rows:
        return head + "\n\n" + tr("مفيش مهام متاحة ليك دلوقتي. بص على «كل الإعلانات»، أو استنى مهام بكرة.")
    cards = ("\n" + CARD_RULE + "\n").join(listing_block(row, i, me) for i, row in enumerate(rows))
    text = head + "\n\n" + cards
    if len(rows) < TODAY_LIMIT:
        text += "\n\n" + tr("النهاردة عدد المهام المتاحة ليك %s بس.") % _num(len(rows))
    return text


def show_today(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    rows = today_rows(profile, today_picks(profile))
    kb = [[listing_button(row, profile["id"])] for row in rows]
    kb.append([{"text": tr("📣 كل الإعلانات"), "callback_data": "list:channel:0"}])
    kb.append(back_row())
    text = today_text(rows, profile["id"])
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def first_task_text(balance):
    return tr("🎉 <b>أول مهمة ليك اتنفذت</b>\n\nبقى عندك <b>%s نقطة</b>. تقدر تصرفها على "
              "إعلانك انت: انشر قناتك أو جروبك أو بوتك، والأعضاء التانيين يعملوا المهمة.") % _num(balance)


def first_task_keyboard():
    return [[{"text": tr("➕ اعمل إعلانك"), "callback_data": "new"}],
            [{"text": tr("💰 رصيدي"), "callback_data": "balance"}]]


def first_task_notice(user_id, claim_id=None):
    """One message per member, the first time a claim of theirs is approved.

    The database row is the guard, so the owner's approval, the auto-approval
    sweep and the website itself can never send it twice.
    """
    if not user_id:
        return False
    try:
        first = store.first_task_notice_take(user_id, claim_id)
    except StoreError as exc:
        log.error("first task notice failed: %s", exc)
        return False
    except Exception:
        log.exception("first task notice crashed")
        return False
    if not first:
        return False
    try:
        balance = (store.profile(user_id) or {}).get("points") or 0
    except StoreError:
        balance = 0
    notify(user_id, first_task_text(balance), first_task_keyboard())
    return True


def first_task_sweep(limit=50):
    """Approvals the website made without the bot seeing them."""
    try:
        rows = store.first_task_pending(limit=limit)
    except StoreError as exc:
        log.error("first task sweep failed: %s", exc)
        return 0
    told = 0
    for row in rows or []:
        if first_task_notice(row.get("user_id"), row.get("claim_id")):
            told += 1
    return told


def fetch_ayah(ref):
    r = requests.get("https://api.alquran.cloud/v1/ayah/%s/ar" % ref, timeout=15)
    data = (r.json() or {}).get("data") or {}
    text = (data.get("text") or "").strip()
    if not text:
        raise ValueError("empty ayah")
    surah = ((data.get("surah") or {}).get("name") or "").replace("سُورَةُ", "").strip()
    return {"day": today_key(), "text": text, "surah": surah,
            "number": data.get("numberInSurah") or "", "ref": ref}


def ayah_of_day():
    """Today's verse, fetched once a day and kept in memory and in bot_kv."""
    day = today_key()
    if AYAH_CACHE["day"] == day and AYAH_CACHE["row"]:
        return AYAH_CACHE["row"]
    try:
        cached = store.kv_get("ayah_of_day") or {}
    except Exception as exc:
        log.warning("ayah cache read failed: %s", exc)
        cached = {}
    if isinstance(cached, dict) and cached.get("day") == day and cached.get("text"):
        AYAH_CACHE.update(day=day, row=cached)
        return cached
    idx = local_now().date().toordinal() % len(AYAH_REFS)
    try:
        row = fetch_ayah(AYAH_REFS[idx])
    except Exception as exc:
        log.warning("ayah fetch failed: %s", exc)
        return None
    AYAH_CACHE.update(day=day, row=row)
    try:
        store.kv_set("ayah_of_day", row)
    except Exception as exc:
        log.warning("ayah cache write failed: %s", exc)
    return row


def fetch_usd_egp():
    r = requests.get("https://open.er-api.com/v6/latest/USD", timeout=15)
    data = r.json() or {}
    rate = (data.get("rates") or {}).get("EGP")
    if not rate:
        raise ValueError("no EGP rate in the answer")
    return {"rate": float(rate), "updated": data.get("time_last_update_utc") or ""}


def usd_egp():
    """USD -> EGP for today, cached in memory and in the database for the whole day."""
    day = today_key()
    if RATE_CACHE["day"] == day and RATE_CACHE["rate"]:
        return RATE_CACHE
    try:
        cached = store.kv_get("usd_egp") or {}
    except Exception:
        cached = {}
    if isinstance(cached, dict) and cached.get("day") == day and cached.get("rate"):
        RATE_CACHE.update(day=day, rate=cached["rate"], updated=cached.get("updated"))
        return RATE_CACHE
    try:
        fresh = fetch_usd_egp()
    except Exception as exc:
        log.warning("rate fetch failed: %s", exc)
        return RATE_CACHE if RATE_CACHE.get("rate") else None
    RATE_CACHE.update(day=day, rate=fresh["rate"], updated=fresh["updated"])
    try:
        store.kv_set("usd_egp", {"day": day, "rate": fresh["rate"], "updated": fresh["updated"]})
    except Exception as exc:
        log.warning("rate cache write failed: %s", exc)
    return RATE_CACHE


def fetch_crypto_prices():
    """BTC/TON/ETH in USD from two sources that need no key: CoinGecko first,
    Kraken when CoinGecko does not answer. Raises when both fail."""
    try:
        r = requests.get("https://api.coingecko.com/api/v3/simple/price",
                         params={"ids": ",".join(coin[1] for coin in CRYPTO_COINS),
                                 "vs_currencies": "usd"}, timeout=8)
        data = r.json() or {}
        prices = {}
        for code, cg_id, _ in CRYPTO_COINS:
            usd = (data.get(cg_id) or {}).get("usd")
            if usd:
                prices[code] = float(usd)
        if prices:
            return {"prices": prices, "source": "CoinGecko"}
        log.warning("coingecko answered without prices")
    except Exception as exc:
        log.warning("coingecko failed: %s", exc)
    r = requests.get("https://api.kraken.com/0/public/Ticker",
                     params={"pair": ",".join(coin[2] for coin in CRYPTO_COINS)}, timeout=8)
    data = (r.json() or {}).get("result") or {}
    prices = {}
    for code, _, pair in CRYPTO_COINS:
        last = (data.get(pair) or {}).get("c") or []
        if last:
            prices[code] = float(last[0])
    if not prices:
        raise ValueError("no crypto price in either answer")
    return {"prices": prices, "source": "Kraken"}


def crypto_prices():
    """BTC/TON/ETH in USD, cached for ten minutes in memory and in the database.
    When both sources are down the last known prices come back marked stale."""
    now = time.time()
    if CRYPTO_CACHE["prices"] and now - CRYPTO_CACHE["at"] < CRYPTO_TTL:
        return CRYPTO_CACHE
    if CRYPTO_CACHE["prices"] and now < CRYPTO_CACHE.get("retry_at", 0):
        return CRYPTO_CACHE
    try:
        cached = store.kv_get("crypto_prices") or {}
    except Exception as exc:
        log.warning("crypto cache read failed: %s", exc)
        cached = {}
    if not isinstance(cached, dict):
        cached = {}
    if cached.get("prices") and now - float(cached.get("at") or 0) < CRYPTO_TTL:
        CRYPTO_CACHE.update(at=float(cached["at"]), prices=cached["prices"],
                            source=cached.get("source"), stale=False)
        return CRYPTO_CACHE
    try:
        fresh = fetch_crypto_prices()
    except Exception as exc:
        log.warning("crypto fetch failed: %s", exc)
        if cached.get("prices"):
            # Two dead sources cost every tap a long wait, so leave them alone
            # for two minutes and keep showing the last known prices.
            CRYPTO_CACHE.update(at=float(cached.get("at") or 0), prices=cached["prices"],
                                source=cached.get("source"), stale=True,
                                retry_at=now + 120)
            return CRYPTO_CACHE
        return None
    CRYPTO_CACHE.update(at=now, prices=fresh["prices"], source=fresh["source"], stale=False)
    try:
        store.kv_set("crypto_prices", {"at": now, "prices": fresh["prices"],
                                       "source": fresh["source"]})
    except Exception as exc:
        log.warning("crypto cache write failed: %s", exc)
    return CRYPTO_CACHE


def money(value):
    """45083.2 -> 45,083 ; 1472.48 -> 1,472 ; 0.75553 -> 0.7555"""
    value = float(value)
    if value >= 1000:
        return "{:,.0f}".format(value)
    if value >= 1:
        return "{:,.2f}".format(value)
    return "{:.4f}".format(value)


def crypto_block(rate):
    """The crypto part of the dollar screen: the dollar price of each coin and the
    same in pounds, on the same message as the dollar rate."""
    data = crypto_prices()
    text = tr("\n\n₿ <b>العملات الرقمية</b>")
    if not data:
        return text + tr("\n⚠️ مش قادر أجيب أسعار العملات الرقمية دلوقتي.")
    egp = float((rate or {}).get("rate") or 0)
    for code, _, _ in CRYPTO_COINS:
        usd = (data.get("prices") or {}).get(code)
        if not usd:
            continue
        if egp:
            text += tr("\n• %s: <b>$%s</b> ≈ <b>%s</b> جنيه") % (code, money(usd), money(usd * egp))
        else:
            text += "\n• %s: <b>$%s</b>" % (code, money(usd))
    taken = datetime.datetime.fromtimestamp(float(data.get("at") or 0), CAIRO).strftime("%H:%M")
    if data.get("stale"):
        text += tr("\n\n⚠️ المصدر مش رادّ دلوقتي، دي آخر أسعار معروفة من %s.") % taken
    else:
        text += tr("\n\nالمصدر: %s، بيتحدث كل %s دقايق") % (data.get("source") or "CoinGecko",
                                                          CRYPTO_TTL // 60)
        text += tr("\nآخر تحديث: %s") % taken
    return text


def qr_image_url(text):
    """A PNG URL Telegram can fetch itself, so the bot needs no image library."""
    return ("https://api.qrserver.com/v1/create-qr-code/?size=600x600&data="
            + quote((text or "")[:1200], safe=""))


CALC_CHARS = re.compile(r"^[0-9+\-*/%().]+$")


def safe_calc(expr):
    """A tiny calculator: numbers, + - * / % ** and parentheses. Never raw eval."""
    raw = normalise_digits(expr or "").replace("×", "*").replace("÷", "/").replace("^", "**")
    raw = raw.replace("٫", ".").replace(" ", "")
    if not raw or len(raw) > 60:
        raise ValueError(tr("اكتب مسألة أقصر."))
    if not CALC_CHARS.match(raw):
        raise ValueError(tr("الحاسبة بتفهم أرقام و + - * / % ( ) بس."))
    tree = ast.parse(raw, mode="eval")
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Load,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
               ast.USub, ast.UAdd)
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise ValueError(tr("الحاسبة بتفهم أرقام و + - * / % ( ) بس."))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow):
            right = getattr(node.right, "value", 0)
            if abs(float(right)) > 1000:
                raise ValueError(tr("الرقم كبير أوي."))
    value = eval(compile(tree, "<calc>", "eval"), {"__builtins__": {}}, {})
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(tr("مش قادر أحسب ده."))
        if abs(value) >= 1e15:
            shown = "%g" % value
        elif abs(value - round(value)) < 1e-9:
            shown = str(int(round(value)))
        else:
            shown = ("%.6f" % value).rstrip("0").rstrip(".")
    else:
        shown = str(value)
    return raw, shown


def show_tools(chat_id, message_id, tg_user):
    text = (tr("🧰 <b>أدوات يومية</b>\n\n"
               "كلها مجانية، مفيش أي تكلفة شهرية:\n"
               "📖 آية اليوم\n"
               "💵 سعر الدولار مقابل الجنيه\n"
               "🔳 QR code لأي لينك أو نص\n"
               "🧮 حاسبة سريعة\n"
               "🌤️ الطقس في أي مدينة\n"
               "🌐 ترجمة عربي/إنجليزي\n"
               "⏰ تذكير شخصي"))
    kb = [[{"text": tr("📖 آية اليوم"), "callback_data": "tool:ayah"},
           {"text": tr("💵 سعر عملات"), "callback_data": "tool:rate"}],
          [{"text": tr("🔳 QR code"), "callback_data": "tool:qr"},
           {"text": tr("🧮 حاسبة"), "callback_data": "tool:calc"}],
          [{"text": tr("🌤️ الطقس"), "callback_data": "tool:weather"},
           {"text": tr("🌐 ترجمة"), "callback_data": "tool:translate"}],
          [{"text": tr("⏰ تذكيراتي"), "callback_data": "reminders"}],
          back_row()]
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


# ---------------------------------------------------------------- weather tool
# Open-Meteo: no key, no signup, nothing to pay for. A member can type any city
# in the world; the name is resolved with Open-Meteo's geocoding endpoint, and
# when several places match the member picks one instead of the bot guessing.
# The 27 governorates are only a fast pick. The choice is stored per member with
# its coordinates, so it survives a restart. If the API does not answer, the
# screen says the weather is unavailable instead of showing a guess.
WEATHER_CITIES = [
    ("أسيوط", 27.18, 31.18), ("القاهرة", 30.04, 31.24), ("الجيزة", 30.01, 31.21),
    ("الإسكندرية", 31.20, 29.92), ("القليوبية", 30.46, 31.18), ("الدقهلية", 31.04, 31.38),
    ("الشرقية", 30.59, 31.50), ("الغربية", 30.79, 31.00), ("المنوفية", 30.55, 31.01),
    ("البحيرة", 31.03, 30.47), ("كفر الشيخ", 31.11, 30.94), ("دمياط", 31.42, 31.81),
    ("بورسعيد", 31.26, 32.30), ("الإسماعيلية", 30.60, 32.27), ("السويس", 29.97, 32.53),
    ("شمال سيناء", 31.13, 33.80), ("جنوب سيناء", 28.24, 33.62), ("الفيوم", 29.31, 30.84),
    ("بني سويف", 29.07, 31.10), ("المنيا", 28.10, 30.75), ("سوهاج", 26.56, 31.69),
    ("قنا", 26.16, 32.73), ("الأقصر", 25.69, 32.64), ("أسوان", 24.09, 32.90),
    ("البحر الأحمر", 27.26, 33.81), ("الوادي الجديد", 25.44, 30.55), ("مطروح", 31.35, 27.24),
]
WEATHER_DEFAULT = "أسيوط"
WEATHER_AT = {name: (lat, lon) for name, lat, lon in WEATHER_CITIES}
WEATHER_CACHE = {}
WEATHER_TTL_SECONDS = 600
WEATHER_MATCHES = 6         # how many places a typed name may offer

# WMO weather codes, as Open-Meteo reports them.
WMO_AR = {
    0: "صافي", 1: "صافي تقريبًا", 2: "غائم جزئيًا", 3: "غائم",
    45: "شبورة", 48: "شبورة متجمدة",
    51: "رذاذ خفيف", 53: "رذاذ", 55: "رذاذ كثيف",
    56: "رذاذ متجمد خفيف", 57: "رذاذ متجمد",
    61: "مطر خفيف", 63: "مطر", 65: "مطر غزير",
    66: "مطر متجمد خفيف", 67: "مطر متجمد",
    71: "ثلج خفيف", 73: "ثلج", 75: "ثلج كثيف", 77: "حبيبات ثلج",
    80: "زخات مطر خفيفة", 81: "زخات مطر", 82: "زخات مطر غزيرة",
    85: "زخات ثلج خفيفة", 86: "زخات ثلج",
    95: "عاصفة رعدية", 96: "عاصفة رعدية مع برَد", 99: "عاصفة رعدية شديدة مع برَد",
}


def default_place():
    lat, lon = WEATHER_AT[WEATHER_DEFAULT]
    return {"label": WEATHER_DEFAULT, "lat": lat, "lon": lon}


def weather_place(profile):
    """The place this member picked, with its coordinates, or the default."""
    try:
        row = store.weather_place(profile["id"])
    except Exception as exc:
        log.warning("weather: could not read the saved place: %s", exc)
        row = None
    if row and row.get("lat") is not None and row.get("lon") is not None:
        return {"label": row.get("city") or WEATHER_DEFAULT,
                "lat": float(row["lat"]), "lon": float(row["lon"])}
    return default_place()


def geocode_city(name):
    """Every place Open-Meteo knows by that name, in the member's language."""
    response = requests.get(
        "https://geocoding-api.open-meteo.com/v1/search",
        params={"name": name, "count": WEATHER_MATCHES, "language": "ar", "format": "json"},
        timeout=15,
    )
    raw = (response.json() or {}).get("results") or []
    items = []
    for item in raw:
        name = (item.get("name") or "").strip()
        if not name or item.get("latitude") is None or item.get("longitude") is None:
            continue
        items.append({"name": name,
                      "country": (item.get("country") or "").strip(),
                      "admin": _short_admin(item.get("admin1")),
                      "lat": float(item["latitude"]), "lon": float(item["longitude"])})
    places, seen = [], set()
    for it in items:
        # the city alone when it is the only place by that name, otherwise the
        # city and where it is, then the smaller district, then the coordinates:
        # two places that share a name must never become buttons the member
        # cannot tell apart
        candidates = [it["name"]] if len(items) == 1 else []
        if it["country"]:
            candidates.append("%s، %s" % (it["name"], it["country"]))
        if it["admin"]:
            candidates.append("%s، %s، %s" % (it["name"], it["admin"], it["country"])
                              if it["country"] else "%s، %s" % (it["name"], it["admin"]))
        if it["country"] and it["admin"]:
            candidates.append("%s (%s)" % ("%s، %s" % (it["name"], it["country"]), it["admin"]))
        label = next((c for c in candidates if c not in seen), None)
        if label is None:
            label = "%s (%.1f, %.1f)" % (it["name"], it["lat"], it["lon"])
        seen.add(label)
        places.append({"label": label[:60], "lat": it["lat"], "lon": it["lon"]})
    return places


def _short_admin(admin):
    """'محافظة أسيوط' -> 'أسيوط', so a button stays readable."""
    text = (admin or "").replace("\u200e", "").replace("\u200f", "").strip()
    for prefix in ("محافظة ", "منطقة ", "ولاية ", "Governorate of ", "Province of "):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    return text


def fetch_weather(lat, lon):
    response = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "Africa/Cairo",
            "forecast_days": 1,
        },
        timeout=15,
    )
    data = response.json() or {}
    current = data.get("current") or {}
    daily = data.get("daily") or {}
    now_temp = current.get("temperature_2m")
    high = (daily.get("temperature_2m_max") or [None])[0]
    low = (daily.get("temperature_2m_min") or [None])[0]
    if now_temp is None or high is None or low is None:
        raise ValueError("open-meteo did not return a temperature")
    rain = (daily.get("precipitation_probability_max") or [None])[0]
    return {
        "temp": float(now_temp),
        "high": float(high),
        "low": float(low),
        "code": int(current.get("weather_code") if current.get("weather_code") is not None else -1),
        "rain": None if rain is None else int(rain),
    }


def weather_now(place):
    """Cached for a few minutes per place, so a burst of members is one call."""
    key = (round(place["lat"], 2), round(place["lon"], 2))
    cached = WEATHER_CACHE.get(key)
    if cached and time.time() - cached[0] < WEATHER_TTL_SECONDS:
        return cached[1]
    reading = fetch_weather(place["lat"], place["lon"])
    WEATHER_CACHE[key] = (time.time(), reading)
    return reading


def weather_text(place, reading):
    lines = [tr("🌤️ <b>الطقس في %s</b>") % html.escape(place["label"]), ""]
    lines.append(tr("دلوقتي: <b>%s°</b> · %s") % (
        _num(round(reading["temp"])), tr(WMO_AR.get(reading["code"], "حالة مش معروفة"))))
    lines.append(tr("النهارده: من <b>%s°</b> لـ<b>%s°</b>") % (
        _num(round(reading["low"])), _num(round(reading["high"]))))
    if reading.get("rain") is None:
        lines.append(tr("احتمال المطر: مش متاح"))
    else:
        lines.append(tr("احتمال المطر: <b>%s%%</b>") % _num(reading["rain"]))
    lines.append("")
    lines.append(tr("البيانات من open-meteo.com"))
    return "\n".join(lines)


def weather_keyboard():
    return [[{"text": tr("🔄 تغيير المدينة"), "callback_data": "wcity:list"}],
            [{"text": tr("🔄 تحديث"), "callback_data": "tool:weather"}], back_row()]


def show_weather(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    place = weather_place(profile)
    try:
        reading = weather_now(place)
    except Exception as exc:
        log.warning("weather: open-meteo failed for %s: %s", place["label"], exc)
        edit(chat_id, message_id,
             tr("🌤️ <b>الطقس</b>\n\nمش متاح دلوقتي — المصدر مش بيرد. جرّب تاني بعد شوية."),
             [[{"text": tr("🔄 جرّب تاني"), "callback_data": "tool:weather"}],
              [{"text": tr("🔄 تغيير المدينة"), "callback_data": "wcity:list"}], back_row()])
        return
    edit(chat_id, message_id, weather_text(place, reading), weather_keyboard())


def show_weather_cities(chat_id, message_id, tg_user):
    """The Egyptian governorates as a fast pick, plus typing any city in the world."""
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    current = weather_place(profile)["label"]
    rows, row = [], []
    for name, _lat, _lon in WEATHER_CITIES:
        label = "✅ %s" % name if name == current else name
        row.append({"text": label, "callback_data": "wcity:%s" % name})
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([{"text": tr("🔎 اكتب اسم مدينة تانية"), "callback_data": "wcity:type"}])
    rows.append([{"text": tr("🔙 الطقس"), "callback_data": "tool:weather"}])
    edit(chat_id, message_id,
         tr("📍 <b>اختار المحافظة</b>\n\nهتتحفظ ليك، وتقدر تغيّرها في أي وقت. "
            "ولو بره مصر، اكتب اسم المدينة."), rows)


def ask_weather_city(chat_id, message_id, tg_user):
    SESSIONS[chat_id] = {"step": "weather_city"}
    edit(chat_id, message_id,
         tr("🔎 <b>اكتب اسم المدينة</b>\n\nأي مدينة في العالم، بالعربي أو بالإنجليزي."),
         [[{"text": tr("إلغاء"), "callback_data": "wcity:list"}], back_row()])


def save_weather_place(chat_id, message_id, place, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        store.set_weather_place(profile["id"], place["label"], place["lat"], place["lon"])
    except Exception as exc:
        log.warning("weather: could not save the place: %s", exc)
    show_weather(chat_id, message_id, tg_user)


def set_weather_city(chat_id, message_id, city, tg_user):
    if city not in WEATHER_AT:
        show_weather_cities(chat_id, message_id, tg_user)
        return
    lat, lon = WEATHER_AT[city]
    save_weather_place(chat_id, message_id, {"label": city, "lat": lat, "lon": lon}, tg_user)


def handle_weather_text(chat_id, tg_user, text):
    """A typed city: one match is used, several are offered, none says so."""
    name = (text or "").strip()[:60]
    if len(name) < 2:
        send(chat_id, tr("اكتب اسم المدينة كامل."),
             [[{"text": tr("إلغاء"), "callback_data": "wcity:list"}], back_row()])
        return
    try:
        places = geocode_city(name)
    except Exception as exc:
        log.warning("weather: geocoding failed for %r: %s", name, exc)
        send(chat_id, tr("🔎 مش قادر أدور على المدينة دلوقتي — المصدر مش بيرد. جرّب تاني بعد شوية."),
             [[{"text": tr("إلغاء"), "callback_data": "wcity:list"}], back_row()])
        return
    if not places:
        send(chat_id, tr("مفيش مدينة بالاسم ده. جرّب تكتبه بالإنجليزي أو بشكل تاني."),
             [[{"text": tr("🔎 جرّب تاني"), "callback_data": "wcity:type"}],
              [{"text": tr("إلغاء"), "callback_data": "wcity:list"}], back_row()])
        return
    if len(places) == 1:
        SESSIONS.pop(chat_id, None)
        place = places[0]
        send(chat_id, tr("📍 %s") % html.escape(place["label"]))
        save_weather_place(chat_id, None, place, tg_user)
        return
    SESSIONS[chat_id] = {"step": "weather_pick", "weather_places": places}
    rows = [[{"text": p["label"], "callback_data": "wgeo:%s" % i}] for i, p in enumerate(places)]
    rows.append([{"text": tr("إلغاء"), "callback_data": "wcity:list"}])
    send(chat_id, tr("📍 <b>فيه أكتر من مدينة بالاسم ده</b>\n\nاختار اللي انت عايزها:"), rows)


def pick_weather_place(chat_id, message_id, index, tg_user):
    session = SESSIONS.get(chat_id) or {}
    places = session.get("weather_places") or []
    try:
        place = places[int(index)]
    except (ValueError, IndexError):
        send(chat_id, tr("الاختيار ده مابقاش متاح. اكتب اسم المدينة تاني."),
             [[{"text": tr("🔎 اكتب الاسم"), "callback_data": "wcity:type"}], back_row()])
        return
    SESSIONS.pop(chat_id, None)
    save_weather_place(chat_id, message_id, place, tg_user)


# ------------------------------------------------------------- translation tool
# MyMemory's public endpoint: no key, no signup, and a published daily allowance
# counted in characters (5,000 a day per address without a contact email, 50,000
# with one). One request takes at most 500 bytes, so a member sends a short
# phrase. The bot keeps its own per-member daily cap so one person cannot spend
# the whole allowance, and it never shows a translation it did not receive.
TRANSLATE_DAILY_CHARS = 500      # per member, per day
TRANSLATE_MAX_CHARS = 180        # short phrase, comfortably inside 500 bytes
TRANSLATE_CACHE = {}
TRANSLATE_TTL_SECONDS = 6 * 3600


class TranslateLimit(Exception):
    """The provider's own free allowance is used up until tomorrow."""


def looks_arabic(text):
    arabic = sum(1 for ch in text if "\u0600" <= ch <= "\u06ff")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return arabic > 0 and arabic >= latin


def translate_pair(text):
    """Arabic goes to English; anything else goes to Arabic."""
    return ("ar", "en") if looks_arabic(text) else ("en", "ar")


def mymemory_translate(text, source, target):
    params = {"q": text, "langpair": "%s|%s" % (source, target)}
    email = (os.environ.get("MYMEMORY_EMAIL") or "").strip()
    if email:
        params["de"] = email
    response = requests.get("https://api.mymemory.translated.net/get",
                            params=params, timeout=15)
    data = response.json() or {}
    out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if "MYMEMORY WARNING" in out.upper():
        raise TranslateLimit(out)
    if str(data.get("responseStatus")) != "200" or not out:
        raise ValueError("mymemory said %s: %s" % (data.get("responseStatus"),
                                                   data.get("responseDetails")))
    return html.unescape(out)


def translate_used_today(profile):
    try:
        return int(store.translate_chars_today(profile["id"], today_key()) or 0)
    except Exception as exc:
        log.warning("translate: could not read today's usage: %s", exc)
        return 0


def show_translate(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    left = max(0, TRANSLATE_DAILY_CHARS - translate_used_today(profile))
    edit(chat_id, message_id,
         tr("🌐 <b>ترجمة</b>\n\n"
            "اكتب كلمة أو جملة قصيرة وأنا أترجمها.\n"
            "العربي بيتترجم إنجليزي، والإنجليزي بيتترجم عربي.\n\n"
            "فاضل لك <b>%s</b> حرف النهارده. مجانية ومفيش نقاط.") % _num(left),
         [[{"text": tr("✍️ ابعت النص"), "callback_data": "trn:type"}], back_row()])


def ask_translate_text(chat_id, message_id, tg_user):
    SESSIONS[chat_id] = {"step": "translate"}
    edit(chat_id, message_id,
         tr("✍️ <b>اكتب النص</b>\n\nجملة قصيرة لحد %s حرف.") % _num(TRANSLATE_MAX_CHARS),
         [[{"text": tr("إلغاء"), "callback_data": "tool:translate"}], back_row()])


def handle_translate_text(chat_id, tg_user, text):
    """One short phrase in, one translation out, or a plain reason it is not there."""
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    SESSIONS.pop(chat_id, None)
    phrase = (text or "").strip()
    if len(phrase) < 2:
        send(chat_id, tr("ابعت كلمة أو جملة عايز تترجمها."),
             [[{"text": tr("✍️ ابعت النص"), "callback_data": "trn:type"}], back_row()])
        return
    if len(phrase) > TRANSLATE_MAX_CHARS:
        send(chat_id, tr("النص طويل. ابعت جملة قصيرة لحد %s حرف.")
             % _num(TRANSLATE_MAX_CHARS),
             [[{"text": tr("✍️ ابعت النص"), "callback_data": "trn:type"}], back_row()])
        return
    left = TRANSLATE_DAILY_CHARS - translate_used_today(profile)
    if left < len(phrase):
        send(chat_id, tr("وصلت لحد الترجمة النهارده. الترجمة هترجع تشتغل بكرة."),
             [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}], back_row()])
        return
    source, target = translate_pair(phrase)
    key = (phrase, source, target)
    cached = TRANSLATE_CACHE.get(key)
    if cached and time.time() - cached[0] < TRANSLATE_TTL_SECONDS:
        send_translation(chat_id, phrase, cached[1])
        return
    try:
        out, via = translate_phrase(phrase, source, target)
    except TranslateLimit as exc:
        log.warning("translate: the provider's free allowance is used up: %s", exc)
        send(chat_id, tr("حد الترجمة المجاني خلص النهارده. هيرجع يشتغل بكرة."),
             [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}], back_row()])
        return
    except Exception as exc:
        log.warning("translate: the provider failed: %s", exc)
        send(chat_id, tr("الترجمة مش متاحة دلوقتي — جرّب تاني بعد شوية."),
             [[{"text": tr("🔄 جرّب تاني"), "callback_data": "trn:type"}], back_row()])
        return
    TRANSLATE_CACHE[key] = (time.time(), out)
    try:
        store.add_translate_chars(profile["id"], today_key(), len(phrase))
    except Exception as exc:
        log.warning("translate: could not record today's usage: %s", exc)
    send_translation(chat_id, phrase, out, via)


def translate_phrase(phrase, source, target):
    """MyMemory first (free), then the owner's key when it is available."""
    try:
        return mymemory_translate(phrase, source, target), "mymemory"
    except TranslateLimit:
        raise
    except Exception as exc:
        log.warning("translate: the free provider failed: %s", exc)
        out = ai_translate(phrase, target)
        if not out:
            raise
        return out, "ai"


def ai_translate(phrase, target):
    """A translation from the owner's key, or None. Never raises."""
    if not growth_on("ai_translate_enabled") or not ai_ready():
        return None
    names = {"ar": "Arabic", "en": "English", "ru": "Russian"}
    prompt = ("Translate the text into %s. Answer with the translation only, no notes.\n\n%s"
              % (names.get(target, target), phrase))
    return ai_call(prompt, timeout=25)


def send_translation(chat_id, phrase, out, via="mymemory"):
    if via == "mymemory":
        text = tr("🌐 <b>الترجمة</b>\n\n<b>%s</b>\n\n<i>الأصل:</i> %s\n\n"
                  "من MyMemory — مجاني.") % (html.escape(out), html.escape(phrase))
    else:
        text = tr("🌐 <b>الترجمة</b>\n\n<b>%s</b>\n\n<i>الأصل:</i> %s\n\n"
                  "ترجمة آلية.") % (html.escape(out), html.escape(phrase))
    send(chat_id, text,
         [[{"text": tr("🔄 ترجمة تانية"), "callback_data": "trn:type"}], back_row()])


def tool_screen(chat_id, message_id, which, tg_user):
    if which == "ayah":
        row = ayah_of_day()
        if not row:
            edit(chat_id, message_id, tr("مش قادر أجيب آية اليوم دلوقتي. جرّب تاني بعد شوية."),
                 [[{"text": tr("🔄 جرّب تاني"), "callback_data": "tool:ayah"}], back_row()])
            return
        text = (tr("📖 <b>آية اليوم</b>\n\n«%s»\n\nسورة %s — آية %s")
                % (row.get("text"), row.get("surah") or "", row.get("number") or ""))
        edit(chat_id, message_id, text, [[{"text": tr("🔙 رجوع"), "callback_data": "tools"}], back_row()])
        return
    if which == "weather":
        show_weather(chat_id, message_id, tg_user)
        return
    if which == "translate":
        show_translate(chat_id, message_id, tg_user)
        return
    if which == "rate":
        data = usd_egp()
        if not data:
            edit(chat_id, message_id, tr("مش قادر أجيب سعر الدولار دلوقتي. جرّب تاني بعد شوية."),
                 [[{"text": tr("🔄 جرّب تاني"), "callback_data": "tool:rate"}], back_row()])
            return
        updated = (data.get("updated") or "").strip()
        text = tr("💵 <b>الدولار النهاردة</b>\n\n1 دولار = <b>%s</b> جنيه\n\nالمصدر: open.er-api.com") % (
            ("%.2f" % float(data["rate"])))
        if updated:
            text += tr("\nآخر تحديث من المصدر: %s") % html.escape(updated)
        text += tr("\n\nالسعر بيتحدث مرة كل يوم.")
        text += crypto_block(data)
        edit(chat_id, message_id, text, [[{"text": tr("🔄 تحديث"), "callback_data": "tool:rate"}], back_row()])
        return
    if which == "qr":
        SESSIONS[chat_id] = {"step": "qr"}
        edit(chat_id, message_id,
             tr("🔳 <b>QR code</b>\n\nابعت اللينك أو النص اللي عايزه في صورة QR:"),
             [[{"text": tr("إلغاء"), "callback_data": "tools"}], back_row()])
        return
    if which == "calc":
        SESSIONS[chat_id] = {"step": "calc"}
        edit(chat_id, message_id,
             tr("🧮 <b>حاسبة</b>\n\nابعت المسألة، مثال: <code>1250 * 12</code> أو <code>(90 + 10) / 4</code>"),
             [[{"text": tr("إلغاء"), "callback_data": "tools"}], back_row()])
        return
    show_tools(chat_id, message_id, tg_user)


def send_qr(chat_id, text, tg_user):
    if len((text or "").strip()) < 2:
        send(chat_id, tr("ابعت نص أو لينك أطول من كده."), [[{"text": tr("🔳 تاني"), "callback_data": "tool:qr"}], back_row()])
        return
    photo = qr_image_url(text.strip())
    result = send_photo(chat_id, photo, tr("🔳 QR جاهز: %s") % html.escape(text.strip()[:120]))
    log.info("qr for %s: %s", tg_user.get("id"), "sent" if result else "failed")
    if not result:
        send(chat_id, tr("مش قادر أعمل الصورة دلوقتي. جرّب تاني بعد شوية."),
             [[{"text": tr("🔳 تاني"), "callback_data": "tool:qr"}], back_row()])


def do_calc(chat_id, text, tg_user):
    try:
        expr, value = safe_calc(text)
    except ValueError as exc:
        send(chat_id, "%s\n\n%s" % (html.escape(str(exc)), tr("مثال: <code>1250 * 12</code>")),
             [[{"text": tr("🧮 تاني"), "callback_data": "tool:calc"}], back_row()])
        return
    send(chat_id, tr("🧮 <code>%s</code> = <b>%s</b>") % (html.escape(expr), value),
         [[{"text": tr("🧮 تاني"), "callback_data": "tool:calc"}], back_row()])


# ------------------------------------------------------------- personal reminders
# «فكرني بكرة الساعة 5 أدفع الفاتورة». The bot stores the reminder and a small
# background loop in worker.py sends it when its time comes.
REMIND_TRIGGERS = ("فكرني", "فكرّني", "فكرنى", "ذكرني", "ذكرّني", "افتكرني", "remind me", "напомни")


def is_reminder_request(text):
    low = normalise_digits(text or "").lower()
    return any(word in low for word in REMIND_TRIGGERS)


def reminder_duration(text):
    """Minutes from «بعد ٣٠ دقيقة» / «بعد ساعتين» / «بعد نص ساعة», or None."""
    t = normalise_digits(text)
    if re.search(r"بعد\s*نص\s*ساعة", t):
        return 30
    if re.search(r"بعد\s*ربع\s*ساعة", t):
        return 15
    m = re.search(r"بعد\s*(\d{1,4})\s*(?:دقيقة|دقيقه|دقايق|دقائق|min|mins|minute|minutes)", t)
    if m:
        return int(m.group(1))
    m = re.search(r"بعد\s*(\d{1,3})\s*(?:ساعة|ساعه|ساعات|hour|hours)", t)
    if m:
        return int(m.group(1)) * 60
    if re.search(r"بعد\s*ساعتين|بعد\s*ساعتان", t):
        return 120
    if re.search(r"بعد\s*ساعة|بعد\s*ساعه", t):
        return 60
    m = re.search(r"بعد\s*(\d{1,2})\s*(?:يوم|أيام|ايام|day|days)", t)
    if m:
        return int(m.group(1)) * 24 * 60
    if re.search(r"بعد\s*يوم", t):
        return 24 * 60
    m = re.search(r"in\s*(\d{1,3})\s*(?:min|mins|minutes)", t)
    if m:
        return int(m.group(1))
    m = re.search(r"in\s*(\d{1,2})\s*(?:hour|hours)", t)
    if m:
        return int(m.group(1)) * 60
    return None


def reminder_day_offset(text):
    t = normalise_digits(text)
    if re.search(r"بعد\s*بكرة|بعد\s*بكره|بعد\s*غد|day after tomorrow", t):
        return 2
    if re.search(r"بكرة|بكره|غدا|غداً|tomorrow", t):
        return 1
    return 0


def reminder_clock(text):
    """(hour, minute) from «الساعة 5» / «الساعة 5:30» / «5 مساءً», or None."""
    t = normalise_digits(text)
    m = re.search(r"(?:الساعة|الساعه)\s*(\d{1,2})(?::(\d{2}))?", t) or re.search(r"\b(\d{1,2}):(\d{2})\b", t)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if hour > 23 or minute > 59:
        return None
    evening = re.search(r"مساء|مساءً|بالليل|بعد الضهر|بعد الظهر|العصر|pm", t)
    morning = re.search(r"الصبح|الفجر|صباح|am", t)
    if evening and hour < 12:
        hour += 12
    elif morning and hour == 12:
        hour = 0
    elif not evening and not morning and 1 <= hour <= 11:
        hour += 12  # «الساعة 5» means 5 in the evening unless they said otherwise
    return hour, minute


TIME_WORDS = (
    r"(?:الساعة|الساعه)\s*\d{1,2}(?::\d{2})?", r"\b\d{1,2}:\d{2}\b",
    r"بعد\s*(?:نص|ربع)\s*ساعة", r"بعد\s*\d{1,4}\s*(?:دقيقة|دقيقه|دقايق|دقائق|min|mins|minute|minutes)",
    r"بعد\s*\d{1,3}\s*(?:ساعة|ساعه|ساعات|ساعتين|ساعتان|hour|hours)",
    r"بعد\s*(?:ساعة|ساعه|ساعتين|ساعتان)", r"بعد\s*\d{1,2}\s*(?:يوم|أيام|ايام|day|days)",
    r"بعد\s*يوم", r"بعد\s*بكرة|بعد\s*بكره|بعد\s*غد", r"بكرة|بكره|غدا|غداً|tomorrow|today",
    r"النهاردة|النهارده|اليوم", r"الصبح|بالليل|مساءً|مساء|بعد الضهر|بعد الظهر|العصر|صباح",
    r"in\s*\d{1,3}\s*(?:min|mins|minutes|hour|hours)", r"\bpm\b|\bam\b",
)


def parse_reminder(text, now=None):
    """(due time in Cairo, what to remind about) or (None, None) when it is unclear."""
    now = now or local_now()
    raw = normalise_digits((text or "").strip())
    low = raw.lower()
    cut = None
    for word in REMIND_TRIGGERS:
        pos = low.find(word)
        if pos >= 0:
            cut = (pos, word)
            break
    if not cut:
        return None, None
    body = (raw[:cut[0]] + " " + raw[cut[0] + len(cut[1]):]).strip(" :،,-")
    minutes = reminder_duration(body)
    offset = reminder_day_offset(body)
    clock = reminder_clock(body)
    if minutes:
        due = now + datetime.timedelta(minutes=minutes)
    elif clock:
        hour, minute = clock
        due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if offset:
            due += datetime.timedelta(days=offset)
        elif due <= now:
            due += datetime.timedelta(days=1)  # that time already passed today
    elif offset:
        due = (now + datetime.timedelta(days=offset)).replace(hour=9, minute=0, second=0, microsecond=0)
    else:
        return None, None
    what = body
    for pattern in TIME_WORDS:
        what = re.sub(pattern, " ", what, flags=re.IGNORECASE)
    what = re.sub(r"^(?:إن|ان|أن|على|علي|عشان|بخصوص|بشأن)\s+", "", what.strip())
    what = re.sub(r"\s+", " ", what).strip(" :،,.-")
    return due, what[:300]


def when_text(due, now=None):
    now = now or local_now()
    days = (due.date() - now.date()).days
    label = {0: tr("النهاردة"), 1: tr("بكرة"), 2: tr("بعد بكرة")}.get(days) or due.strftime("%Y-%m-%d")
    return tr("%s الساعة %s") % (label, due.strftime("%H:%M"))


def start_reminder(chat_id, message_id, tg_user):
    text = (tr("⏰ <b>تذكير شخصي</b>\n\n"
               "اكتب رسالتك بالشكل ده:\n"
               "<code>فكرني بكرة الساعة 5 أدفع الفاتورة</code>\n\n"
               "بفهم: بكرة / النهاردة / بعد ٣٠ دقيقة / بعد ساعتين / الساعة ٥:٣٠ مساءً."))
    kb = [[{"text": tr("📋 تذكيراتي"), "callback_data": "reminders"}], back_row()]
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def handle_reminder_text(chat_id, tg_user, text):
    due, what = parse_reminder(text)
    if not due:
        send(chat_id, tr("مش فاهم الوقت 🤔\n\nاكتبها كده: <code>فكرني بكرة الساعة 5 أدفع الفاتورة</code>"),
             [[{"text": tr("📋 تذكيراتي"), "callback_data": "reminders"}], back_row()])
        return
    now = local_now()
    if due <= now + datetime.timedelta(minutes=1):
        send(chat_id, tr("الوقت ده عدّى خلاص. ابعت وقت جاي."), [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
        return
    if due > now + datetime.timedelta(days=365):
        send(chat_id, tr("أقرب من سنة، لو سمحت."), [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
        return
    try:
        mine = store.my_reminders(tg_user.get("id"), limit=50)
        if len(mine) >= 20:
            send(chat_id, tr("عندك 20 تذكير مستنيين. امسح واحد الأول من «📋 تذكيراتي»."),
                 [[{"text": tr("📋 تذكيراتي"), "callback_data": "reminders"}], back_row()])
            return
        store.add_reminder(tg_user.get("id"), what or tr("تذكير"), due)
    except Exception as exc:
        log.warning("add_reminder failed: %s", exc)
        send(chat_id, tr("التذكيرات لسه بتتظبط على السيرفر. جرّب تاني بعد شوية."),
             [[{"text": tr("🏠 القائمة"), "callback_data": "menu"}]])
        return
    send(chat_id, tr("⏰ تمام، هفكرك %s:\n<b>%s</b>") % (when_text(due, now), html.escape(what or tr("تذكير"))),
         [[{"text": tr("📋 تذكيراتي"), "callback_data": "reminders"}], back_row()])


def show_reminders(chat_id, message_id, tg_user):
    try:
        rows = store.my_reminders(tg_user.get("id"), limit=10)
    except Exception as exc:
        log.warning("my_reminders failed: %s", exc)
        rows = []
    if not rows:
        edit(chat_id, message_id,
             tr("📋 <b>تذكيراتي</b>\n\nمفيش تذكيرات. اكتب مثلاً:\n<code>فكرني بكرة الساعة 5 أدفع الفاتورة</code>"),
             [[{"text": tr("⏰ تذكير جديد"), "callback_data": "remind"}], back_row()])
        return
    lines = []
    kb = []
    for row in rows:
        due = row.get("due_at")
        due_local = None
        if isinstance(due, str):
            try:
                due_local = datetime.datetime.fromisoformat(due.replace("Z", "+00:00")).astimezone(CAIRO)
            except Exception:
                due_local = None
        elif due:
            try:
                due_local = due.astimezone(CAIRO)
            except Exception:
                due_local = None
        when = when_text(due_local) if due_local else ""
        lines.append(tr("• %s — %s") % (when, html.escape((row.get("text") or "")[:80])))
        kb.append([{"text": tr("🗑️ امسح: %s") % ((row.get("text") or "")[:24]), "callback_data": "rdel:%s" % row.get("id")}])
    kb.append([{"text": tr("⏰ تذكير جديد"), "callback_data": "remind"}])
    kb.append(back_row())
    edit(chat_id, message_id, tr("📋 <b>تذكيراتي</b>\n\n%s") % "\n".join(lines), kb)


def delete_reminder(chat_id, message_id, reminder_id, tg_user):
    try:
        store.delete_reminder(int(reminder_id), tg_user.get("id"))
    except (TypeError, ValueError):
        log.warning("delete_reminder: bad reminder id %r", reminder_id)
    except Exception as exc:
        log.warning("delete_reminder failed: %s", exc)
    show_reminders(chat_id, message_id, tg_user)


def reminder_sweep():
    """Send every reminder whose time has come. Called from the worker loop."""
    try:
        if int(store.setting("reminders_enabled", 1) or 0) != 1:
            return 0
    except Exception:
        pass
    try:
        rows = store.due_reminders(limit=50)
    except Exception as exc:
        log.warning("reminder sweep skipped: %s", exc)
        return 0
    sent = 0
    for row in rows or []:
        try:
            store.mark_reminder_sent(row.get("id"))
            try:
                set_lang((store.linked_profile(row.get("telegram_id")) or {}).get("language"))
            except Exception:
                set_lang(DEFAULT_LANG)
            send(row.get("telegram_id"),
                 tr("⏰ <b>تذكير</b>\n\n%s") % html.escape(row.get("text") or ""),
                 [[{"text": tr("🧰 أدوات"), "callback_data": "tools"}], back_row()])
            sent += 1
        except Exception:
            log.exception("reminder %s failed", row.get("id"))
    if sent:
        log.info("reminders sent: %s", sent)
    return sent


# --------------------------------------------------------------- weekly contest
# Accounts that take no part in the weekly contest: the owner's own account,
# whose 10,000,000 admin grant would otherwise win every week. They are dropped
# from the ranking before the places are counted, so the top three real members
# are paid.
CONTEST_EXCLUDED = {"299b51e2-a32a-4d6f-a4a3-64a08b88feaf"}


# The top three earners of the week that just finished get a bonus. The award is
# paid by public.bot_award_week, which refuses a second payment for the same week
# and place, so a restart or an overlapping run can never pay twice.
def week_window(now=None):
    """(start, end, key) of the last contest week that finished, in Cairo time."""
    now = now or local_now()
    try:
        weekday = int(store.setting("contest_weekday", 4) or 4) % 7
    except Exception:
        weekday = 4
    end = now.replace(hour=23, minute=59, second=0, microsecond=0)
    end = end - datetime.timedelta(days=(end.weekday() - weekday) % 7)
    if end > now:
        end -= datetime.timedelta(days=7)
    start = end - datetime.timedelta(days=7)
    return start, end, "W%s" % start.date().isoformat()


def contest_sweep(now=None):
    """Pay the weekly bonus once, then stay quiet until the next week ends."""
    try:
        if int(store.setting("contest_enabled", 0) or 0) != 1:
            return 0
    except Exception:
        return 0
    start, end, week = week_window(now)
    marker = "contest_done:" + week
    try:
        if store.kv_get(marker):
            return 0
    except Exception:
        pass
    # The contest starts when this code first runs: a week that finished before
    # that is marked as skipped, never paid, so nothing is handed out retroactively.
    try:
        started = store.kv_get("contest_started")
    except Exception:
        started = None
    if not started:
        started = {"at": local_now().isoformat()}
        try:
            store.kv_set("contest_started", started)
        except Exception as exc:
            log.warning("contest start marker failed: %s", exc)
        log.info("weekly contest: starts now (%s), nothing paid for earlier weeks", started["at"])
        return 0
    try:
        started_at = datetime.datetime.fromisoformat(started.get("at"))
    except Exception:
        started_at = None
    if started_at and end < started_at:
        try:
            store.kv_set(marker, {"week": week, "paid": 0, "skipped": "week ended before the contest started"})
        except Exception:
            pass
        log.info("weekly contest %s: ended before the contest started, nothing paid", week)
        return 0
    if started_at and start < started_at:
        start = started_at  # the first week counts only from the day the contest started
    places = 3 + len(CONTEST_EXCLUDED)
    try:
        top = store.week_earners(start, end, limit=places)
    except Exception as exc:
        log.warning("weekly earners failed (%s), ranking by total points instead", exc)
        try:
            top = store.top_members(limit=places)
        except Exception as exc2:
            log.warning("contest leaderboard unavailable: %s", exc2)
            return 0
    # An excluded account keeps its points; it just never takes a place.
    top = [row for row in (top or [])
           if str((row or {}).get("user_id") or "").lower() not in CONTEST_EXCLUDED][:3]
    try:
        bonuses = [int(store.setting("contest_bonus_%s" % place, default) or 0)
                   for place, default in ((1, 200), (2, 100), (3, 50))]
    except Exception:
        bonuses = [200, 100, 50]
    paid = 0
    for place, row in enumerate(top or [], start=1):
        amount = bonuses[place - 1] if place <= len(bonuses) else 0
        user_id = (row or {}).get("user_id")
        if not user_id or amount <= 0:
            continue
        try:
            if not store.award_week(week, place, user_id, amount):
                continue
        except Exception as exc:
            log.warning("contest award %s place %s failed: %s", week, place, exc)
            continue
        paid += 1
        notify(user_id, tr("🏆 <b>مبروك!</b>\n\nانت من أعلى 3 في نقاط الأسبوع (%s).\n"
                           "المركز %s: +%s نقطة اتضافت لرصيدك.\n\nشكرًا لمشاركتك في إحالاتي 🤝")
               % (week, place, amount))
    try:
        store.kv_set(marker, {"week": week, "paid": paid, "at": local_now().isoformat()})
    except Exception as exc:
        log.warning("contest marker write failed: %s", exc)
    log.info("weekly contest %s: %s bonus(es) paid", week, paid)
    if paid:
        try:
            admin = store.admin_telegram_id()
        except Exception:
            admin = None
        tg = admin.get("telegram_id") if isinstance(admin, dict) else admin
        if tg:
            send(tg, tr("🏆 مسابقة الأسبوع %s خلصت: %s فايز خدوا البونص.") % (week, paid))
    return paid


# ---------------------------------------------------------------- growth posts
# The owner's channel gets one short post a day at 20:00 Cairo, and a member who
# has invited nobody gets one nudge two days after joining. Both stay silent
# until the copy is approved: the switches are app_settings rows
# (autopost_enabled, nudge_enabled), so turning them on needs no deploy.
GROWTH_KINDS = ("offer", "tip", "top")
POST_FOOTER = "@EhalatyaiBot"


def growth_on(key):
    try:
        return int(store.setting(key, 0) or 0) == 1
    except Exception:
        return False


def autopost_channel():
    try:
        return store.setting_text("autopost_channel") or "@Easycash26"
    except Exception:
        return "@Easycash26"


def real_members():
    """Members who are not test accounts, straight from the database."""
    try:
        row = store.account_counts() or {}
        return int(row.get("real_members") or 0)
    except Exception as exc:
        log.warning("real member count failed: %s", exc)
        return None


def offer_post_text():
    slots = int(limits.get("min_slots", 10) or 10)
    reward = int(limits.get("min_reward", 1000) or 1000)
    fee = int(limits.get("publish_cost", 10) or 10)
    return tr("📌 <b>انشر قناتك عندنا</b>\n\n"
              "على بوت إحالاتي تنشر قناتك أو جروبك أو بوتك، والأعضاء يعملوا المهمة وياخدوا نقاط.\n\n"
              "• أقل إعلان: <b>%s</b> أشخاص\n"
              "• كل شخص: <b>%s</b> نقطة\n\n"
              "يعني أقل إعلان = <b>%s</b> نقطة.\n\n%s") % (
        _num(slots), _num(reward), _num(slots * reward + fee), POST_FOOTER)


def tip_post_text():
    return tr("💡 <b>نصيحة سريعة</b>\n\n"
              "لينك الإحالة بتاعك جوه البوت: «💰 رصيدي» ← «🔗 لينك الإحالة».\n\n"
              "كل واحد يسجّل من لينكك = <b>%s نقطة</b> ليك بعد أول مهمة يعملها.\n\n"
              "ابعت اللينك لحد النهارده، ولحد تاني بكره.\n\n%s") % (
        _num(limits.get("referral_bonus", 0)), POST_FOOTER)


def top_post_text(rows, counts):
    lines = [tr("🏆 <b>TOP القنوات</b>"), ""]
    for place, row in enumerate(rows, 1):
        who = html.escape(row.get("title") or row.get("handle") or "")
        count = counts.get(row.get("id"))
        if isinstance(count, int):
            lines.append(tr("%s. %s — <b>%s</b> عضو") % (place, who, _num(count)))
        else:
            lines.append(tr("%s. %s") % (place, who))
    lines.append("")
    lines.append(tr("الترتيب من عدد أعضاء القناة الحقيقي."))
    lines.append("")
    lines.append(POST_FOOTER)
    return "\n".join(lines)


def contest_post_text():
    """The contest reminder. Unused until the reward numbers are approved."""
    return tr("🏆 <b>مسابقة الأسبوع</b>\n\n"
              "مسابقة بين أعضاء البوت على أعلى نقاط.\n\n"
              "التفاصيل والأرقام هتتعلن هنا.\n\n%s") % POST_FOOTER


def daily_post_kind(day):
    return GROWTH_KINDS[day.toordinal() % len(GROWTH_KINDS)]


def daily_post_sweep(now=None, force=False):
    """One post a day on the owner's channel. Returns the Telegram message id."""
    if not force and not growth_on("autopost_enabled"):
        return None
    now = now or local_now()
    if not force and now.hour < 20:
        return None
    day = now.date()
    try:
        if not force and store.channel_posted(day):
            return None
    except Exception as exc:
        log.warning("daily post: could not read today's record: %s", exc)
    handle = autopost_channel()
    kind = daily_post_kind(day)
    if kind == "offer":
        text = offer_post_text()
    elif kind == "tip":
        text = tip_post_text()
    else:
        try:
            rows = (store.top_channels() or [])[:3]
        except Exception as exc:
            log.warning("daily post: top_channels failed: %s", exc)
            rows = []
        if rows:
            text = top_post_text(rows, {r.get("id"): top_member_count(r) for r in rows})
        else:
            kind, text = "tip", tip_post_text()
    chat = call("getChat", chat_id=handle) or {}
    target = chat.get("id") or handle
    sent = send_growth_post(target, kind, text)
    if not sent:
        log.warning("daily post: %s refused the post", handle)
        return None
    message_id = sent.get("message_id") if isinstance(sent, dict) else None
    log.info("daily post %s to %s: message_id=%s", kind, handle, message_id)
    try:
        store.record_channel_post(day, kind, target if isinstance(target, int) else None, message_id)
    except Exception as exc:
        log.warning("daily post: could not record it: %s", exc)
    return message_id


def growth_image(kind):
    """The file_id Telegram gave us when this image was uploaded once."""
    try:
        stored = store.kv_get("growth_images") or {}
    except Exception:
        return None
    return (stored or {}).get(kind)


def send_growth_post(chat_id, kind, text):
    """Photo + caption when the image is uploaded, plain text otherwise."""
    file_id = growth_image(kind)
    if file_id:
        return send_photo(chat_id, file_id, text)
    log.info("daily post: no image uploaded for %s yet, sending text only", kind)
    return send(chat_id, text)


def share_url(link):
    return "https://t.me/share/url?url=%s&text=%s" % (
        quote(link, safe=""), quote(tr("انضم لبوت إحالاتي وسجّل من اللينك ده"), safe=""))


def share_bot_text(profile):
    link = store.invite_link(profile.get("invite_code"))
    return tr("📤 <b>شارك البوت</b>\n\n"
              "الرسالة دي جاهزة، ابعتها لأصحابك زي ما هي:\n\n"
              "«جرّب بوت إحالاتي: انشر قناتك أو جروبك، واعمل مهام غيرك واجمع نقاط.\n"
              "سجّل من اللينك ده: %s»\n\n"
              "كل واحد يسجّل من اللينك ده تاخد <b>%s نقطة</b> بعد أول مهمة يعملها.") % (
        html.escape(link), _num(limits.get("referral_bonus", 0)))


def show_share(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    link = store.invite_link(profile.get("invite_code"))
    edit(chat_id, message_id, share_bot_text(profile),
         [[{"text": tr("📤 شارك اللينك"), "url": share_url(link)}], back_row()])


def nudge_text(link):
    return tr("👋 <b>لسه محدش سجّل من لينكك</b>\n\n"
              "انت معانا بقالك يومين. لينك الإحالة بتاعك:\n\n<code>%s</code>\n\n"
              "كل واحد يسجّل من اللينك ده = <b>%s نقطة</b> ليك بعد أول مهمة يعملها.") % (
        html.escape(link), _num(limits.get("referral_bonus", 0)))


def nudge_keyboard(link):
    return [[{"text": tr("📤 شارك اللينك"), "url": share_url(link)}], back_row()]


def nudge_sweep(limit=50):
    """One nudge per member, two days after joining, only if they invited nobody."""
    if not growth_on("nudge_enabled"):
        return 0
    try:
        rows = store.nudge_candidates(48, 72, limit)
    except Exception as exc:
        log.warning("nudge: could not read candidates: %s", exc)
        return 0
    sent = 0
    for row in rows:
        link = store.invite_link(row.get("invite_code"))
        previous = current_lang()
        set_lang(row.get("language"))
        delivered = notify(row["id"], nudge_text(link), nudge_keyboard(link))
        set_lang(previous)
        if not delivered:
            continue
        try:
            store.mark_nudged(row["id"])
        except Exception as exc:
            log.warning("nudge: could not record %s: %s", row["id"], exc)
        sent += 1
        time.sleep(0.1)
    if sent:
        log.info("nudge sweep: %s member(s) told about their link", sent)
    return sent


# ------------------------------------------------------------ group protection
# Anti-link and the welcome message, per group and off until a group admin turns
# it on with /protect on or /welcome on. A group with no settings row keeps the
# old behaviour: the bot stays silent there.
GROUP_SETTINGS = {"cache": {}, "loaded": {}}
PRIVACY = {"value": None, "checked_at": 0.0}
ANTILINK_NEEDS_PRIVACY = ("⚠️ منع الروابط محتاج الأول إن البوت يقرا رسايل الجروب:\n"
                          "@BotFather ← /setprivacy ← @EhalatyaiBot ← Disable.\n\n"
                          "من غير كده البوت مش بيشوف الرسايل العادية، فمش هيمسح حاجة. "
                          "الأمر ده مش هيعمل حاجة دلوقتي.")
ANTILINK_OFF_NOTE = ("\n\n⚠️ منع الروابط مش هيعمل حاجة غير لما تقفل privacy mode من "
                     "@BotFather (/setprivacy ← Disable).")
ADMIN_CACHE = {}
LINK_RE = re.compile(r"(https?://|www\.|t\.me/|telegram\.me/|joinchat/|chat\.whatsapp\.com/|discord\.gg/)",
                     re.IGNORECASE)


def group_settings(chat_id, force=False):
    now = time.time()
    cached = GROUP_SETTINGS["cache"].get(chat_id)
    if chat_id in GROUP_SETTINGS["cache"] and not force and now - GROUP_SETTINGS["loaded"].get(chat_id, 0) < 60:
        return cached
    try:
        row = store.group_settings(chat_id)
    except Exception as exc:
        log.warning("group settings read failed for %s: %s", chat_id, exc)
        return cached
    GROUP_SETTINGS["cache"][chat_id] = row
    GROUP_SETTINGS["loaded"][chat_id] = now
    return row


def save_group_settings(chat_id, title=None, **fields):
    try:
        row = store.set_group_settings(chat_id, title=title, **fields)
    except Exception as exc:
        log.warning("group settings write failed for %s: %s", chat_id, exc)
        return None
    GROUP_SETTINGS["cache"][chat_id] = row
    GROUP_SETTINGS["loaded"][chat_id] = time.time()
    return row


def reads_group_messages(force=False):
    """True when Telegram lets the bot see ordinary group messages (privacy mode off).

    With privacy mode on the bot only receives commands and mentions, so anti-link
    cannot work. This is asked once every 30 minutes, never per message.
    """
    now = time.time()
    if PRIVACY["value"] is not None and not force and now - PRIVACY["checked_at"] < 1800:
        return PRIVACY["value"]
    me = call("getMe") or {}
    if "can_read_all_group_messages" in me:
        PRIVACY["value"] = bool(me.get("can_read_all_group_messages"))
        PRIVACY["checked_at"] = now
    elif PRIVACY["value"] is None:
        PRIVACY["value"] = False  # unknown: never claim the feature works
    return PRIVACY["value"]


def is_chat_admin(chat_id, user_id):
    key = (chat_id, user_id)
    now = time.time()
    cached = ADMIN_CACHE.get(key)
    if cached and now - cached[1] < 300:
        return cached[0]
    member = call("getChatMember", chat_id=chat_id, user_id=user_id)
    ok = (member or {}).get("status") in ("creator", "administrator")
    ADMIN_CACHE[key] = (ok, now)
    return ok


def mention(user):
    name = html.escape((user or {}).get("first_name") or (user or {}).get("username") or tr("عضو"))
    return '<a href="tg://user?id=%s">%s</a>' % ((user or {}).get("id"), name)


def group_toggle(chat_id, field, message, tg_user, text):
    """/protect on|off and /welcome on|off, admins only."""
    label = tr("منع الروابط") if field == "antilink" else tr("الترحيب")
    arg = (text.split(None, 1)[1].strip().lower() if len(text.split()) > 1 else "")
    if arg in ("on", "1", "تشغيل", "شغل"):
        if field == "antilink" and not reads_group_messages():
            log.info("group %s: /protect on refused, privacy mode is on", chat_id)
            send(chat_id, tr(ANTILINK_NEEDS_PRIVACY))
            return True
        save_group_settings(chat_id, title=(message.get("chat") or {}).get("title"), **{field: True})
        send(chat_id, tr("✅ %s: شغال") % label)
        return True
    if arg in ("off", "0", "ايقاف", "إيقاف", "وقف"):
        save_group_settings(chat_id, **{field: False})
        send(chat_id, tr("⏸️ %s: مقفول") % label)
        return True
    current = group_settings(chat_id, force=True) or {}
    state = tr("شغال") if current.get(field) else tr("مقفول")
    body = (tr("ℹ️ %s دلوقتي: <b>%s</b>\n\nللتشغيل: <code>%s on</code>\nللإيقاف: <code>%s off</code>")
            % (label, state, text.split()[0], text.split()[0]))
    if field == "antilink" and not reads_group_messages():
        body += tr(ANTILINK_OFF_NOTE)
    send(chat_id, body)
    return True


def handle_group_message(message, chat_id, tg_user, text):
    """Group protection. Returns True when the message was ours to handle."""
    if (tg_user or {}).get("is_bot"):
        return False
    low = (text or "").strip().lower()
    settings = group_settings(chat_id)

    for command, field in (("/protect", "antilink"), ("/welcome", "welcome")):
        if low == command or low.startswith(command + " ") or low.startswith(command + "@"):
            if not is_chat_admin(chat_id, tg_user.get("id")):
                send(chat_id, tr("الأمر ده لأدمن الجروب بس."))
                return True
            return group_toggle(chat_id, field, message, tg_user, low)

    new_members = [m for m in (message.get("new_chat_members") or []) if not (m or {}).get("is_bot")]
    if new_members:
        if (settings or {}).get("welcome"):
            title = html.escape((message.get("chat") or {}).get("title") or "")
            for member in new_members:
                template = (settings or {}).get("welcome_text") or tr(
                    "أهلاً بيك {name} في {group} 👋\nاقرا القواعد الأول وبعدها ابعت أول رسالة.")
                body = template.replace("{name}", mention(member)).replace("{group}", title)
                send(chat_id, body)
        return True

    if (settings or {}).get("antilink") and text:
        spam = bool(LINK_RE.search(text)) or bool(message.get("forward_from_chat"))
        if spam:
            if is_chat_admin(chat_id, tg_user.get("id")):
                return True
            removed = call("deleteMessage", chat_id=chat_id, message_id=message.get("message_id"))
            if not removed:
                warn_owner_once("group-delete-%s" % chat_id,
                                tr("⚠️ مش قادر أمسح رسالة في جروب <code>%s</code>.\n"
                                   "خلّي @EhalatyaiBot أدمن وعنده صلاحية حذف الرسايل.") % chat_id)
                return True
            send(chat_id, tr("🚫 ممنوع اللينكات هنا، %s.") % mention(tg_user))
            return True
    return False


# ------------------------------------------------------------------ TOP section
# Partner channels the owner recommends. The list lives in bot_top_channels and is
# managed from the bot itself, so adding a partner never needs a deploy.
TOP_COUNTS = {}
TOP_COUNT_TTL = 900


def is_bot_admin(tg_user):
    try:
        return (tg_user or {}).get("id") in (store.admin_telegram_ids() or [])
    except Exception as exc:
        log.warning("admin check failed: %s", exc)
        return False


def top_member_count(row, force=False):
    """Subscriber count, or None when Telegram will not tell us (shown as «—»)."""
    key = row.get("id")
    now = time.time()
    cached = TOP_COUNTS.get(key)
    if cached and not force and now - cached[1] < TOP_COUNT_TTL:
        return cached[0]
    count = None
    chat = call("getChat", chat_id=row.get("handle") or row.get("link"))
    if chat and chat.get("id"):
        answer = call("getChatMemberCount", chat_id=chat["id"])
        if isinstance(answer, int):
            count = answer
    TOP_COUNTS[key] = (count, now)
    log.info("top: subscribers for %s -> %s", row.get("handle") or row.get("link"), count)
    return count


def people_text(count):
    if count is None:
        return tr("👥 —")
    return tr("👥 %s") % format(int(count), ",")


def top_card(row):
    lines = [tr("⭐ <b>%s</b> · %s") % (html.escape(row.get("title") or ""), people_text(top_member_count(row)))]
    desc = cut_text(row.get("description"), 70)
    if desc:
        lines.append(html.escape(desc))
    if row.get("hidden"):
        lines.append(tr("🙈 مخفي"))
    return "\n".join(lines)


def show_top(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    try:
        rows = store.top_channels()
    except Exception as exc:
        log.warning("top_channels failed: %s", exc)
        rows = []
    text = tr("⭐ <b>TOP</b> · قنوات الشراكة الموصى بها")
    kb = []
    if rows:
        text += "\n\n" + ("\n" + CARD_RULE + "\n").join(top_card(r) for r in rows)
        kb = [[{"text": tr("⭐ انضم: %s") % cut_text(r.get("title"), 20), "url": r.get("link") or SITE}]
              for r in rows]
    else:
        text += "\n\n" + tr("مفيش قنوات هنا لسه. القسم ده بيتظبط على طول.")
    if is_bot_admin(tg_user):
        kb.append([{"text": tr("⚙️ إدارة TOP"), "callback_data": "top:admin"}])
    kb.append(back_row())
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def show_top_admin(chat_id, message_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    try:
        rows = store.top_channels(include_hidden=True)
    except Exception as exc:
        log.warning("top_channels (admin) failed: %s", exc)
        rows = []
    hidden = len([r for r in rows if r.get("hidden")])
    text = tr("⚙️ <b>إدارة TOP</b>\n\nعدد القنوات: %s · المخفي: %s") % (len(rows), hidden)
    if rows:
        text += "\n\n" + "\n".join(
            tr("%s %s · ترتيب %s · %s")
            % ("🙈" if r.get("hidden") else "👁", html.escape(cut_text(r.get("title"), 30)),
               r.get("sort_order"), people_text(top_member_count(r)))
            for r in rows)
    else:
        text += "\n\n" + tr("مفيش قنوات لسه. ضيف أول واحدة من تحت 👇")
    kb = []
    for r in rows:
        action = (tr("👁 اظهر: %s") if r.get("hidden") else tr("🙈 اخفِ: %s")) % cut_text(r.get("title"), 16)
        kb.append([{"text": action, "callback_data": "top:hide:%s" % r["id"]},
                   {"text": "🗑️", "callback_data": "top:delask:%s" % r["id"]}])
    kb.append([{"text": tr("➕ ضيف قناة"), "callback_data": "top:add"}])
    kb.append([{"text": tr("🔙 رجوع"), "callback_data": "top"}])
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def top_channel_from_link(text):
    """(handle, link, chat) from a t.me link or @name; handle is None for invite links."""
    raw = (text or "").strip()
    handle = chat_handle(raw)
    if handle and "+" not in handle:
        chat = call("getChat", chat_id=handle)
        return handle, "https://t.me/" + handle.lstrip("@"), chat
    if raw.startswith("http") and "t.me/" in raw:
        return None, raw, None  # private invite link: no handle, no title from Telegram
    return None, None, None


def top_add_start(chat_id, message_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    SESSIONS[chat_id] = {"step": "top_link"}
    edit(chat_id, message_id,
         tr("➕ <b>قناة جديدة في TOP — 1 من 3</b>\n\nابعت لينك القناة (<code>https://t.me/name</code>) أو <code>@name</code>:"),
         [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])


def top_save(chat_id, session):
    title = session.get("top_title") or session.get("top_handle") or tr("قناة")
    try:
        row = store.add_top_channel(title, session.get("top_handle"), session.get("top_link"),
                                    session.get("top_desc"), session.get("top_order"))
    except Exception as exc:
        log.warning("add_top_channel failed: %s", exc)
        send(chat_id, tr("مش قادر أضيف القناة دلوقتي. جرّب تاني بعد شوية."),
             [[{"text": tr("⚙️ إدارة TOP"), "callback_data": "top:admin"}]])
        return
    count = top_member_count(row or {}, force=True)
    text = tr("✅ اتضافت <b>%s</b> في TOP بالترتيب %s.") % (html.escape(title), session.get("top_order"))
    if count is None:
        text += "\n\n" + tr("⚠️ مش قادر أقرا عدد المشتركين، فهيظهر «—». ضيف @EhalatyaiBot أدمن في القناة لو عايز الرقم.")
    send(chat_id, text, [[{"text": tr("⚙️ إدارة TOP"), "callback_data": "top:admin"}], back_row()])


def top_toggle(chat_id, message_id, channel_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    try:
        row = store.top_channel(int(channel_id))
    except Exception:
        row = None
    if not row:
        show_top_admin(chat_id, message_id, tg_user)
        return
    updated = store.set_top_channel_hidden(int(channel_id), not row.get("hidden"))
    title = html.escape(cut_text(row.get("title"), 30))
    if (updated or {}).get("hidden"):
        send(chat_id, tr("🙈 اتخفت «%s».") % title)
    else:
        send(chat_id, tr("👁 ظهرت «%s» تاني.") % title)
    show_top_admin(chat_id, message_id, tg_user)


def top_ask_delete(chat_id, message_id, channel_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    try:
        row = store.top_channel(int(channel_id))
    except Exception:
        row = None
    if not row:
        show_top_admin(chat_id, message_id, tg_user)
        return
    edit(chat_id, message_id,
         tr("🗑️ متأكد إنك عايز تحذف «%s» من TOP؟") % html.escape(cut_text(row.get("title"), 40)),
         [[{"text": tr("✅ احذف"), "callback_data": "top:delok:%s" % channel_id},
           {"text": tr("❌ إلغاء"), "callback_data": "top:admin"}]])


def top_delete(chat_id, message_id, channel_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    try:
        store.delete_top_channel(int(channel_id))
    except Exception as exc:
        log.warning("delete_top_channel failed: %s", exc)
    show_top_admin(chat_id, message_id, tg_user)


def handle_top_text(chat_id, tg_user, session, text):
    """The three steps of adding a partner channel."""
    step = session.get("step")
    if step == "top_link":
        handle, link, chat = top_channel_from_link(text)
        if not link:
            send(chat_id, tr("مش قادر أقرا اللينك ده. ابعته بالشكل <code>https://t.me/name</code> أو <code>@name</code>."),
                 [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
            return
        session.update(step="top_desc", top_handle=handle, top_link=link,
                       top_title=(chat or {}).get("title") or (handle or "").lstrip("@"))
        note = "" if chat else tr("\n\n⚠️ مش قادر أجيب اسم القناة من تيليجرام، فهيتكتب اليوزر.")
        send(chat_id, tr("📝 <b>2 من 3 — وصف قصير</b>\n\nسطر واحد يظهر تحت اسم القناة (80 حرف بحد أقصى):") + note,
             [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
        return
    if step == "top_desc":
        if len(text) > 80:
            send(chat_id, tr("اكتب وصف أقصر (80 حرف بحد أقصى)."),
                 [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
            return
        session.update(step="top_order", top_desc=text)
        send(chat_id, tr("🔢 <b>3 من 3 — الترتيب</b>\n\nاكتب رقم الترتيب (1 يظهر الأول):"),
             [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
        return
    if step == "top_order":
        try:
            order = int(normalise_digits(text).strip())
        except ValueError:
            send(chat_id, tr("اكتب رقم من 1 لـ 999."), [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
            return
        if not 1 <= order <= 999:
            send(chat_id, tr("اكتب رقم من 1 لـ 999."), [[{"text": tr("إلغاء"), "callback_data": "top:admin"}]])
            return
        session.update(top_order=order)
        SESSIONS.pop(chat_id, None)
        top_save(chat_id, session)
        return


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
    if ((msg.get("chat") or {}).get("type") or "private") in GROUP_TYPES:
        answer_cb(cb_id)
        log.info("callback from a group (%s) ignored", chat_id)
        return
    load_lang(tg_user)

    parts = data.split(":")
    head = parts[0]

    if head == "noop":
        answer_cb(cb_id)
        return
    if head == "lang":
        answer_cb(cb_id)
        pick = parts[1] if len(parts) > 1 else ""
        if pick in LANGS:
            profile = get_profile(chat_id, tg_user)
            if profile:
                try:
                    store.set_language(profile["id"], pick)
                except StoreError as exc:
                    log.error("set_language failed: %s", exc)
            set_lang(pick)
            send(chat_id, tr("✅ اتظبطت اللغة."), main_menu())
            if profile:
                maybe_task_notice(chat_id, profile)
            return
        ask_language(chat_id, message_id)
        return
    if head == "tasks":
        answer_cb(cb_id)
        send(chat_id, tr("🎯 <b>المهام</b>\n\nاختار نوع المهمة اللي تحب تعملها 👇"), tasks_menu())
        return
    if head == "gate":
        # One answer, not two: the callback is answered once, after the check
        # has run, so the member sees either «تمام ✅» and the menu, or the
        # list of what is still missing.
        if gate_blocks(chat_id, tg_user, message_id, force=True):
            answer_cb(cb_id)
            return
        answer_cb(cb_id, tr("تمام ✅"))
        show_menu(chat_id, tg_user, message_id)
        return
    if head == "promo":
        promo_decide(cb, parts, chat_id, message_id, tg_user)
        return
    if gate_blocks(chat_id, tg_user, message_id):
        return
    if data == "more":
        answer_cb(cb_id)
        edit(chat_id, message_id, tr("🧰 <b>كل حاجة كمان</b>\n\nاختار اللي محتاجه."), more_menu())
        return
    if data == "menu":
        answer_cb(cb_id)
        show_menu(chat_id, tg_user, message_id)
        return
    if data == "buy":
        answer_cb(cb_id)
        show_stars_shop(chat_id, message_id, tg_user)
        return
    if data == "share_bot":
        answer_cb(cb_id)
        show_share(chat_id, message_id, tg_user)
        return
    if head == "buy":
        answer_cb(cb_id)
        send_stars_invoice(chat_id, tg_user, parts[1] if len(parts) > 1 else "")
        return
    if data == "today":
        answer_cb(cb_id)
        show_today(chat_id, message_id, tg_user)
        return
    if data == "top":
        answer_cb(cb_id)
        show_top(chat_id, message_id, tg_user)
        return
    if data == "contest":
        answer_cb(cb_id)
        show_contest(chat_id, message_id, tg_user)
        return
    if head == "contest":
        contest_action(cb, parts, chat_id, message_id, tg_user)
        return
    if head == "top":
        sub = parts[1] if len(parts) > 1 else ""
        if sub == "admin":
            answer_cb(cb_id)
            show_top_admin(chat_id, message_id, tg_user)
            return
        if sub == "add":
            answer_cb(cb_id)
            top_add_start(chat_id, message_id, tg_user)
            return
        if sub == "hide":
            answer_cb(cb_id)
            top_toggle(chat_id, message_id, parts[2], tg_user)
            return
        if sub == "delask":
            answer_cb(cb_id)
            top_ask_delete(chat_id, message_id, parts[2], tg_user)
            return
        if sub == "delok":
            answer_cb(cb_id, tr("اتمسح."))
            top_delete(chat_id, message_id, parts[2], tg_user)
            return
    if data == "tools":
        answer_cb(cb_id)
        show_tools(chat_id, message_id, tg_user)
        return
    if head == "wcity":
        answer_cb(cb_id)
        pick = parts[1] if len(parts) > 1 else ""
        if pick == "list":
            show_weather_cities(chat_id, message_id, tg_user)
        elif pick == "type":
            ask_weather_city(chat_id, message_id, tg_user)
        else:
            set_weather_city(chat_id, message_id, pick, tg_user)
        return
    if head == "trn":
        answer_cb(cb_id)
        if (parts[1] if len(parts) > 1 else "") == "type":
            ask_translate_text(chat_id, message_id, tg_user)
        else:
            show_translate(chat_id, message_id, tg_user)
        return
    if head == "wgeo":
        answer_cb(cb_id)
        pick_weather_place(chat_id, message_id, parts[1] if len(parts) > 1 else "0", tg_user)
        return
    if head == "mem":
        answer_cb(cb_id)
        sub = parts[1] if len(parts) > 1 else ""
        num = lambda i: int(parts[i]) if len(parts) > i and parts[i].isdigit() else 0
        if sub == "page":
            show_members(chat_id, message_id, tg_user, num(2))
        elif sub == "find":
            ask_member_code(chat_id, message_id, tg_user)
        elif sub == "show":
            show_member_card(chat_id, message_id, tg_user, num(2))
        elif sub == "add":
            ask_points_amount(chat_id, message_id, tg_user, num(2))
        elif sub == "ok":
            grant_points(chat_id, message_id, tg_user, num(2), num(3))
        return
    if head == "tool":
        answer_cb(cb_id)
        tool_screen(chat_id, message_id, parts[1] if len(parts) > 1 else "", tg_user)
        return
    if data == "remind":
        answer_cb(cb_id)
        start_reminder(chat_id, message_id, tg_user)
        return
    if data == "reminders":
        answer_cb(cb_id)
        show_reminders(chat_id, message_id, tg_user)
        return
    if head == "rdel":
        answer_cb(cb_id, tr("اتمسح."))
        delete_reminder(chat_id, message_id, parts[1] if len(parts) > 1 else "", tg_user)
        return
    if head == "list":
        answer_cb(cb_id)
        show_section(chat_id, message_id, parts[1], tg_user, int(parts[2]) if len(parts) > 2 else 0)
        return
    if head == "spage":
        answer_cb(cb_id)
        search_page(chat_id, message_id, int(parts[1]) if len(parts) > 1 else 0, tg_user)
        return
    if head == "card":
        answer_cb(cb_id)
        show_card(chat_id, message_id, parts[1], tg_user)
        return
    if head == "claim":
        answer_cb(cb_id)
        start_claim(chat_id, message_id, parts[1], tg_user)
        return
    if head == "sfind":
        answer_cb(cb_id)
        start_search(chat_id, message_id, parts[1])
        return
    if data == "balance":
        answer_cb(cb_id)
        show_balance(chat_id, message_id, tg_user)
        return
    if data == "myclaims":
        answer_cb(cb_id)
        show_my_claims(chat_id, message_id, tg_user)
        return
    if data == "inbox":
        answer_cb(cb_id)
        show_inbox(chat_id, message_id, tg_user)
        return
    if head == "rvok":
        answer_cb(cb_id, tr("اتحوّلت النقاط ✅"))
        review(chat_id, message_id, parts[1], tg_user, True)
        return
    if head == "rvno":
        answer_cb(cb_id)
        review(chat_id, message_id, parts[1], tg_user, False)
        return
    if head == "manage":
        answer_cb(cb_id)
        show_manage(chat_id, message_id, parts[1], tg_user)
        return
    if head == "medit":
        answer_cb(cb_id)
        ask_edit(chat_id, message_id, parts[1], parts[2], tg_user)
        return
    if head == "mtoggle":
        answer_cb(cb_id)
        toggle_listing(chat_id, message_id, parts[1], tg_user)
        return
    if head == "boost":
        answer_cb(cb_id)
        show_boost(chat_id, message_id, parts[1], parts[2], tg_user)
        return
    if head == "boostbuy":
        answer_cb(cb_id)
        do_boost_buy(chat_id, message_id, parts[1], parts[2], parts[3], tg_user)
        return
    if head == "mdel":
        answer_cb(cb_id)
        ask_delete(chat_id, message_id, parts[1], tg_user)
        return
    if head == "mdelok":
        answer_cb(cb_id)
        do_delete(chat_id, message_id, parts[1], tg_user)
        return
    if head == "recv":
        answer_cb(cb_id)
        show_claims(chat_id, message_id, parts[1], tg_user)
        return
    if head == "leftask":
        answer_cb(cb_id)
        ask_left(chat_id, message_id, parts[1], tg_user)
        return
    if head == "left":
        answer_cb(cb_id)
        do_left(chat_id, message_id, parts[1], tg_user)
        return
    if data == "invite":
        answer_cb(cb_id)
        show_invite(chat_id, message_id, tg_user)
        return
    if data == "new":
        answer_cb(cb_id)
        start_new(chat_id, message_id, tg_user)
        return
    if head == "kind":
        answer_cb(cb_id)
        ask_title(chat_id, message_id, parts[1])
        return
    if data == "cancel":
        answer_cb(cb_id, tr("اتلغى."))
        SESSIONS.pop(chat_id, None)
        show_menu(chat_id, tg_user, message_id)
        return
    answer_cb(cb_id)


GROUP_TYPES = ("group", "supergroup")


def is_group(message):
    return ((message.get("chat") or {}).get("type") or "private") in GROUP_TYPES


BOT_COMMANDS = ("start", "help", "language", "lang", "balance", "invite", "id", "members")


def command_for_bot(text):
    """A slash command that is ours: /start, /start@EhalatyaiBot, but not /ban."""
    word = (text or "").strip().split()[0] if (text or "").strip() else ""
    if not word.startswith("/"):
        return False
    name, _, target = word[1:].partition("@")
    if name.lower() not in BOT_COMMANDS:
        return False
    if target:
        return target.lower() == (BOT_USERNAME["value"] or "").lower()
    return True


def mentions_bot(message, text):
    """True when the message is a command for us or names the bot."""
    handle = "@" + (BOT_USERNAME["value"] or "").lower()
    low = (text or "").lower()
    if handle in low:
        return True
    for entity in (message.get("entities") or []):
        if entity.get("type") == "mention":
            start, length = entity.get("offset") or 0, entity.get("length") or 0
            piece = (text or "")[start:start + length].lower()
            if piece == handle:
                return True
        if entity.get("type") == "text_mention":
            user = (entity.get("user") or {}).get("id")
            if user and user == BOT_ID["value"]:
                return True
    return False


def group_short_reply(chat_id):
    """One short line and a button into the private chat. Never the full menu."""
    send(chat_id,
         tr("👋 أنا بوت إحالاتي. كل حاجة بتتعمل في الخاص عشان مفيش رسايل في الجروب."),
         [[{"text": tr("💬 افتح البوت في الخاص"), "url": "https://t.me/%s?start=group" % BOT_USERNAME["value"]}]])


def on_message(message):
    chat_id = (message.get("chat") or {}).get("id")
    tg_user = message.get("from") or {}
    text = (message.get("text") or message.get("caption") or "").strip()
    photo = message.get("photo") or []
    if not chat_id:
        return
    load_lang(tg_user)
    if message.get("successful_payment"):
        handle_stars_payment(chat_id, tg_user, message["successful_payment"])
        return
    if is_group(message):
        # Group protection first (anti-link, welcome, /protect and /welcome).
        try:
            if handle_group_message(message, chat_id, tg_user, text):
                return
        except Exception:
            log.exception("group protection failed in %s", chat_id)
        # Silence in groups: only a command for us or a mention gets one short reply.
        if command_for_bot(text) or mentions_bot(message, text):
            log.info("group message in %s from %s -> one short reply", chat_id, tg_user.get("id"))
            group_short_reply(chat_id)
        else:
            log.info("group message in %s from %s -> ignored", chat_id, tg_user.get("id"))
        return
    # A key sent with /setai must never reach the log, so this line is redacted.
    shown = "<redacted>" if text.lower().startswith("/setai") else (
        (message.get("text") or message.get("caption") or "<photo>").strip()[:60])
    log.info("msg from %s @%s: %s", tg_user.get("id"), tg_user.get("username"), shown)
    session = SESSIONS.get(chat_id) or {}
    if session.get("step") == "promo_reason":
        reason = (message.get("text") or "").strip()[:300]
        if tg_user.get("id") not in promo_admin_chats():
            SESSIONS.pop(chat_id, None)
        elif not reason:
            send(chat_id, tr("اكتب سبب الرفض كنص، أو اضغط «↩️ رجوع» في الكارت."))
            return
        else:
            SESSIONS.pop(chat_id, None)
            promo_reject_typed(chat_id, tg_user, session.get("order"), reason)
            return
    if text.lower().startswith("/setai"):
        handle_setai(chat_id, tg_user, text, message.get("message_id"))
        return
    if text.lower().startswith("/aistatus"):
        handle_aistatus(chat_id, tg_user)
        return
    if not (message.get("text") or "").strip().startswith("/start") and gate_blocks(chat_id, tg_user):
        return
    if photo:
        session = SESSIONS.get(chat_id) or {}
        if session.get("step") == "proof":
            largest = photo[-1].get("file_id")
            submit_proof(chat_id, tg_user, text, largest)
            return
        if not text:
            send(chat_id, tr("لو عايز تبعت صورة كإثبات، اختار الإعلان الأول ودوس «✅ تم»."),
                 [[{"text": tr("📣 قنوات"), "callback_data": "list:channel:0"}], back_row()])
            return
    if not text:
        return
    if text.startswith("/start"):
        SESSIONS.pop(chat_id, None)
        handle_start(chat_id, tg_user, text)
        return
    if text.startswith("/language") or text.startswith("/lang"):
        ask_language(chat_id)
        return
    if text.startswith("/paysupport"):
        send(chat_id, stars_support_text())
        return
    if text.startswith("/terms"):
        send(chat_id, stars_terms_text())
        return
    if text.startswith("/stars"):
        if is_bot_admin(tg_user):
            show_stars_stats(chat_id)
        else:
            send(chat_id, tr("الأمر ده للمسؤول بس."))
        return
    if text.startswith("/id"):
        profile = get_profile(chat_id, tg_user)
        if profile:
            fresh = store.profile(profile["id"]) or profile
            send(chat_id, tr("🆔 معرفك: <b>%s</b>\n💰 رصيدك: <b>%s</b> نقطة")
                 % (code_text(fresh.get("member_code")), _num(fresh.get("points") or 0)),
                 main_menu())
        return
    if text.startswith("/members"):
        show_members(chat_id, None, tg_user, 0)
        return
    if text.startswith("/help"):
        send(chat_id, tr("الأوامر: /start للقائمة، /balance للرصيد، /invite للينك الإحالة."))
        return
    if text.startswith("/balance"):
        profile = get_profile(chat_id, tg_user)
        if profile:
            fresh = store.profile(profile["id"]) or profile
            send(chat_id, tr("💰 رصيدك: <b>%s</b> نقطة") % fresh.get("points", 0), main_menu())
        return
    if text.startswith("/invite"):
        profile = get_profile(chat_id, tg_user)
        if profile:
            link = store.invite_link(profile.get("invite_code"))
            send(chat_id, invite_text(profile), invite_keyboard(link))
        return
    handle_text(chat_id, text, tg_user)


# How many 409s in a row before this process stops polling. Two workers polling at
# once each make the other fail forever; the one that keeps losing gives up so the
# winner can serve the members. 20 tries is about two minutes, far longer than the
# few seconds a normal hand-over between runs produces.
CONFLICT_EXIT_AFTER = 20


def conflict_exit(conflicts):
    """True when this poller has lost the Telegram poll for long enough to give up."""
    return conflicts >= CONFLICT_EXIT_AFTER


# ------------------------------------------------------------ referral contest
# Ten days of referrals: the three top inviters get a big prize and every other
# ranked member gets a small one. Only invites made inside the window count, and
# the window is two constants here so a change is one edit. Nothing is paid until
# the window has ended and the admin presses the button.
CONTEST_START = datetime.datetime(2026, 12, 21, 0, 0, tzinfo=CAIRO)
# The window is half-open: [CONTEST_START, CONTEST_END). The end is the midnight
# after the last day, so the last second of 30/12 still counts and nothing on
# 31/12 does. An invite also needs its first-task approval inside the same
# window, so an approval that lands on 31/12 never moves a closed ranking.
CONTEST_END = datetime.datetime(2026, 12, 31, 0, 0, tzinfo=CAIRO)
CONTEST_LAST_DAY = CONTEST_END - datetime.timedelta(seconds=1)   # 30/12 23:59:59
CONTEST_TOP = 10                        # rows the member screen shows
CONTEST_PRIZES = {1: 25000, 2: 15000, 3: 10000}
CONTEST_REST_PRIZE = 1000               # every other place in the ranking
CONTEST_DAYS = (CONTEST_END.date() - CONTEST_START.date()).days


def contest_key():
    """One name per contest: the ledger reason and the payout marker use it."""
    return "%s_%s" % (CONTEST_START.date().isoformat(), CONTEST_LAST_DAY.date().isoformat())


def contest_reason():
    """The ledger reason. It carries the window, so a member paid in this contest
    is never skipped in a later one."""
    return "جوايز مسابقة الإحالات %s - %s" % (CONTEST_START.strftime("%d/%m"),
                                             CONTEST_LAST_DAY.strftime("%d/%m"))


def contest_state(now=None):
    """before | running | ended."""
    now = now or local_now()
    if now < CONTEST_START:
        return "before"
    if now >= CONTEST_END:
        return "ended"
    return "running"


def contest_days_left(now=None):
    """Days still to go, counting a part of a day as a whole day."""
    left = (CONTEST_END - (now or local_now())).total_seconds() / 86400.0
    if left <= 0:
        return 0
    whole = int(left)
    return whole if whole == left else whole + 1


def contest_rows():
    """The ranking inside the window, best first, or None when it cannot be read."""
    try:
        return store.contest_leaderboard(CONTEST_START, CONTEST_END) or []
    except Exception as exc:
        log.warning("contest leaderboard failed: %s", exc)
        return None


_AR_UNITS = {
    "member": ("عضو", "عضوان", "أعضاء", "عضو"),
    "day": ("يوم", "يومان", "أيام", "يوم"),
    "invite": ("دعوة", "دعوتان", "دعوات", "دعوة"),
}
_EN_UNITS = {"member": ("member", "members"), "day": ("day", "days"),
             "invite": ("invite", "invites")}
_RU_UNITS = {"member": ("участник", "участника", "участников"),
             "day": ("день", "дня", "дней"),
             "invite": ("приглашение", "приглашения", "приглашений")}


def count_word(unit, count, lang=None):
    """«3 أعضاء» / «3 members» / «3 участника»: the word that agrees with the number."""
    lang = lang or current_lang()
    number = abs(int(count))
    if lang == "ru":
        return ru_form(number, _RU_UNITS[unit])
    if lang == "en":
        one, many = _EN_UNITS[unit]
        return one if number == 1 else many
    one, two, few, many = _AR_UNITS[unit]
    if number == 1:
        return one
    if number == 2:
        return two
    if 3 <= number <= 10:
        return few
    return many


def contest_window_line():
    return tr("📅 من %s لـ %s · %s %s") % (CONTEST_START.strftime("%d/%m"),
                                            CONTEST_LAST_DAY.strftime("%d/%m"),
                                            _num(CONTEST_DAYS), count_word("day", CONTEST_DAYS))


def contest_rule_line():
    """The closing rule in one place, so the member screen, the admin screen and
    the last confirmation before the points move all say exactly the same thing."""
    return tr("🕛 الدعوة بتتحسب لو الموافقة على أول مهمة جت قبل %s 11:59 م بتوقيت القاهرة.") % \
        CONTEST_LAST_DAY.strftime("%d/%m")


def contest_who(row):
    """«1042 · محمد» — the member number is what people can say out loud."""
    return "%s · %s" % (code_text(row.get("member_code")),
                        html.escape((row.get("display_name") or tr("عضو"))[:22]))


def contest_row_line(row, amount=None):
    if amount is None:
        return tr("%s. %s · %s %s") % (_num(row.get("place")), contest_who(row),
                                      _num(row.get("invites")),
                                      count_word("invite", row.get("invites") or 0))
    return tr("%s. %s · %s %s · <b>%s</b> نقطة") % (
        _num(row.get("place")), contest_who(row), _num(row.get("invites")),
        count_word("invite", row.get("invites") or 0), _num(amount))


def contest_prize_for(place):
    try:
        return CONTEST_PRIZES.get(int(place), CONTEST_REST_PRIZE)
    except (TypeError, ValueError):
        return CONTEST_REST_PRIZE


def contest_paid_marker():
    """The payout record, or None when the prizes have not been paid yet."""
    try:
        return store.kv_get("contest_payout:" + contest_key())
    except Exception as exc:
        log.warning("contest payout marker unreadable: %s", exc)
        return None


def contest_text(profile, rows, now=None):
    """What a member sees: the window, the top ten and their own place."""
    state = contest_state(now)
    lines = [tr("🏆 <b>مسابقة الإحالات</b>"), contest_window_line()]
    if state == "before":
        lines.append(tr("⏳ المسابقة بتبدأ %s") % CONTEST_START.strftime("%d/%m"))
    elif state == "ended":
        lines.append(tr("🏁 المسابقة خلصت %s") % CONTEST_LAST_DAY.strftime("%d/%m"))
    else:
        left = contest_days_left(now)
        lines.append(tr("⏳ باقي %s %s") % (_num(left), count_word("day", left)))
    if rows is None:
        lines += ["", tr("مش قادر أجيب الترتيب دلوقتي. جرّب تاني بعد شوية.")]
        return "\n".join(lines)
    if not rows:
        if state != "before":
            lines += ["", tr("لسه محدش عمل دعوات في المسابقة. كن أول واحد: ابعت لينك الإحالة بتاعك.")]
        return "\n".join(lines)
    lines += ["", tr("🏆 <b>أعلى %s في الترتيب</b>") % _num(CONTEST_TOP)]
    lines += [contest_row_line(row) for row in rows[:CONTEST_TOP]]
    mine = next((row for row in rows if str(row.get("user_id")) == str((profile or {}).get("id"))), None)
    if mine:
        lines += ["", tr("👤 مركزك: #%s · %s %s") % (
            _num(mine.get("place")), _num(mine.get("invites")),
            count_word("invite", mine.get("invites") or 0))]
    else:
        lines += ["", tr("👤 انت لسه من غير دعوات في المسابقة.")]
    lines += ["", tr("✅ الدعوة بتتحسب بعد أول مهمة للعضو اللي دعتّه."),
              contest_rule_line(),
              tr("🥇🥈🥉 المراكز التلاتة الأولى ليهم جوائز كبيرة، والباقي من اللي في الترتيب ليه مكافأة."),
              tr("ℹ️ الجوايز نقاط جوه البوت، مش كاش.")]
    return "\n".join(lines)


def show_contest(chat_id, message_id, tg_user):
    profile = get_profile(chat_id, tg_user)
    if not profile:
        return
    rows = contest_rows()
    kb = [[{"text": tr("🔗 لينك الإحالة"), "callback_data": "invite"}]]
    if is_bot_admin(tg_user):
        kb.append([{"text": tr("⚙️ إدارة المسابقة"), "callback_data": "contest:admin"}])
    kb.append(back_row())
    text = contest_text(profile, rows)
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def contest_admin_text(rows, now=None):
    """The admin's view: the same ranking with the amount every place is worth."""
    state = contest_state(now)
    lines = [tr("⚙️ <b>إدارة المسابقة</b>"), contest_window_line()]
    if state == "before":
        lines.append(tr("⏳ المسابقة لسه ما بدأتش — بتبدأ %s") % CONTEST_START.strftime("%d/%m"))
    elif state == "running":
        left = contest_days_left(now)
        lines.append(tr("⏳ المسابقة شغالة — باقي %s %s") % (_num(left), count_word("day", left)))
    else:
        lines.append(tr("🏁 المسابقة خلصت %s") % CONTEST_LAST_DAY.strftime("%d/%m"))
    if rows is None:
        lines += ["", tr("مش قادر أجيب الترتيب دلوقتي. جرّب تاني بعد شوية.")]
        return "\n".join(lines)
    if not rows:
        lines += ["", tr("مفيش حد في الترتيب، فمفيش جوايز تتصرف.")]
        return "\n".join(lines)
    lines += ["", tr("📊 <b>الترتيب</b>")]
    lines += [contest_row_line(row, contest_prize_for(row.get("place"))) for row in rows[:CONTEST_TOP]]
    rest = [row for row in rows if int(row.get("place") or 0) > CONTEST_TOP]
    if rest:
        lines.append(tr("🎁 باقي المراكز: %s %s × %s = <b>%s</b> نقطة") % (
            _num(len(rest)), count_word("member", len(rest)), _num(CONTEST_REST_PRIZE),
            _num(len(rest) * CONTEST_REST_PRIZE)))
    total = sum(contest_prize_for(row.get("place")) for row in rows)
    lines += ["", tr("💰 الإجمالي: <b>%s</b> نقطة لـ <b>%s</b> %s") % (
        _num(total), _num(len(rows)), count_word("member", len(rows))),
        contest_rule_line()]
    marker = contest_paid_marker()
    if marker:
        lines += ["", tr("✅ الجوايز اتصرفت في %s.") % (marker.get("at") or "")]
    return "\n".join(lines)


def contest_admin_keyboard(rows, now=None):
    kb = []
    if rows and contest_state(now) == "ended" and not contest_paid_marker():
        kb.append([{"text": tr("🎁 صرف الجوايز"), "callback_data": "contest:payask"}])
    kb.append([{"text": tr("🔙 رجوع"), "callback_data": "contest"}])
    return kb


def show_contest_admin(chat_id, message_id, tg_user):
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    rows = contest_rows()
    text = contest_admin_text(rows)
    kb = contest_admin_keyboard(rows)
    if message_id:
        edit(chat_id, message_id, text, kb)
    else:
        send(chat_id, text, kb)


def ask_pay_contest(chat_id, message_id, tg_user):
    """The last step before points move: the count and the total, then a button."""
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    rows = contest_rows() or []
    if contest_state() != "ended":
        edit(chat_id, message_id,
             tr("المسابقة لسه شغالة. الجوايز بتتصرف بعد %s.") % CONTEST_LAST_DAY.strftime("%d/%m"),
             contest_admin_keyboard(rows))
        return
    if not rows or contest_paid_marker():
        edit(chat_id, message_id, contest_admin_text(rows), contest_admin_keyboard(rows))
        return
    total = sum(contest_prize_for(row.get("place")) for row in rows)
    text = "\n\n".join([
        tr("⚠️ <b>تأكيد صرف الجوايز</b>"),
        tr("هتصرف <b>%s</b> نقطة لـ <b>%s</b> %s، وكل صرف بيتسجل في الليدجر.")
        % (_num(total), _num(len(rows)), count_word("member", len(rows))),
        contest_rule_line(),
        tr("مش هينفع ترجع بعد كده."),
    ])
    edit(chat_id, message_id, text,
         [[{"text": tr("✅ أيوه، اصرف"), "callback_data": "contest:payok"}],
          [{"text": tr("إلغاء"), "callback_data": "contest:admin"}]])


def pay_contest(chat_id, message_id, tg_user):
    """Move the prizes once. A second run skips whoever already has the ledger row."""
    if not is_bot_admin(tg_user):
        send(chat_id, tr("الأمر ده للأدمن بس."))
        return
    rows = contest_rows() or []
    if contest_state() != "ended" or not rows:
        edit(chat_id, message_id, contest_admin_text(rows), contest_admin_keyboard(rows))
        return
    if contest_paid_marker():
        edit(chat_id, message_id, contest_admin_text(rows), contest_admin_keyboard(rows))
        return
    reason = contest_reason()
    paid = failed = 0
    points = 0
    for row in rows:
        user_id = row.get("user_id")
        amount = contest_prize_for(row.get("place"))
        if not user_id or amount <= 0:
            continue
        try:
            if store.contest_prize_paid(user_id, reason):
                continue
            store.add_points(user_id, amount, reason, "grant")
        except Exception as exc:
            log.warning("contest prize failed for %s: %s", user_id, exc)
            failed += 1
            continue
        paid += 1
        points += amount
    at = local_now().strftime("%d/%m %H:%M")
    try:
        store.kv_set("contest_payout:" + contest_key(),
                     {"paid": paid, "points": points, "failed": failed, "at": at})
    except Exception as exc:
        log.warning("contest payout marker write failed: %s", exc)
    log.info("contest payout: %s paid, %s points, %s failed", paid, points, failed)
    for row in rows[:3]:
        if not row.get("user_id"):
            continue
        notify(row["user_id"],
               tr("🎉 مبروك! انت من أعلى 3 في مسابقة الإحالات.") + "\n" +
               tr("المركز %s: +%s نقطة اتضافت لرصيدك.") % (_num(row.get("place")),
                                                          _num(contest_prize_for(row.get("place")))))
    text = tr("✅ اتصرف <b>%s</b> نقطة لـ <b>%s</b> %s. اللي فشل: %s.") % (
        _num(points), _num(paid), count_word("member", paid), _num(failed))
    after = contest_rows()
    edit(chat_id, message_id, text + "\n\n" + contest_admin_text(after),
         contest_admin_keyboard(after))


def contest_action(cb, parts, chat_id, message_id, tg_user):
    sub = parts[1] if len(parts) > 1 else ""
    if sub == "admin":
        answer_cb(cb.get("id"))
        show_contest_admin(chat_id, message_id, tg_user)
        return
    if sub == "payask":
        answer_cb(cb.get("id"))
        ask_pay_contest(chat_id, message_id, tg_user)
        return
    if sub == "payok":
        answer_cb(cb.get("id"))
        pay_contest(chat_id, message_id, tg_user)
        return
    answer_cb(cb.get("id"))
    show_contest(chat_id, message_id, tg_user)


def main():
    if not TOKEN:
        raise SystemExit("TELEGRAM_BOT_TOKEN is missing")
    run_minutes = float(os.environ.get("RUN_MINUTES") or 0)
    deadline = time.time() + run_minutes * 60 if run_minutes else None
    global limits
    limits = store.limits()
    me = call("getMe") or {}
    BOT_ID["value"] = me.get("id")
    if me.get("username"):
        BOT_USERNAME["value"] = me["username"]
    log.info("bot started as @%s", me.get("username"))
    log.info("privacy mode: can_read_all_group_messages=%s (false means Telegram only sends us "
             "commands and mentions in groups)", me.get("can_read_all_group_messages"))
    offset = None
    conflicts = 0
    while True:
        if deadline and time.time() >= deadline:
            log.info("run window finished, exiting so the next scheduled run takes over")
            return
        try:
            updates = call("getUpdates", offset=offset, timeout=25,
                           allowed_updates=["message", "callback_query", "pre_checkout_query",
                                            "my_chat_member", "channel_post"])
        except Exception as exc:  # keep the loop alive whatever happens
            log.exception("getUpdates failed: %s", exc)
            time.sleep(3)
            continue
        if updates is None and "Conflict" in str(LAST_ERROR.get("value") or ""):
            conflicts += 1
            if conflict_exit(conflicts):
                log.error("another instance has been polling Telegram for %s tries in a row; "
                          "exiting so it keeps the updates", conflicts)
                return
            time.sleep(5)
            continue
        conflicts = 0
        for upd in updates or []:
            offset = upd["update_id"] + 1
            try:
                if "message" in upd:
                    on_message(upd["message"])
                elif "callback_query" in upd:
                    on_callback(upd["callback_query"])
                elif "pre_checkout_query" in upd:
                    on_pre_checkout(upd["pre_checkout_query"])
                elif "my_chat_member" in upd:
                    on_my_chat_member(upd["my_chat_member"])
                elif "channel_post" in upd:
                    on_channel_post(upd["channel_post"])
            except Exception:
                log.exception("handler failed")



# ------------------------------------------------- channels the bot can see
def remember_channel(chat, posted=False):
    """Store a channel's id the moment Telegram shows it, and say if it is new."""
    chat_id = (chat or {}).get("id")
    if not chat_id:
        return False
    title = (chat or {}).get("title")
    username = (chat or {}).get("username")
    kind = (chat or {}).get("type")
    try:
        if posted:
            return store.mark_chat_post(chat_id, title, username, kind)
        return store.remember_chat(chat_id, title, username, kind)
    except Exception as exc:  # never break the poller over this
        log.warning("remember channel %s: %s", chat_id, exc)
        return False


def on_my_chat_member(upd):
    """The bot was added to, promoted in, or removed from a chat.

    A private channel has no @username, so this update is the only place its
    chat id appears. It is stored, and the owner is told the id once, so a
    channel can be made a forced subscription without guessing.
    """
    chat = (upd or {}).get("chat") or {}
    new = (upd or {}).get("new_chat_member") or {}
    status = new.get("status")
    log.info("my_chat_member: chat %s (%s) -> %s", chat.get("id"), chat.get("type"), status)
    if (chat.get("type") or "") != "channel":
        return
    if status not in ("administrator", "creator"):
        return
    if not remember_channel(chat):
        return
    try:
        row = store.admin_telegram_id()
    except StoreError as exc:
        log.error("admin_telegram_id failed: %s", exc)
        return
    tg = (row or {}).get("telegram_id") if isinstance(row, dict) else row
    if not tg:
        return
    send(tg, tr("📣 <b>قناة جديدة البوت أدمن فيها</b>\n\n%s\nchat_id: <code>%s</code>\n\n"
                "قوللي أضيفها كاشتراك إجباري وأنا أظبطها.") % (
                    html.escape(chat.get("title") or "?"), chat.get("id")),
         [[{"text": tr("📣 القناة"), "url": "https://t.me/c/%s" % str(chat.get("id")).replace("-100", "", 1)}]]
         if str(chat.get("id")).startswith("-100") else None)


HEART = "\u2764"  # the heart Telegram lets a bot put on a post


def react_chats():
    """Chats where every new post gets the heart, from app_settings react_chats.

    Empty by default: a channel is only reacted in when the owner lists it, so
    a new channel never starts reacting on its own.
    """
    try:
        raw = store.setting_text("react_chats") or ""
    except StoreError as exc:
        log.error("react_chats setting failed: %s", exc)
        return []
    return [h.strip() for h in re.split(r"[,;\r\n]+", raw) if h.strip()]


def react_to_post(chat, message_id):
    """Put the heart on one channel post. True when Telegram accepted it."""
    chat = chat or {}
    wanted = react_chats()
    if not wanted or not message_id:
        return False
    handle = "@" + (chat.get("username") or "") if chat.get("username") else None
    if str(chat.get("id")) not in wanted and handle not in wanted:
        return False
    ok = call("setMessageReaction", chat_id=chat.get("id"), message_id=message_id,
              reaction=[{"type": "emoji", "emoji": HEART}])
    if ok:
        log.info("reaction: heart on %s/%s", chat.get("id"), message_id)
    else:
        log.warning("reaction refused on %s/%s: %s", chat.get("id"), message_id,
                    LAST_ERROR.get("value") or "no answer")
    return bool(ok)


def on_channel_post(message):
    """A post in a channel where the bot is an admin: remember it, and react."""
    chat = (message or {}).get("chat") or {}
    if (chat.get("type") or "") != "channel":
        return
    if remember_channel(chat, posted=True):
        log.info("channel_post: first sight of channel %s (%s)", chat.get("id"), chat.get("title"))
    try:
        react_to_post(chat, (message or {}).get("message_id"))
    except Exception as exc:  # a reaction must never break the poller
        log.warning("reaction failed: %s", exc)


if __name__ == "__main__":
    main()
