"""Thin Supabase REST layer for the Ehalaty Telegram bot.

Runs with the service-role key on the host (never in the repo, never in chat).
Reads go straight to the tables; writes that must respect the site's points
rules go through small SQL functions that take an explicit user id, so the
economics stay in one place (the database).
"""
import datetime
import hashlib
import json
import os
import secrets
import string
import requests


class StoreError(RuntimeError):
    pass


def day_key(day):
    """A Cairo day as the date the database stores ('2026-12-26')."""
    return day.isoformat() if hasattr(day, "isoformat") else str(day)


class Store:
    def __init__(self, url=None, key=None, timeout=20):
        self.url = (url or os.environ["SUPABASE_URL"]).rstrip("/")
        self.key = key or os.environ["SUPABASE_SERVICE_KEY"]
        self.timeout = timeout
        self.s = requests.Session()
        self.s.headers.update({
            "apikey": self.key,
            "Authorization": "Bearer " + self.key,
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        })

    # ---------- low level ----------
    def _request(self, method, path, params=None, json=None, auth_admin=False):
        url = self.url + path
        headers = {}
        if auth_admin:
            headers["Authorization"] = "Bearer " + self.key
        r = self.s.request(method, url, params=params, json=json, headers=headers, timeout=self.timeout)
        if r.status_code >= 400:
            detail = r.text[:400]
            raise StoreError("%s %s -> %s %s" % (method, path, r.status_code, detail))
        if not r.content:
            return None
        try:
            return r.json()
        except ValueError:
            return None

    def _select(self, table, params):
        return self._request("GET", "/rest/v1/" + table, params=params) or []

    def _rpc(self, fn, payload):
        return self._request("POST", "/rest/v1/rpc/" + fn, json=payload)

    # ---------- settings ----------
    def setting(self, key, default=None):
        try:
            value = self._rpc("setting", {"p_key": key})
        except StoreError:
            return default
        return default if value is None else value

    def setting_text(self, key, default=None):
        rows = self._select("app_settings", {"key": "eq.%s" % key, "select": "text_value", "limit": "1"})
        value = (rows[0].get("text_value") if rows else None) or None
        return default if not value else value

    def admin_telegram_id(self):
        rows = self._select("admins", {"select": "profiles(bot_links(telegram_id))", "limit": "1"})
        try:
            return rows[0]["profiles"]["bot_links"][0]["telegram_id"]
        except (KeyError, IndexError, TypeError):
            return None

    def limits(self):
        return {
            "publish_cost": int(self.setting("publish_cost", 10) or 0),
            "starter_points": int(self.setting("starter_points", 100) or 0),
            "referral_bonus": int(self.setting("referral_bonus", 10) or 0),
            "max_listings": int(self.setting("max_listings_per_member", 5) or 5),
            "promo_reward": int(self.setting("promo_reward", 50) or 50),
            "referral_cap": int(self.setting("referral_cap", 0) or 0),
            "min_reward": int(self.setting("min_reward", 0) or 0),
            "min_slots": int(self.setting("min_slots", 1) or 1),
            "auto_approve_hours": int(self.setting("auto_approve_hours", 24) or 24),
        }

    # ---------- people ----------
    def linked_profile(self, tg_id):
        rows = self._select("bot_links", {"telegram_id": "eq.%s" % tg_id, "select": "user_id,profiles(id,display_name,points,invite_code,is_banned,language)"})
        if not rows:
            return None
        return rows[0].get("profiles")

    def profile(self, user_id):
        rows = self._select("profiles", {"id": "eq.%s" % user_id, "select": "id,display_name,points,invite_code,is_banned,telegram_username,language"})
        return rows[0] if rows else None

    def set_language(self, user_id, lang):
        self._request("PATCH", "/rest/v1/profiles?id=eq.%s" % user_id, json={"language": lang})

    def _admin_create_user(self, email, password, display_name):
        return self._request("POST", "/auth/v1/admin/users", json={
            "email": email,
            "password": password,
            "email_confirm": True,
            "user_metadata": {"display_name": display_name},
        }, auth_admin=True)

    def _link(self, tg_id, user_id, username=None):
        self._request("POST", "/rest/v1/bot_links", json={
            "telegram_id": tg_id, "user_id": user_id, "telegram_username": username
        })
        return self.profile(user_id)

    def ensure_user(self, tg_id, username=None, first_name=None):
        """Return the member's profile, linking or creating a site account once."""
        prof = self.linked_profile(tg_id)
        if prof:
            return prof

        # 1) an existing site account that used the same Telegram username
        if username:
            rows = self._select("profiles", {"telegram_username": "ilike.%s" % username, "select": "id", "limit": "1"})
            if rows:
                return self._link(tg_id, rows[0]["id"], username)

        # 2) a fresh account; the site's trigger creates the profile with starter points
        email = "tg%s@bot.ehalaty.app" % tg_id
        password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24)) + "!9"
        name = (first_name or "عضو").strip()[:40] or "عضو"
        created = self._admin_create_user(email, password, name)
        user_id = (created or {}).get("id")
        if not user_id:
            raise StoreError("could not create the account")
        prof = self.profile(user_id)
        if not prof:
            # the trigger did not fire for some reason: make the row ourselves
            starter = int(self.setting("starter_points", 100) or 0)
            self._request("POST", "/rest/v1/profiles", json={"id": user_id, "display_name": name, "points": starter})
            prof = self.profile(user_id)
        return self._link(tg_id, user_id, username) if prof else None

    # ---------- listings ----------
    LISTING_FIELDS = ("id,title,type,telegram_ref,required_action,reward_points,created_at,owner_id,is_pinned,is_permanent,status,held_points,note")

    def listings(self, kind=None, exclude_owner=None, limit=12):
        params = {"status": "eq.active", "select": self.LISTING_FIELDS,
                  "order": "is_pinned.desc,created_at.desc", "limit": str(limit)}
        if kind:
            params["type"] = "eq.%s" % kind
        if exclude_owner:
            params["owner_id"] = "neq.%s" % exclude_owner
        return self._select("listings", params)

    def counts(self):
        out = {}
        for kind in ("channel", "group", "bot"):
            rows = self._select("listings", {"status": "eq.active", "type": "eq.%s" % kind, "select": "id"})
            out[kind] = len(rows)
        return out

    def listing(self, listing_id):
        rows = self._select("listings", {"id": "eq.%s" % listing_id, "select": self.LISTING_FIELDS})
        return rows[0] if rows else None

    def credit_stars_payment(self, user_id, telegram_id, package, points, stars, charge_id,
                             provider_charge_id=None, payload=None, raw=None):
        return self._rpc("bot_credit_stars_payment", {
            "p_user": user_id, "p_telegram_id": telegram_id, "p_package": package,
            "p_points": int(points), "p_stars": int(stars), "p_charge_id": charge_id,
            "p_provider_charge_id": provider_charge_id, "p_payload": payload,
            "p_raw": json.dumps(raw) if raw else None,
        })

    def stars_stats(self):
        return self._rpc("bot_stars_stats", {})

    def create_listing(self, user_id, kind, title, ref, action, reward, slots=1):
        return self._rpc("bot_create_listing", {
            "p_user": user_id, "p_type": kind, "p_title": title,
            "p_ref": ref, "p_action": action, "p_reward": int(reward),
            "p_slots": int(slots),
        })

    def my_listings(self, user_id):
        return self._select("listings", {
            "owner_id": "eq.%s" % user_id,
            "select": "id,title,type,telegram_ref,required_action,reward_points,status,held_points,is_permanent,is_pinned,created_at",
            "order": "created_at.desc", "limit": "30",
        })

    # ---------- the points sink: pin and feature ----------
    def ad_boost_prices(self):
        return self._rpc("bot_ad_boost_prices", {}) or {}

    def ad_boosts(self, listing_id):
        rows = self._select("bot_ad_boost", {
            "listing_id": "eq.%s" % listing_id, "select": "kind,expires_at"}) or []
        return {r.get("kind"): r.get("expires_at") for r in rows}

    def buy_ad_boost(self, user_id, listing_id, kind, days=7):
        return self._rpc("bot_ad_boost_buy", {
            "p_user": user_id, "p_listing": listing_id,
            "p_kind": kind, "p_days": int(days)}) or {}

    # ---------- «عندي مشكلة» tickets from the app ----------
    def tickets_due(self, limit=20):
        return self._rpc("bot_tickets_due", {"p_limit": int(limit)}) or []

    def ticket_mark(self, user_id):
        return self._rpc("bot_ticket_mark", {"p_user": user_id})

    def listing_claims(self, listing_id):
        rows = self._select("claims", {
            "listing_id": "eq.%s" % listing_id,
            "status": "eq.confirmed",
            "select": "id,claimant_id,status,reviewed_at,left_reported_at,clawback_points,profiles(display_name,points)",
            "order": "reviewed_at.desc", "limit": "20",
        })
        out = []
        for r in rows or []:
            prof = r.pop("profiles", None) or {}
            r["display_name"] = prof.get("display_name")
            r["points"] = prof.get("points")
            out.append(r)
        return out

    def claim(self, claim_id):
        rows = self._select("claims", {
            "id": "eq.%s" % claim_id,
            "select": "id,listing_id,claimant_id,status,left_reported_at,clawback_points,"
                      "listings(owner_id,title,reward_points,status),profiles(display_name)",
        })
        if not rows:
            return None
        r = rows[0]
        lst = r.pop("listings", None) or {}
        prof = r.pop("profiles", None) or {}
        r.update(owner_id=lst.get("owner_id"), title=lst.get("title"),
                 reward_points=lst.get("reward_points"), listing_status=lst.get("status"),
                 display_name=prof.get("display_name"))
        return r

    def report_left(self, claim_id, reporter_id):
        return self._rpc("report_member_left", {"p_claim": claim_id, "p_reporter": reporter_id, "p_source": "owner"})

    def auto_approve_due(self, hours=None, limit=50):
        return self._rpc("auto_approve_due_claims", {"p_hours": hours, "p_limit": int(limit)}) or []

    def listings_to_recheck(self):
        return self._rpc("listings_to_recheck", {}) or []

    def listings_to_watch(self):
        return self._rpc("listings_to_watch", {}) or []

    def set_chat_status(self, listing_id, chat_id, is_admin, note):
        self._rpc("bot_set_chat_status", {
            "p_listing": listing_id, "p_chat": chat_id,
            "p_admin": bool(is_admin), "p_note": note,
        })

    # ---------- paid promotion packages ----------
    def admin_telegram_ids(self):
        rows = self._select("admins", {"select": "user_id,profiles(bot_links(telegram_id))"})
        out = []
        for r in rows or []:
            for link in ((r.get("profiles") or {}).get("bot_links") or []):
                if link.get("telegram_id"):
                    out.append(link["telegram_id"])
        return out

    def promo_orders_to_notify(self):
        return self._rpc("promo_orders_to_notify", {}) or []

    def mark_promo_notified(self, order_id, side):
        return self._rpc("mark_promo_notified", {"p_id": order_id, "p_side": side})

    def promo_order(self, order_id):
        rows = self._select("promo_orders", {"id": "eq.%s" % order_id, "select": "*", "limit": "1"})
        return rows[0] if rows else None

    def set_promo_order_status(self, order_id, status, reason=None):
        return self._rpc("set_promo_order_status", {"p_id": order_id, "p_status": status, "p_reason": reason})

    def promo_payment_info(self):
        return self._rpc("promo_payment_info", {}) or {}

    def pending_clawback_claims(self, listing_id):
        rows = self._select("claims", {
            "listing_id": "eq.%s" % listing_id, "status": "eq.confirmed",
            "left_reported_at": "is.null",
            "select": "id,claimant_id,profiles(display_name)",
        })
        out = []
        for r in rows or []:
            prof = r.pop("profiles", None) or {}
            r["display_name"] = prof.get("display_name")
            out.append(r)
        return out

    def report_left_auto(self, claim_id):
        return self._rpc("report_member_left", {"p_claim": claim_id, "p_source": "auto"})

    def telegram_id_for(self, user_id):
        rows = self._select("bot_links", {"user_id": "eq.%s" % user_id, "select": "telegram_id", "limit": "1"})
        return rows[0]["telegram_id"] if rows else None

    def invite_link(self, code):
        """The bot's own deep link, so a referral is credited inside Telegram."""
        base = "https://t.me/" + os.environ.get("BOT_USERNAME", "EhalatyaiBot").lstrip("@")
        return "%s?start=%s" % (base, code) if code else base

    def attribute_referral(self, user_id, code):
        return self._rpc("bot_attribute_referral", {"p_user": user_id, "p_code": code})

    # ---------- sections with search and pages (reward loop release) ----------
    def listings_page(self, kind=None, q=None, offset=0, limit=5, exclude_owner=None):
        params = {"status": "eq.active", "select": self.LISTING_FIELDS,
                  "order": "is_pinned.desc,created_at.desc",
                  "limit": str(limit), "offset": str(offset)}
        if kind:
            params["type"] = "eq.%s" % kind
        if exclude_owner:
            params["owner_id"] = "neq.%s" % exclude_owner
        if q:
            params["or"] = "(title.ilike.%%*%s*,required_action.ilike.%%*%s*)" % (q, q)
        return self._select("listings", params)

    def listings_total(self, kind=None, q=None, exclude_owner=None):
        params = {"status": "eq.active", "select": "id", "limit": "1000"}
        if kind:
            params["type"] = "eq.%s" % kind
        if exclude_owner:
            params["owner_id"] = "neq.%s" % exclude_owner
        if q:
            params["or"] = "(title.ilike.%%*%s*,required_action.ilike.%%*%s*)" % (q, q)
        return len(self._select("listings", params))

    # ---------- reward loop ----------
    def has_claim(self, user_id, listing_id):
        rows = self._select("claims", {"listing_id": "eq.%s" % listing_id,
                                       "claimant_id": "eq.%s" % user_id, "select": "id", "limit": "1"})
        return bool(rows)

    def create_claim(self, user_id, listing_id, proof, image=None):
        return self._rpc("bot_create_claim", {"p_user": user_id, "p_listing": listing_id,
                                              "p_proof": proof, "p_image": image})

    def claim(self, claim_id):
        rows = self._select("claims", {
            "id": "eq.%s" % claim_id,
            "select": "id,listing_id,claimant_id,status,proof_text,proof_image_path,created_at,reviewed_at,"
                      "left_reported_at,clawback_points,listings(owner_id,title,reward_points),"
                      "profiles(display_name,points)"})
        if not rows:
            return None
        r = rows[0]
        lst = r.pop("listings", None) or {}
        prof = r.pop("profiles", None) or {}
        r.update(owner_id=lst.get("owner_id"), title=lst.get("title"),
                 reward_points=lst.get("reward_points"), display_name=prof.get("display_name"),
                 claimant_points=prof.get("points"))
        return r

    def approve_claim(self, claim_id, actor_id):
        return self._rpc("bot_approve_claim", {"p_claim": claim_id, "p_actor": actor_id})

    def reject_claim(self, claim_id, actor_id, reason=None):
        return self._rpc("bot_reject_claim", {"p_claim": claim_id, "p_actor": actor_id, "p_reason": reason})

    def pending_claims(self, owner_id, limit=20):
        mine = self._select("listings", {"owner_id": "eq.%s" % owner_id, "select": "id"})
        ids = [m["id"] for m in mine]
        if not ids:
            return []
        rows = self._select("claims", {
            "listing_id": "in.(%s)" % ",".join(ids), "status": "eq.pending_review",
            "select": "id,listing_id,proof_text,created_at,profiles(display_name),listings(title,reward_points,status)",
            "order": "created_at.asc", "limit": str(limit)})
        out = []
        for r in rows or []:
            lst = r.pop("listings", None) or {}
            prof = r.pop("profiles", None) or {}
            r.update(title=lst.get("title"), reward_points=lst.get("reward_points"),
                     listing_status=lst.get("status"), display_name=prof.get("display_name"))
            out.append(r)
        return out

    def my_claims(self, user_id, limit=20):
        rows = self._select("claims", {
            "claimant_id": "eq.%s" % user_id,
            "select": "id,status,proof_text,created_at,reviewed_at,listings(title,reward_points,type,status)",
            "order": "created_at.desc", "limit": str(limit)})
        out = []
        for r in rows or []:
            lst = r.pop("listings", None) or {}
            r.update(title=lst.get("title"), reward_points=lst.get("reward_points"),
                     type=lst.get("type"), listing_status=lst.get("status"))
            out.append(r)
        return out

    # ---------- owner edits ----------
    def update_listing(self, listing_id, actor_id, title, ref, action):
        return self._rpc("bot_update_listing", {"p_id": listing_id, "p_actor": actor_id,
                                                "p_title": title, "p_ref": ref, "p_action": action})

    def set_listing_status(self, listing_id, actor_id, status):
        return self._rpc("bot_set_listing_status", {"p_id": listing_id, "p_actor": actor_id,
                                                    "p_status": status})

    def delete_listing(self, listing_id, actor_id):
        self._rpc("bot_delete_listing", {"p_id": listing_id, "p_actor": actor_id})
        return True

    # ---------- free extras: caches, reminders, group settings, weekly contest ----------
    def kv_get(self, key):
        rows = self._select("bot_kv", {"key": "eq.%s" % key, "select": "value", "limit": "1"})
        value = rows[0].get("value") if rows else None
        if isinstance(value, str):
            try:
                return json.loads(value)
            except ValueError:
                return None
        return value

    def kv_set(self, key, value):
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        payload = {"key": key, "value": value, "updated_at": now}
        rows = self._select("bot_kv", {"key": "eq.%s" % key, "select": "key", "limit": "1"})
        if rows:
            self._request("PATCH", "/rest/v1/bot_kv?key=eq.%s" % key, json=payload)
        else:
            self._request("POST", "/rest/v1/bot_kv", json=payload)
        return True

    def add_reminder(self, tg_id, text, due_at):
        rows = self._request("POST", "/rest/v1/bot_reminders",
                             json={"telegram_id": tg_id, "text": text, "due_at": due_at.isoformat()})
        return rows[0] if rows else None

    def due_reminders(self, limit=50):
        return self._select("bot_reminders", {"sent_at": "is.null", "due_at": "lte.now()",
                                              "select": "id,telegram_id,text,due_at",
                                              "order": "due_at.asc", "limit": str(limit)})

    def mark_reminder_sent(self, reminder_id):
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        self._request("PATCH", "/rest/v1/bot_reminders?id=eq.%s" % reminder_id, json={"sent_at": now})
        return True

    def my_reminders(self, tg_id, limit=10):
        return self._select("bot_reminders", {"telegram_id": "eq.%s" % tg_id, "sent_at": "is.null",
                                              "select": "id,text,due_at", "order": "due_at.asc",
                                              "limit": str(limit)})

    def delete_reminder(self, reminder_id, tg_id):
        self._request("DELETE", "/rest/v1/bot_reminders?id=eq.%s&telegram_id=eq.%s" % (reminder_id, tg_id))
        return True

    def group_settings(self, chat_id):
        rows = self._select("bot_group_settings", {"chat_id": "eq.%s" % chat_id, "limit": "1"})
        return rows[0] if rows else None

    def set_group_settings(self, chat_id, title=None, **fields):
        payload = {k: v for k, v in fields.items() if v is not None}
        if title:
            payload["title"] = title
        if self.group_settings(chat_id):
            if payload:
                self._request("PATCH", "/rest/v1/bot_group_settings?chat_id=eq.%s" % chat_id, json=payload)
        else:
            payload["chat_id"] = chat_id
            self._request("POST", "/rest/v1/bot_group_settings", json=payload)
        return self.group_settings(chat_id)

    def week_earners(self, start, end, limit=3):
        rows = self._rpc("bot_week_earners", {"p_start": start.isoformat(), "p_end": end.isoformat(),
                                              "p_limit": int(limit)})
        return rows or []

    def top_members(self, limit=3):
        return self._rpc("bot_top_members", {"p_limit": int(limit)}) or []

    def award_week(self, week, place, user_id, amount):
        return bool(self._rpc("bot_award_week", {"p_week": week, "p_place": int(place),
                                                 "p_user": user_id, "p_amount": int(amount)}))

    # ---------- the daily login bonus and «مهام النهاردة» ----------
    def take_daily_bonus(self, user_id, day, points=30):
        """The day's bonus, or None when this member was already paid today."""
        return self._rpc("bot_daily_bonus", {"p_user": user_id, "p_day": day_key(day),
                                              "p_points": int(points)})

    def daily_picks(self, user_id, day):
        rows = self._select("bot_daily_picks", {"user_id": "eq.%s" % user_id,
                                                "pick_date": "eq.%s" % day_key(day),
                                                "select": "listing_ids", "limit": "1"})
        return [str(i) for i in (rows[0].get("listing_ids") or [])] if rows else []

    def save_daily_picks(self, user_id, day, listing_ids):
        """Store the day's picks once; whatever is stored first is the day's list."""
        if self.daily_picks(user_id, day):
            return self.daily_picks(user_id, day)
        try:
            self._request("POST", "/rest/v1/bot_daily_picks",
                          json={"user_id": user_id, "pick_date": day_key(day),
                                "listing_ids": list(listing_ids)})
        except StoreError:
            pass  # another worker stored the day's picks first; theirs win
        return self.daily_picks(user_id, day)

    def today_candidates(self, user_id, day, limit=3):
        """The ads this member can still do today, in the day's own fixed order.

        REST has no md5 ordering, so the order is computed here with the same
        seed the database uses: the member and the day."""
        rows = self._select("listings", {
            "status": "eq.active", "owner_id": "neq.%s" % user_id, "limit": "200",
            "select": "id,title,type,telegram_ref,required_action,reward_points,is_pinned,"
                      "is_permanent,status,owner_id,slots_total,slots_taken,held_points"})
        seed = "%s:%s" % (day_key(day), user_id)
        usable = []
        for row in rows or []:
            if int(row.get("slots_taken") or 0) >= int(row.get("slots_total") or 1):
                continue
            if int(row.get("held_points") or 0) < int(row.get("reward_points") or 0):
                continue
            if self.has_claim(user_id, row["id"]):
                continue
            usable.append(row)
        usable.sort(key=lambda row: hashlib.md5(("%s:%s" % (row["id"], seed)).encode()).hexdigest())
        return usable[:int(limit)]

    # ---------- the first approved claim ----------
    def first_task_notice_take(self, user_id, claim_id=None):
        """True only the first time: the row is the guard for the one message."""
        return bool(self._rpc("bot_first_task_take", {"p_user": user_id, "p_claim": claim_id}))

    def first_task_pending(self, limit=50):
        return self._rpc("bot_first_task_pending", {"p_limit": int(limit)}) or []

    # ---------- TOP: partner channels ----------
    TOP_FIELDS = "id,title,handle,link,description,sort_order,hidden"

    def top_channels(self, include_hidden=False):
        params = {"select": self.TOP_FIELDS, "order": "sort_order.asc,id.asc", "limit": "50"}
        if not include_hidden:
            params["hidden"] = "is.false"
        return self._select("bot_top_channels", params)

    def top_channel(self, channel_id):
        rows = self._select("bot_top_channels", {"id": "eq.%s" % channel_id,
                                                 "select": self.TOP_FIELDS, "limit": "1"})
        return rows[0] if rows else None

    def add_top_channel(self, title, handle, link, description, sort_order):
        rows = self._request("POST", "/rest/v1/bot_top_channels",
                             json={"title": title, "handle": handle, "link": link,
                                   "description": description, "sort_order": int(sort_order)})
        return rows[0] if rows else None

    def set_top_channel_hidden(self, channel_id, hidden):
        self._request("PATCH", "/rest/v1/bot_top_channels?id=eq.%s" % channel_id,
                      json={"hidden": bool(hidden)})
        return self.top_channel(channel_id)

    def delete_top_channel(self, channel_id):
        self._request("DELETE", "/rest/v1/bot_top_channels?id=eq.%s" % channel_id)
        return True
