"""Direct-Postgres backend for the bot.

Same interface as store.Store, but talks to the database with psycopg2 instead
of the REST API, so the only secret it needs is the database password
(DATABASE_URL). Useful when a host gives you no service-role key, or for
running the bot from a machine that only has the database password.

Every write that moves points goes through a SQL function in sql/, so the bot
and the website share one set of rules and one ledger.
"""
import json
import os
import secrets
import string

import psycopg2
import psycopg2.extras

from store import StoreError

PROFILE_COLS = ("id, display_name, points, invite_code, is_banned, telegram_username, language, member_code")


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

    def _run(self, sql, params, fetch):
        """Run one statement and turn every database error into a StoreError.

        The SQL functions refuse things on purpose ('listing limit reached',
        'reward below minimum', ...). Without this translation psycopg2 raises
        its own exception, the handler in bot.py never sees a StoreError, and
        the member gets no reply at all.
        """
        try:
            with self.conn().cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(sql, params or ())
                if fetch == "one":
                    return cur.fetchone()
                if fetch == "all":
                    return cur.fetchall()
                return cur.rowcount
        except psycopg2.Error as exc:
            raise StoreError(str(exc).strip()) from exc

    def _one(self, sql, params=None):
        return self._run(sql, params, "one")

    def _all(self, sql, params=None):
        return self._run(sql, params, "all")

    def _exec(self, sql, params=None):
        return self._run(sql, params, "exec")

    # ---------- settings ----------
    def setting(self, key, default=None):
        row = self._one("select public.setting(%s) as v", (key,))
        return default if not row or row["v"] is None else row["v"]

    def setting_text(self, key, default=None):
        row = self._one("select public.setting_text(%s) as v", (key,))
        return default if not row or row["v"] is None else row["v"]

    def admin_telegram_id(self):
        return self._one(
            "select b.telegram_id from public.admins a join public.bot_links b on b.user_id = a.user_id"
            " order by a.created_at limit 1")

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
            "verify_auto_pay": int(self.setting("verify_auto_pay", 0) or 0),
            "notice_hours": int(self.setting("notice_hours", 6) or 6),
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
            " raw_app_meta_data, raw_user_meta_data, confirmation_token, recovery_token,"
            " email_change, email_change_token_new, email_change_token_current, created_at, updated_at)"
            " values (gen_random_uuid(), '00000000-0000-0000-0000-000000000000', 'authenticated', 'authenticated',"
            " %s, crypt(%s, gen_salt('bf')), now(), '{\"provider\":\"email\",\"providers\":[\"email\"]}',"
            " jsonb_build_object('display_name', %s::text), '', '', '', '', '', now(), now()) returning id",
            (email, password, name),
        )
        if not row:
            raise StoreError("could not create the account")
        prof = self.profile(row["id"])
        if not prof:
            # no starter points here: they land on the first approved claim
            self._exec("insert into public.profiles (id, display_name, points) values (%s, %s, 0)",
                       (row["id"], name))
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

    def telegram_id_for(self, user_id):
        row = self._one("select telegram_id from public.bot_links where user_id = %s limit 1", (user_id,))
        return row["telegram_id"] if row else None

    # ---------- listings: reading ----------
    LISTING_COLS = ("id, title, type, telegram_ref, required_action, reward_points, created_at,"
                    " owner_id, is_pinned, is_permanent, status, held_points, note,"
                    " slots_total, slots_taken")

    def _where(self, kind=None, q=None, exclude_owner=None, active_only=True):
        clauses, params = [], []
        if active_only:
            clauses.append("l.status = 'active'")
        if kind:
            clauses.append("l.type = %s")
            params.append(kind)
        if exclude_owner:
            clauses.append("l.owner_id <> %s")
            params.append(exclude_owner)
        if q:
            clauses.append("(l.title ilike %s or l.required_action ilike %s or l.telegram_ref ilike %s)")
            like = "%" + q + "%"
            params.extend([like, like, like])
        where = (" where " + " and ".join(clauses)) if clauses else ""
        return where, params

    def listings_page(self, kind=None, q=None, offset=0, limit=5, exclude_owner=None):
        where, params = self._where(kind, q, exclude_owner)
        sql = ("select l.id, l.title, l.type, l.telegram_ref, l.required_action, l.reward_points,"
               " l.is_pinned, l.is_permanent, l.status, l.owner_id, l.slots_total, l.slots_taken"
               " from public.listings l" + where +
               " order by l.is_pinned desc, l.created_at desc limit %s offset %s")
        return self._all(sql, tuple(params + [limit, offset]))

    def listings_total(self, kind=None, q=None, exclude_owner=None):
        where, params = self._where(kind, q, exclude_owner)
        row = self._one("select count(*) as n from public.listings l" + where, tuple(params))
        return int(row["n"]) if row else 0

    def listings(self, kind=None, exclude_owner=None, limit=12):
        return self.listings_page(kind=kind, exclude_owner=exclude_owner, limit=limit)

    def counts(self):
        rows = self._all("select type::text as t, count(*) as n from public.listings where status = 'active' group by 1")
        out = {"channel": 0, "group": 0, "bot": 0}
        for r in rows:
            out[r["t"]] = int(r["n"])
        return out

    def listing(self, listing_id):
        return self._one("select %s from public.listings where id = %%s" % self.LISTING_COLS, (listing_id,))

    def my_listings(self, user_id):
        return self._all(
            "select id, title, type, telegram_ref, required_action, reward_points, status,"
            " held_points, is_permanent, is_pinned, created_at"
            " from public.listings where owner_id = %s order by created_at desc limit 30", (user_id,))

    # ---------- the points sink: pin and feature ----------
    def ad_boost_prices(self):
        row = self._one("select public.bot_ad_boost_prices() as j")
        return (row or {}).get("j") or {}

    def ad_boosts(self, listing_id):
        rows = self._all("select kind, expires_at from public.bot_ad_boost where listing_id = %s",
                         (listing_id,))
        return {r["kind"]: r["expires_at"] for r in (rows or [])}

    def buy_ad_boost(self, user_id, listing_id, kind, days=7):
        row = self._one("select public.bot_ad_boost_buy(%s, %s, %s, %s) as j",
                        (user_id, listing_id, kind, int(days)))
        return (row or {}).get("j") or {}

    # ---------- «عندي مشكلة» tickets from the app ----------
    def tickets_due(self, limit=20):
        return self._all("select * from public.bot_tickets_due(%s)", (int(limit),))

    def ticket_mark(self, user_id):
        return self._exec("select public.bot_ticket_mark(%s)", (user_id,))

    # ---------- listings: writing ----------
    def credit_stars_payment(self, user_id, telegram_id, package, points, stars, charge_id,
                             provider_charge_id=None, payload=None, raw=None):
        row = self._one(
            "select * from public.bot_credit_stars_payment(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (user_id, int(telegram_id) if telegram_id else None, package, int(points), int(stars),
             charge_id, provider_charge_id, payload, json.dumps(raw) if raw else None),
        )
        return dict(row) if row else None

    # ---------- the owner's AI key ----------
    def save_ai_key(self, api_key, provider="unknown"):
        row = self._one(
            "insert into public.bot_ai_key (id, provider, api_key, updated_at)"
            " values (1, %s, %s, now())"
            " on conflict (id) do update set provider = excluded.provider,"
            " api_key = excluded.api_key, updated_at = now(),"
            " last_error = null, error_at = null"
            " returning provider, updated_at",
            (provider, api_key),
        )
        return dict(row) if row else None

    def ai_key_value(self):
        return self._one("select api_key from public.bot_ai_key where id = 1")

    def ai_key_status(self):
        """Everything about the key except the key."""
        return self._one(
            "select provider, updated_at, last_used_at, last_ok_at, last_error, error_at"
            " from public.bot_ai_key where id = 1")

    def mark_ai_use(self, ok, error=None):
        if ok:
            self._exec("update public.bot_ai_key set last_used_at = now(), last_ok_at = now(),"
                       " last_error = null, error_at = null where id = 1")
        else:
            self._exec("update public.bot_ai_key set last_used_at = now(), last_error = %s,"
                       " error_at = now() where id = 1", ((error or "")[:200],))

    def record_payment_issue(self, charge_id, telegram_id=None, package=None, stars=None,
                             provider_charge_id=None, payload=None, reason=None):
        """Keep the reference of a charge we could not credit, past log expiry."""
        row = self._one(
            "insert into public.bot_payment_issues (telegram_payment_charge_id, telegram_id,"
            " package, stars, provider_payment_charge_id, payload, reason)"
            " values (%s, %s, %s, %s, %s, %s, %s)"
            " on conflict (telegram_payment_charge_id) do nothing returning id",
            (charge_id, telegram_id, package, stars, provider_charge_id, payload, reason),
        )
        return dict(row) if row else None

    def stars_stats(self):
        return self._one("select * from public.bot_stars_stats()")

    def create_listing(self, user_id, kind, title, ref, action, reward, slots=1):
        row = self._one(
            "select * from public.bot_create_listing(%s, %s::public.listing_type, %s, %s, %s, %s, %s)",
            (user_id, kind, title, ref, action, int(reward), int(slots)),
        )
        return [row] if row else None

    def update_listing(self, listing_id, actor_id, title, ref, action):
        return self._one(
            "select * from public.bot_update_listing(%s, %s, %s, %s, %s)",
            (listing_id, actor_id, title, ref, action),
        )

    def set_listing_status(self, listing_id, actor_id, status):
        return self._one(
            "select * from public.bot_set_listing_status(%s, %s, %s::public.listing_status)",
            (listing_id, actor_id, status),
        )

    def delete_listing(self, listing_id, actor_id):
        self._exec("select public.bot_delete_listing(%s, %s)", (listing_id, actor_id))
        return True

    def set_language(self, user_id, lang):
        self._exec("update public.profiles set language = %s, updated_at = now() where id = %s", (lang, user_id))

    # ---------- claims ----------
    def has_claim(self, user_id, listing_id):
        row = self._one("select 1 from public.claims where listing_id = %s and claimant_id = %s limit 1",
                        (listing_id, user_id))
        return row is not None

    def create_claim(self, user_id, listing_id, proof, image=None):
        return self._one(
            "select * from public.bot_create_claim(%s, %s, %s, %s)",
            (user_id, listing_id, proof, image),
        )

    def claim(self, claim_id):
        return self._one(
            "select c.id, c.listing_id, c.claimant_id, c.status, c.proof_text, c.proof_image_path,"
            " c.created_at, c.reviewed_at, c.left_reported_at, c.clawback_points,"
            " c.check_status, c.check_at, c.check_chat, c.check_detail,"
            " l.owner_id, l.title, l.reward_points, l.status as listing_status, p.display_name, p.points as claimant_points"
            " from public.claims c join public.listings l on l.id = c.listing_id"
            " join public.profiles p on p.id = c.claimant_id where c.id = %s", (claim_id,))

    def slot_alerts_due(self, limit=100):
        """Ads whose places are about to run out, and whose owner has not been told lately."""
        return self._all("select listing_id, owner_id, title, slots_left, slots_total, reward"
                         " from public.bot_slot_alerts_due(%s)", (int(limit),))

    def mark_slot_alert(self, listing_id, slots_left):
        self._exec("select public.bot_slot_alert_mark(%s, %s)", (listing_id, int(slots_left)))

    def notice_due(self, hours=6, limit=200):
        """Members worth a short notice now: points arrived, or proofs waiting on them."""
        return self._all("select user_id, credits, credit_points, waiting"
                         " from public.bot_notice_due(%s, %s)", (int(hours), int(limit)))

    def mark_notice(self, user_id, kind="digest"):
        """Remember that this member was told, so the next notice waits its turn."""
        self._exec("select public.bot_notice_mark(%s, %s)", (user_id, kind))

    def set_claim_check(self, claim_id, status, chat=None, detail=None):
        """Record what Telegram answered about this claim, with its time."""
        return self._one("select * from public.bot_claim_check(%s, %s, %s, %s)",
                         (claim_id, status, chat, detail))

    def auto_approve_now(self, claim_id):
        """Pay a claim the automatic check passed, with the site's own approve_claim()."""
        return self._one("select * from public.auto_approve_claim_now(%s)", (claim_id,))

    def approve_claim(self, claim_id, actor_id):
        return self._one("select * from public.bot_approve_claim(%s, %s)", (claim_id, actor_id))

    def reject_claim(self, claim_id, actor_id, reason=None):
        return self._one("select * from public.bot_reject_claim(%s, %s, %s)", (claim_id, actor_id, reason))

    def pending_claims(self, owner_id, limit=20):
        return self._all(
            "select c.id, c.listing_id, c.proof_text, c.created_at, l.title, l.reward_points, l.status as listing_status,"
            " p.display_name, p.id as claimant_id"
            " from public.claims c join public.listings l on l.id = c.listing_id"
            " join public.profiles p on p.id = c.claimant_id"
            " where l.owner_id = %s and c.status = 'pending_review'"
            " order by c.created_at asc limit %s", (owner_id, limit))

    def my_claims(self, user_id, limit=20):
        return self._all(
            "select c.id, c.status, c.proof_text, c.created_at, c.reviewed_at,"
            " l.title, l.reward_points, l.type, l.status as listing_status"
            " from public.claims c join public.listings l on l.id = c.listing_id"
            " where c.claimant_id = %s order by c.created_at desc limit %s", (user_id, limit))

    def listing_claims(self, listing_id):
        return self._all(
            "select c.id, c.claimant_id, c.status, c.reviewed_at, c.left_reported_at, c.clawback_points,"
            " p.display_name, p.points"
            " from public.claims c join public.profiles p on p.id = c.claimant_id"
            " where c.listing_id = %s and c.status = 'confirmed'"
            " order by c.reviewed_at desc nulls last limit 20", (listing_id,))

    def report_left(self, claim_id, reporter_id):
        row = self._one("select public.report_member_left(%s, %s, 'owner') as a", (claim_id, reporter_id))
        return row["a"] if row else 0

    # ---------- automatic approval ----------
    def auto_approve_due(self, hours=None, limit=50):
        return self._all("select * from public.auto_approve_due_claims(%s, %s)", (hours, limit))

    # ---------- automatic clawback ----------
    def listings_to_watch(self):
        return self._all("select * from public.listings_to_watch()")

    def listings_to_recheck(self):
        return self._all("select * from public.listings_to_recheck()")

    def set_chat_status(self, listing_id, chat_id, is_admin, note):
        self._exec(
            "update public.listings set chat_id = %s, bot_is_admin = %s, chat_checked_at = now(),"
            " chat_check_note = %s where id = %s",
            (chat_id, bool(is_admin), note, listing_id),
        )

    # ---------- paid promotion packages ----------
    def admin_telegram_ids(self):
        rows = self._all(
            "select b.telegram_id from public.admins a join public.bot_links b on b.user_id = a.user_id")
        return [r["telegram_id"] for r in rows if r.get("telegram_id")]

    def promo_orders_to_notify(self):
        return self._all("select * from public.promo_orders_to_notify()")

    def mark_promo_notified(self, order_id, side):
        self._exec("select public.mark_promo_notified(%s, %s)", (order_id, side))

    def promo_order(self, order_id):
        return self._one("select * from public.promo_orders where id = %s", (order_id,))

    def set_promo_order_status(self, order_id, status, reason=None):
        row = self._one("select to_json(public.set_promo_order_status(%s, %s, %s)) as j",
                        (order_id, status, reason))
        return (row or {}).get("j")

    def promo_payment_info(self):
        row = self._one("select public.promo_payment_info() as j")
        return (row or {}).get("j") or {}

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

    # ---------- weather: the member's chosen governorate ----------
    def weather_place(self, user_id):
        return self._one("select city, lat, lon from public.bot_weather where user_id = %s", (user_id,))

    def set_weather_place(self, user_id, city, lat, lon):
        self._exec("insert into public.bot_weather (user_id, city, lat, lon, updated_at)"
                   " values (%s, %s, %s, %s, now())"
                   " on conflict (user_id) do update set city = excluded.city,"
                   " lat = excluded.lat, lon = excluded.lon, updated_at = now()",
                   (user_id, city, float(lat), float(lon)))
        return True

    # ---------- the short member number ----------
    def member_by_code(self, code):
        return self._one("select %s from public.profiles where member_code = %%s" % PROFILE_COLS, (code,))

    def members_page(self, offset=0, limit=10):
        return self._all("select id, member_code, display_name, points, is_banned"
                         " from public.profiles order by member_code"
                         " offset %s limit %s", (offset, limit))

    def referral_counts(self, user_id):
        """How many members this one invited, and how many of them did something in
        the last seven days. Display only: nothing here moves points."""
        row = self._one(
            "select count(*)::int as invited,"
            "       count(*) filter (where r.rewarded_at is not null)::int as paid,"
            "       count(*) filter (where r.rewarded_at is null)::int as pending,"
            "       count(*) filter (where a.id is not null)::int as active7"
            "  from public.referrals r"
            "  left join lateral ("
            "    select p.id from public.profiles p"
            "     where p.id = r.invitee_id and ("
            "       exists (select 1 from public.claims c"
            "                where c.claimant_id = p.id and c.created_at >= now() - interval '7 days')"
            "       or exists (select 1 from public.bot_translate_usage u"
            "                where u.user_id = p.id and u.used_on >= (now() - interval '7 days')::date)"
            "       or exists (select 1 from public.bot_links l join public.bot_reminders b"
            "                on b.telegram_id = l.telegram_id"
            "                where l.user_id = p.id and b.created_at >= now() - interval '7 days')"
            "     )) a on true"
            " where r.inviter_id = %s", (user_id,))
        return {"invited": int((row or {}).get("invited") or 0),
                "paid": int((row or {}).get("paid") or 0),
                "pending": int((row or {}).get("pending") or 0),
                "active7": int((row or {}).get("active7") or 0)}

    def remember_chat(self, chat_id, title=None, username=None, kind=None):
        """Write down a channel the bot can see, and say whether it is new.

        A private channel's id arrives only inside an update, so it is stored the
        moment it is seen. True means this is the first time the bot saw it.
        """
        if not chat_id:
            return False
        row = self._one("select 1 as seen from public.bot_channels_seen where chat_id = %s", (chat_id,))
        self._exec(
            "insert into public.bot_channels_seen (chat_id, title, username, kind)"
            " values (%s, %s, %s, %s)"
            " on conflict (chat_id) do update set title = coalesce(excluded.title, bot_channels_seen.title),"
            "   username = coalesce(excluded.username, bot_channels_seen.username),"
            "   kind = coalesce(excluded.kind, bot_channels_seen.kind)",
            (chat_id, title, username, kind))
        return not row

    def mark_chat_post(self, chat_id, title=None, username=None, kind=None):
        """A post in a channel the bot can see: remember it and touch last_post_at."""
        if not chat_id:
            return False
        row = self._one("select 1 as seen from public.bot_channels_seen where chat_id = %s", (chat_id,))
        self._exec(
            "insert into public.bot_channels_seen (chat_id, title, username, kind, last_post_at)"
            " values (%s, %s, %s, %s, now())"
            " on conflict (chat_id) do update set title = coalesce(excluded.title, bot_channels_seen.title),"
            "   username = coalesce(excluded.username, bot_channels_seen.username),"
            "   kind = coalesce(excluded.kind, bot_channels_seen.kind), last_post_at = now()",
            (chat_id, title, username, kind))
        return not row

    def needs_task_notice(self, user_id):
        """True for a member who still has no points and never heard how to earn
        the signup reward. No time window: someone who signs up on the site and
        only opens the bot a day later still needs to be told, otherwise their
        balance just sits at zero with no explanation."""
        row = self._one(
            "select 1 as ok from public.profiles"
            " where id = %s and task_notice_at is null"
            "   and starter_paid_at is null and coalesce(points, 0) = 0", (user_id,))
        return bool(row)

    def mark_task_notice(self, user_id):
        self._exec("update public.profiles set task_notice_at = now()"
                   " where id = %s and task_notice_at is null", (user_id,))
        return True

    def referral_counts_for(self, user_ids):
        """The same counts for a whole page of members, in one query."""
        ids = [i for i in (user_ids or []) if i]
        if not ids:
            return {}
        rows = self._all(
            "select r.inviter_id::text as user_id, count(*)::int as invited"
            "  from public.referrals r where r.inviter_id::text = any(%s)"
            " group by 1", (ids,))
        return {row["user_id"]: int(row["invited"] or 0) for row in rows or []}

    # ---------- the referral contest: invites inside one window ----------
    def contest_leaderboard(self, start, end):
        """Every inviter with at least one invite inside [start, end), best first.

        An invite counts once the invited member has done their first task, which
        is the rule the bot and the site already use for the referral reward (and
        what the announcement promises). Both ends of that rule have to fall
        inside the window: the signup (created_at) and the approval on the first
        task (rewarded_at). Without the second bound an invite made inside the
        window whose task is approved after it would still move the ranking, so
        the standings would keep changing after the announced last day. The
        window is half-open, so an approval stamped at `end` is already too late.
        The place comes from the number of invites, then from who got there
        first, so two members on the same number never swap places between two
        reads of the same screen. Test accounts are left out before ranking, so
        the places have no gaps. An invite whose invitee carries the inviter's own
        display name (compared with case and spacing normalised) is left out too:
        that is one person signing up a second account, not a real invite.

        A merged account's invites belong to the account it now lives in, the same
        way bot_pay_referral pays them: p0 is the inviter as recorded and p is the
        account that inviter resolved to, so every rule below reads p. Without
        this an alias left behind by a merge would take a place of its own with
        zero points while the real account went without."""
        return self._all(
            "with c as ("
            "  select p.id as uid, count(*)::int as invites,"
            "         max(coalesce(r.rewarded_at, r.created_at)) as last_at"
            "    from public.referrals r"
            "    join public.profiles p0 on p0.id = r.inviter_id"
            "    join public.profiles p on p.id = coalesce(p0.merged_into, p0.id)"
            "    left join public.profiles ip on ip.id = r.invitee_id"
            "   where r.created_at >= %s and r.created_at < %s"
            "     and r.rewarded_at is not null"
            "     and r.rewarded_at < %s"
            "     and not coalesce(p.is_test, false)"
            "     and not ("
            "       coalesce(lower(regexp_replace(btrim(ip.display_name), '\\s+', ' ', 'g')), '') <> ''"
            "       and lower(regexp_replace(btrim(ip.display_name), '\\s+', ' ', 'g'))"
            "           = lower(regexp_replace(btrim(p.display_name), '\\s+', ' ', 'g')))"
            "   group by 1),"
            " ranked as ("
            "  select uid, invites, last_at,"
            "         row_number() over (order by invites desc, last_at asc, uid asc) as place"
            "    from c)"
            " select p.id::text as user_id, p.member_code, p.display_name,"
            "        k.invites, k.place"
            "   from ranked k join public.profiles p on p.id = k.uid"
            "  order by k.place", (start, end, end))

    def contest_prize_paid(self, user_id, reason):
        """True when this member already has a ledger row for this contest."""
        return bool(self._one(
            "select 1 from public.points_ledger where user_id = %s and reason = %s limit 1",
            (user_id, reason)))

    def members_total(self):
        row = self._one("select count(*) as n from public.profiles", None)
        return int((row or {}).get("n") or 0)

    def add_points(self, user_id, amount, reason, kind="grant"):
        return self._one("select * from public.bot_add_points(%s, %s, %s, %s)",
                         (user_id, amount, reason, kind))

    # ---------- the daily login bonus and «مهام النهاردة» ----------
    def take_daily_bonus(self, user_id, day, points=30):
        """The day's bonus, or None when this member was already paid today.

        The database row (member + Cairo day) is the guard, so two taps, a retried
        update or two workers can never credit it twice."""
        row = self._one("select public.bot_daily_bonus(%s, %s, %s) as points",
                        (user_id, day, int(points)))
        return None if not row else row["points"]

    def daily_picks(self, user_id, day):
        """The day's stored ids as plain strings.

        The cast to text[] is load-bearing: psycopg2 has no adapter for uuid here,
        so a uuid[] arrives as the raw array literal text and iterating it hands
        back one character per id, which made every card on «مهام النهاردة»
        vanish. text[] comes back as a real list, and the string branch below
        keeps any other backend honest.
        """
        row = self._one("select listing_ids::text[] as listing_ids from public.bot_daily_picks"
                        " where user_id = %s and pick_date = %s", (user_id, day))
        if not row:
            return []
        value = row["listing_ids"] or []
        if isinstance(value, str):
            value = [part.strip().strip('"') for part in value.strip("{}").split(",") if part.strip()]
        return [str(i) for i in value]

    def save_daily_picks(self, user_id, day, listing_ids):
        """Store the day's picks once; a second call keeps what is already there."""
        self._exec("insert into public.bot_daily_picks (user_id, pick_date, listing_ids)"
                   " values (%s, %s, %s::uuid[]) on conflict (user_id, pick_date) do nothing",
                   (user_id, day, list(listing_ids)))
        return self.daily_picks(user_id, day)

    def today_candidates(self, user_id, day, limit=3):
        """The ads this member can still do today, in the day's own fixed order."""
        return self._all(
            "select l.id, l.title, l.type, l.telegram_ref, l.required_action, l.reward_points,"
            " l.is_pinned, l.is_permanent, l.status, l.owner_id, l.slots_total, l.slots_taken"
            " from public.bot_today_candidates(%s, %s, %s) with ordinality as c(id, n)"
            " join public.listings l on l.id = c.id order by c.n",
            (user_id, day, int(limit)))

    # ---------- the first approved claim ----------
    def first_task_notice_take(self, user_id, claim_id=None):
        """True only the first time: the row is the guard for the one message."""
        row = self._one("select public.bot_first_task_take(%s, %s) as ok", (user_id, claim_id))
        return bool(row and row["ok"])

    def first_task_pending(self, limit=50):
        return self._all("select user_id, claim_id from public.bot_first_task_pending(%s)",
                         (int(limit),))

    # ---------- members whose Telegram blocked the bot ----------
    def mark_notify_off(self, user_id):
        self._exec("insert into public.bot_notify_off (user_id, blocked_at) values (%s, now())"
                   " on conflict (user_id) do update set blocked_at = now()", (user_id,))
        return True

    def clear_notify_off(self, user_id):
        self._exec("delete from public.bot_notify_off where user_id = %s", (user_id,))
        return True

    def notify_off(self, user_id):
        return bool(self._one("select 1 from public.bot_notify_off where user_id = %s", (user_id,)))

    # ---------- claims left on an ad that stayed paused ----------
    def close_stale_paused_claims(self, days=None, limit=50):
        return self._all("select * from public.close_stale_paused_claims(%s, %s)", (days, limit))

    # ---------- translate: the member's characters today ----------
    def translate_chars_today(self, user_id, day):
        row = self._one("select chars from public.bot_translate_usage"
                        " where user_id = %s and used_on = %s", (user_id, day))
        return int(row["chars"]) if row else 0

    def add_translate_chars(self, user_id, day, chars):
        self._exec("insert into public.bot_translate_usage (user_id, used_on, chars)"
                   " values (%s, %s, %s)"
                   " on conflict (user_id, used_on) do update"
                   " set chars = public.bot_translate_usage.chars + excluded.chars",
                   (user_id, day, int(chars)))
        return True

    # ---------- growth: the daily post and the two-day nudge ----------
    def account_counts(self):
        return self._one("select * from public.bot_account_counts()")

    def channel_posted(self, day):
        return bool(self._one("select 1 from public.bot_channel_posts where post_date = %s", (day,)))

    def record_channel_post(self, day, kind, chat_id=None, message_id=None):
        self._exec("insert into public.bot_channel_posts (post_date, kind, chat_id, message_id)"
                   " values (%s, %s, %s, %s) on conflict (post_date) do nothing",
                   (day, kind, chat_id, message_id))

    def nudge_candidates(self, hours_from=48, hours_to=72, limit=50):
        """Members who joined in that window, invited nobody, and were never nudged."""
        return self._all(
            "select p.id, p.display_name, p.invite_code, p.language"
            " from public.profiles p join public.bot_links b on b.user_id = p.id"
            " where not p.is_test and not p.is_banned"
            " and p.created_at <= now() - (%s || ' hours')::interval"
            " and p.created_at > now() - (%s || ' hours')::interval"
            " and not exists (select 1 from public.referrals r where r.inviter_id = p.id)"
            " and not exists (select 1 from public.bot_nudges n where n.user_id = p.id)"
            " order by p.created_at limit %s",
            (str(hours_from), str(hours_to), int(limit)))

    def mark_nudged(self, user_id):
        self._exec("insert into public.bot_nudges (user_id) values (%s)"
                   " on conflict (user_id) do nothing", (user_id,))

    # ---------- referrals ----------
    def invite_link(self, code):
        """The bot's own deep link, so a referral is credited inside Telegram."""
        base = "https://t.me/" + os.environ.get("BOT_USERNAME", "EhalatyaiBot").lstrip("@")
        return "%s?start=%s" % (base, code) if code else base

    def attribute_referral(self, user_id, code):
        row = self._one("select public.bot_attribute_referral(%s, %s) as r", (user_id, code))
        return row["r"] if row else None

    # ---------- free extras: caches, reminders, group settings, weekly contest ----------
    def kv_get(self, key):
        row = self._one("select value from public.bot_kv where key = %s", (key,))
        return row["value"] if row else None

    def kv_set(self, key, value):
        self._exec("insert into public.bot_kv (key, value, updated_at) values (%s, %s::jsonb, now())"
                   " on conflict (key) do update set value = excluded.value, updated_at = now()",
                   (key, json.dumps(value, default=str)))
        return True

    def add_reminder(self, tg_id, text, due_at):
        return self._one("insert into public.bot_reminders (telegram_id, text, due_at)"
                         " values (%s, %s, %s) returning id, text, due_at", (tg_id, text, due_at))

    def due_reminders(self, limit=50):
        return self._all("select id, telegram_id, text, due_at from public.bot_reminders"
                         " where sent_at is null and due_at <= now() order by due_at limit %s", (limit,))

    def mark_reminder_sent(self, reminder_id):
        self._exec("update public.bot_reminders set sent_at = now() where id = %s", (reminder_id,))
        return True

    def my_reminders(self, tg_id, limit=10):
        return self._all("select id, text, due_at from public.bot_reminders"
                         " where telegram_id = %s and sent_at is null order by due_at limit %s", (tg_id, limit))

    def delete_reminder(self, reminder_id, tg_id):
        self._exec("delete from public.bot_reminders where id = %s and telegram_id = %s", (reminder_id, tg_id))
        return True

    def group_settings(self, chat_id):
        return self._one("select chat_id, title, antilink, welcome, welcome_text"
                         " from public.bot_group_settings where chat_id = %s", (chat_id,))

    def set_group_settings(self, chat_id, title=None, **fields):
        wanted = {k: v for k, v in fields.items()
                  if k in ("antilink", "welcome", "welcome_text") and v is not None}
        self._exec("insert into public.bot_group_settings (chat_id, title) values (%s, %s)"
                   " on conflict (chat_id) do update set title = coalesce(excluded.title,"
                   " public.bot_group_settings.title), updated_at = now()", (chat_id, title))
        for key, value in wanted.items():
            self._exec("update public.bot_group_settings set %s = %%s, updated_at = now() where chat_id = %%s" % key,
                       (value, chat_id))
        return self.group_settings(chat_id)

    def week_earners(self, start, end, limit=3):
        return self._all("select user_id, earned from public.bot_week_earners(%s, %s, %s)",
                         (start, end, int(limit)))

    def top_members(self, limit=3):
        return self._all("select user_id, earned from public.bot_top_members(%s)", (int(limit),))

    def award_week(self, week, place, user_id, amount):
        row = self._one("select public.bot_award_week(%s, %s, %s, %s) as ok",
                        (week, int(place), user_id, int(amount)))
        return bool(row and row["ok"])

    # ---------- TOP: partner channels ----------
    TOP_COLS = "id, title, handle, link, description, sort_order, hidden"

    def top_channels(self, include_hidden=False):
        where = "" if include_hidden else " where hidden = false"
        return self._all("select %s from public.bot_top_channels%s order by sort_order, id"
                         % (self.TOP_COLS, where))

    def top_channel(self, channel_id):
        return self._one("select %s from public.bot_top_channels where id = %%s" % self.TOP_COLS,
                         (channel_id,))

    def add_top_channel(self, title, handle, link, description, sort_order):
        return self._one(
            "insert into public.bot_top_channels (title, handle, link, description, sort_order)"
            " values (%s, %s, %s, %s, %s) returning %s"
            % ("%s, %s, %s, %s, %s", self.TOP_COLS),
            (title, handle, link, description, int(sort_order)),
        )

    def set_top_channel_hidden(self, channel_id, hidden):
        self._exec("update public.bot_top_channels set hidden = %s, updated_at = now() where id = %s",
                   (bool(hidden), channel_id))
        return self.top_channel(channel_id)

    def delete_top_channel(self, channel_id):
        self._exec("delete from public.bot_top_channels where id = %s", (channel_id,))
        return True

        row = self._one("select count(*) as n from public.profiles", None)
        return int((row or {}).get("n") or 0)

    def add_points(self, user_id, amount, reason, kind="grant"):
        return self._one("select * from public.bot_add_points(%s, %s, %s, %s)",
                         (user_id, amount, reason, kind))

    # ---------- members whose Telegram blocked the bot ----------
    def mark_notify_off(self, user_id):
        self._exec("insert into public.bot_notify_off (user_id, blocked_at) values (%s, now())"
                   " on conflict (user_id) do update set blocked_at = now()", (user_id,))
        return True

    def clear_notify_off(self, user_id):
        self._exec("delete from public.bot_notify_off where user_id = %s", (user_id,))
        return True

    def notify_off(self, user_id):
        return bool(self._one("select 1 from public.bot_notify_off where user_id = %s", (user_id,)))

    # ---------- claims left on an ad that stayed paused ----------
    def close_stale_paused_claims(self, days=None, limit=50):
        return self._all("select * from public.close_stale_paused_claims(%s, %s)", (days, limit))

    # ---------- translate: the member's characters today ----------
    def translate_chars_today(self, user_id, day):
        row = self._one("select chars from public.bot_translate_usage"
                        " where user_id = %s and used_on = %s", (user_id, day))
        return int(row["chars"]) if row else 0

    def add_translate_chars(self, user_id, day, chars):
        self._exec("insert into public.bot_translate_usage (user_id, used_on, chars)"
                   " values (%s, %s, %s)"
                   " on conflict (user_id, used_on) do update"
                   " set chars = public.bot_translate_usage.chars + excluded.chars",
                   (user_id, day, int(chars)))
        return True

    # ---------- growth: the daily post and the two-day nudge ----------
    def account_counts(self):
        return self._one("select * from public.bot_account_counts()")

    def channel_posted(self, day):
        return bool(self._one("select 1 from public.bot_channel_posts where post_date = %s", (day,)))

    def record_channel_post(self, day, kind, chat_id=None, message_id=None):
        self._exec("insert into public.bot_channel_posts (post_date, kind, chat_id, message_id)"
                   " values (%s, %s, %s, %s) on conflict (post_date) do nothing",
                   (day, kind, chat_id, message_id))

    def nudge_candidates(self, hours_from=48, hours_to=72, limit=50):
        """Members who joined in that window, invited nobody, and were never nudged."""
        return self._all(
            "select p.id, p.display_name, p.invite_code, p.language"
            " from public.profiles p join public.bot_links b on b.user_id = p.id"
            " where not p.is_test and not p.is_banned"
            " and p.created_at <= now() - (%s || ' hours')::interval"
            " and p.created_at > now() - (%s || ' hours')::interval"
            " and not exists (select 1 from public.referrals r where r.inviter_id = p.id)"
            " and not exists (select 1 from public.bot_nudges n where n.user_id = p.id)"
            " order by p.created_at limit %s",
            (str(hours_from), str(hours_to), int(limit)))

    def mark_nudged(self, user_id):
        self._exec("insert into public.bot_nudges (user_id) values (%s)"
                   " on conflict (user_id) do nothing", (user_id,))

    # ---------- referrals ----------
    def invite_link(self, code):
        """The bot's own deep link, so a referral is credited inside Telegram."""
        base = "https://t.me/" + os.environ.get("BOT_USERNAME", "EhalatyaiBot").lstrip("@")
        return "%s?start=%s" % (base, code) if code else base

    def attribute_referral(self, user_id, code):
        row = self._one("select public.bot_attribute_referral(%s, %s) as r", (user_id, code))
        return row["r"] if row else None

    # ---------- free extras: caches, reminders, group settings, weekly contest ----------
    def kv_get(self, key):
        row = self._one("select value from public.bot_kv where key = %s", (key,))
        return row["value"] if row else None

    def kv_set(self, key, value):
        self._exec("insert into public.bot_kv (key, value, updated_at) values (%s, %s::jsonb, now())"
                   " on conflict (key) do update set value = excluded.value, updated_at = now()",
                   (key, json.dumps(value, default=str)))
        return True

    def add_reminder(self, tg_id, text, due_at):
        return self._one("insert into public.bot_reminders (telegram_id, text, due_at)"
                         " values (%s, %s, %s) returning id, text, due_at", (tg_id, text, due_at))

    def due_reminders(self, limit=50):
        return self._all("select id, telegram_id, text, due_at from public.bot_reminders"
                         " where sent_at is null and due_at <= now() order by due_at limit %s", (limit,))

    def mark_reminder_sent(self, reminder_id):
        self._exec("update public.bot_reminders set sent_at = now() where id = %s", (reminder_id,))
        return True

    def my_reminders(self, tg_id, limit=10):
        return self._all("select id, text, due_at from public.bot_reminders"
                         " where telegram_id = %s and sent_at is null order by due_at limit %s", (tg_id, limit))

    def delete_reminder(self, reminder_id, tg_id):
        self._exec("delete from public.bot_reminders where id = %s and telegram_id = %s", (reminder_id, tg_id))
        return True

    def group_settings(self, chat_id):
        return self._one("select chat_id, title, antilink, welcome, welcome_text"
                         " from public.bot_group_settings where chat_id = %s", (chat_id,))

    def set_group_settings(self, chat_id, title=None, **fields):
        wanted = {k: v for k, v in fields.items()
                  if k in ("antilink", "welcome", "welcome_text") and v is not None}
        self._exec("insert into public.bot_group_settings (chat_id, title) values (%s, %s)"
                   " on conflict (chat_id) do update set title = coalesce(excluded.title,"
                   " public.bot_group_settings.title), updated_at = now()", (chat_id, title))
        for key, value in wanted.items():
            self._exec("update public.bot_group_settings set %s = %%s, updated_at = now() where chat_id = %%s" % key,
                       (value, chat_id))
        return self.group_settings(chat_id)

    def week_earners(self, start, end, limit=3):
        return self._all("select user_id, earned from public.bot_week_earners(%s, %s, %s)",
                         (start, end, int(limit)))

    def top_members(self, limit=3):
        return self._all("select user_id, earned from public.bot_top_members(%s)", (int(limit),))

    def award_week(self, week, place, user_id, amount):
        row = self._one("select public.bot_award_week(%s, %s, %s, %s) as ok",
                        (week, int(place), user_id, int(amount)))
        return bool(row and row["ok"])

    # ---------- TOP: partner channels ----------
    TOP_COLS = "id, title, handle, link, description, sort_order, hidden"

    def top_channels(self, include_hidden=False):
        where = "" if include_hidden else " where hidden = false"
        return self._all("select %s from public.bot_top_channels%s order by sort_order, id"
                         % (self.TOP_COLS, where))

    def top_channel(self, channel_id):
        return self._one("select %s from public.bot_top_channels where id = %%s" % self.TOP_COLS,
                         (channel_id,))

    def add_top_channel(self, title, handle, link, description, sort_order):
        return self._one(
            "insert into public.bot_top_channels (title, handle, link, description, sort_order)"
            " values (%s, %s, %s, %s, %s) returning %s"
            % ("%s, %s, %s, %s, %s", self.TOP_COLS),
            (title, handle, link, description, int(sort_order)),
        )

    def set_top_channel_hidden(self, channel_id, hidden):
        self._exec("update public.bot_top_channels set hidden = %s, updated_at = now() where id = %s",
                   (bool(hidden), channel_id))
        return self.top_channel(channel_id)

    def delete_top_channel(self, channel_id):
        self._exec("delete from public.bot_top_channels where id = %s", (channel_id,))
        return True
