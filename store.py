"""Thin Supabase REST layer for the Ehalaty Telegram bot.

Runs with the service-role key on the host (never in the repo, never in chat).
Reads go straight to the tables; writes that must respect the site's points
rules go through small SQL functions that take an explicit user id, so the
economics stay in one place (the database).
"""
import os
import secrets
import string
import requests


class StoreError(RuntimeError):
    pass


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

    def limits(self):
        return {
            "publish_cost": int(self.setting("publish_cost", 10) or 0),
            "starter_points": int(self.setting("starter_points", 100) or 0),
            "referral_bonus": int(self.setting("referral_bonus", 10) or 0),
            "max_listings": int(self.setting("max_listings_per_member", 5) or 5),
            "promo_reward": int(self.setting("promo_reward", 50) or 50),
            "referral_cap": int(self.setting("referral_cap", 50) or 50),
        }

    # ---------- people ----------
    def linked_profile(self, tg_id):
        rows = self._select("bot_links", {"telegram_id": "eq.%s" % tg_id, "select": "user_id,profiles(id,display_name,points,invite_code,is_banned)"})
        if not rows:
            return None
        return rows[0].get("profiles")

    def profile(self, user_id):
        rows = self._select("profiles", {"id": "eq.%s" % user_id, "select": "id,display_name,points,invite_code,is_banned,telegram_username"})
        return rows[0] if rows else None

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
    LISTING_FIELDS = "id,title,type,telegram_ref,required_action,reward_points,created_at,owner_id,is_pinned,status"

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

    def create_listing(self, user_id, kind, title, ref, action, reward):
        return self._rpc("bot_create_listing", {
            "p_user": user_id, "p_type": kind, "p_title": title,
            "p_ref": ref, "p_action": action, "p_reward": int(reward),
        })

    def my_listings(self, user_id):
        return self._select("listings", {
            "owner_id": "eq.%s" % user_id,
            "select": "id,title,type,reward_points,status,held_points",
            "order": "created_at.desc", "limit": "20",
        })

    def invite_link(self, code):
        """The bot's own deep link, so a referral is credited inside Telegram."""
        base = "https://t.me/" + os.environ.get("BOT_USERNAME", "EhalatyaiBot").lstrip("@")
        return "%s?start=%s" % (base, code) if code else base

    def attribute_referral(self, user_id, code):
        return self._rpc("bot_attribute_referral", {"p_user": user_id, "p_code": code})
