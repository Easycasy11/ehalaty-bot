"""Direct-Postgres backend for the bot.

Same interface as store.Store, but talks to the database with psycopg2 instead
of the REST API, so the only secret it needs is the database password
(DATABASE_URL). Useful when a host gives you no service-role key, or for
running the bot from a machine that only has the database password.
"""
import os
import secrets
import string

import psycopg2
import psycopg2.extras

from store import StoreError

PROFILE_COLS = "id, display_name, points, invite_code, is_banned, telegram_username"


class PgStore:
    def __init__(self, dsn=None):
        self.dsn = dsn or os.environ["DATABASE_URL"]
        self._conn = None

    # ---------- connection ----------
    def conn(self):
        if self._conn is None or self._conn.closed:
            self._conn = psycopg2.connect(self.dsn, connect_timeout=15)
            self._conn.autocommit = True
        return self._conn

    def _one(self, sql, params=None):
        with self.conn().cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return cur.fetchone()

    def _all(self, sql, params=None):
        with self.conn().cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()

    def _exec(self, sql, params=None):
        with self.conn().cursor() as cur:
            cur.execute(sql, params or ())
            return cur.rowcount

    # ---------- settings ----------
    def setting(self, key, default=None):
        row = self._one("select public.setting(%s) as v", (key,))
        return default if not row or row["v"] is None else row["v"]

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
        return self._one(
            "select p.%s from public.bot_links b join public.profiles p on p.id = b.user_id "
            "where b.telegram_id = %%s" % PROFILE_COLS.replace(", ", ", p."),
            (tg_id,),
        )

    def profile(self, user_id):
        return self._one("select %s from public.profiles where id = %%s" % PROFILE_COLS, (user_id,))

    def ensure_user(self, tg_id, username=None, first_name=None):
        prof = self.linked_profile(tg_id)
        if prof:
            return prof
        if username:
            row = self._one("select id from public.profiles where telegram_username ilike %s limit 1", (username,))
            if row:
                return self._link(tg_id, row["id"], username)
        email = "tg%s@bot.ehalaty.app" % tg_id
        password = "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24)) + "!9"
        name = (first_name or "عضو").strip()[:40] or "عضو"
        row = self._one(
            "insert into auth.users (id, instance_id, aud, role, email, encrypted_password, email_confirmed_at,"
            " raw_app_meta_data, raw_user_meta_data, created_at, updated_at)"
            " values (gen_random_uuid(), '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated',"
            " %s, crypt(%s, gen_salt('bf')), now(), '{\"provider\":\"email\",\"providers\":[\"email\"]}',"
            " jsonb_build_object('display_name', %s::text), now(), now()) returning id",
            (email, password, name),
        )
        if not row:
            raise StoreError("could not create the account")
        prof = self.profile(row["id"])
        if not prof:
            self._exec("insert into public.profiles (id, display_name, points) values (%s, %s, %s)",
                       (row["id"], name, int(self.setting("starter_points", 100) or 0)))
            prof = self.profile(row["id"])
        return self._link(tg_id, row["id"], username) if prof else None

    def _link(self, tg_id, user_id, username=None):
        self._exec(
            "insert into public.bot_links (telegram_id, user_id, telegram_username) values (%s, %s, %s)"
            " on conflict (telegram_id) do update set user_id = excluded.user_id,"
            " telegram_username = coalesce(excluded.telegram_username, public.bot_links.telegram_username)",
            (tg_id, user_id, username),
        )
        return self.profile(user_id)

    # ---------- listings ----------
    LISTING_COLS = "id, title, type, telegram_ref, required_action, reward_points, created_at, owner_id, is_pinned, status"

    def listings(self, kind=None, exclude_owner=None, limit=12):
        sql = "select %s from public.listings where status = 'active'" % self.LISTING_COLS
        params = []
        if kind:
            sql += " and type = %s"
            params.append(kind)
        if exclude_owner:
            sql += " and owner_id <> %s"
            params.append(exclude_owner)
        sql += " order by is_pinned desc, created_at desc limit %s"
        params.append(limit)
        return self._all(sql, tuple(params))

    def counts(self):
        rows = self._all("select type::text as t, count(*) as n from public.listings where status = 'active' group by 1")
        out = {"channel": 0, "group": 0, "bot": 0}
        for r in rows:
            out[r["t"]] = int(r["n"])
        return out

    def listing(self, listing_id):
        return self._one("select %s from public.listings where id = %%s" % self.LISTING_COLS, (listing_id,))

    def create_listing(self, user_id, kind, title, ref, action, reward):
        row = self._one(
            "select (public.bot_create_listing(%s, %s::public.listing_type, %s, %s, %s, %s)).*",
            (user_id, kind, title, ref, action, int(reward)),
        )
        return [row] if row else None

    def my_listings(self, user_id):
        return self._all(
            "select id, title, type, reward_points, status, held_points from public.listings"
            " where owner_id = %s order by created_at desc limit 20", (user_id,))

    def listing_claims(self, listing_id):
        return self._all(
            "select c.id, c.claimant_id, c.status, c.reviewed_at, c.left_reported_at, c.clawback_points,"
            " p.display_name, p.points"
            " from public.claims c join public.profiles p on p.id = c.claimant_id"
            " where c.listing_id = %s and c.status = 'confirmed'"
            " order by c.reviewed_at desc nulls last limit 20", (listing_id,))

    def claim(self, claim_id):
        return self._one(
            "select c.id, c.listing_id, c.claimant_id, c.status, c.left_reported_at, c.clawback_points,"
            " l.owner_id, l.title, l.reward_points, p.display_name"
            " from public.claims c join public.listings l on l.id = c.listing_id"
            " join public.profiles p on p.id = c.claimant_id where c.id = %s", (claim_id,))

    def report_left(self, claim_id, reporter_id):
        row = self._one("select public.report_member_left(%s, %s, 'owner') as a", (claim_id, reporter_id))
        return row["a"] if row else 0

    # ---------- automatic clawback ----------
    def listings_to_watch(self):
        return self._all("select * from public.listings_to_watch()")

    def set_chat_status(self, listing_id, chat_id, is_admin, note):
        self._exec(
            "update public.listings set chat_id = %s, bot_is_admin = %s, chat_checked_at = now(),"
            " chat_check_note = %s where id = %s",
            (chat_id, bool(is_admin), note, listing_id),
        )

    def pending_clawback_claims(self, listing_id):
        return self._all(
            "select c.id, c.claimant_id, p.display_name, b.telegram_id"
            " from public.claims c join public.profiles p on p.id = c.claimant_id"
            " left join public.bot_links b on b.user_id = c.claimant_id"
            " where c.listing_id = %s and c.status = 'confirmed' and c.left_reported_at is null",
            (listing_id,))

    def report_left_auto(self, claim_id):
        row = self._one("select public.report_member_left(%s, null, 'auto') as a", (claim_id,))
        return row["a"] if row else 0

    def telegram_id_for(self, user_id):
        row = self._one("select telegram_id from public.bot_links where user_id = %s limit 1", (user_id,))
        return row["telegram_id"] if row else None

    def invite_link(self, code):
        """The bot's own deep link, so a referral is credited inside Telegram."""
        base = "https://t.me/" + os.environ.get("BOT_USERNAME", "EhalatyaiBot").lstrip("@")
        return "%s?start=%s" % (base, code) if code else base

    def attribute_referral(self, user_id, code):
        row = self._one("select public.bot_attribute_referral(%s, %s) as r", (user_id, code))
        return row["r"] if row else None
