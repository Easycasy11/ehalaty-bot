-- Telegram Mini App for إحالاتي: verified identity, no login.
--
-- The page opens inside Telegram from a web_app button. Telegram hands it
-- initData, and the only trustworthy way to read the member out of it is to
-- check its signature on the server with the bot token. There is no server of
-- our own here, so the check runs in the database:
--
--   secret_key = HMAC_SHA256(key = 'WebAppData', msg = bot token)
--   hash       = HMAC_SHA256(key = secret_key,    msg = data_check_string)
--
-- Only the derived secret_key is stored (bot_app_secret), never the bot token:
-- someone who reads this table could forge an app session, but cannot speak to
-- Telegram as the bot. The key is written by .github/workflows/webapp-secret.yml,
-- which is the only place that ever sees the token.
--
-- A verified open gets a session token (bot_app_sessions) so the app can read
-- its data with plain RPC calls instead of re-sending initData on every screen.

create extension if not exists pgcrypto with schema extensions;

-- ------------------------------------------------------------ the derived key
create table if not exists public.bot_app_secret (
  id integer primary key check (id = 1),
  secret bytea not null,
  updated_at timestamptz not null default now()
);

-- One row per signed-in app session. Deleting a row logs that device out.
create table if not exists public.bot_app_sessions (
  token text primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index if not exists bot_app_sessions_user on public.bot_app_sessions (user_id);

-- The key can only be written by the bot's own database role. It is never
-- readable through the API: the table is locked down and no function returns it.
create or replace function public.bot_webapp_secret_set(p_hex text)
returns boolean
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
begin
  if p_hex is null or length(btrim(p_hex)) < 64 then
    raise exception 'a sha256 key in hex is required';
  end if;
  insert into public.bot_app_secret (id, secret, updated_at)
  values (1, decode(btrim(p_hex), 'hex'), now())
  on conflict (id) do update set secret = excluded.secret, updated_at = now();
  return true;
end;
$fn$;

do $do$
begin
  execute 'revoke all on function public.bot_webapp_secret_set(text) from public';
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'revoke all on function public.bot_webapp_secret_set(text) from anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'revoke all on function public.bot_webapp_secret_set(text) from authenticated';
  end if;
  execute 'alter table public.bot_app_secret enable row level security';
end;
$do$;

-- ------------------------------------------------------- percent decoding
-- Telegram sends initData as application/x-www-form-urlencoded, so the JSON in
-- `user` arrives as %7B%22id%22... Decoding byte by byte keeps a multi-byte
-- Arabic name intact.
create or replace function public.bot_url_decode(p text)
returns text
language plpgsql
immutable
as $fn$
declare
  i integer := 1;
  c text;
  bytes bytea := ''::bytea;
begin
  if p is null then
    return null;
  end if;
  while i <= length(p) loop
    c := substr(p, i, 1);
    if c = '%' and substr(p, i + 1, 2) ~ '^[0-9A-Fa-f]{2}$' then
      bytes := bytes || decode(substr(p, i + 1, 2), 'hex');
      i := i + 3;
    elsif c = '+' then
      bytes := bytes || convert_to(' ', 'UTF8');
      i := i + 1;
    else
      bytes := bytes || convert_to(c, 'UTF8');
      i := i + 1;
    end if;
  end loop;
  return convert_from(bytes, 'UTF8');
end;
$fn$;

-- ------------------------------------------------------------ the sign-in
-- Checks the signature, freshness (24h) and the linked member, then hands out a
-- session token. Anything that does not check out is refused with a reason the
-- page can show, never with a half-signed-in state.
create or replace function public.bot_webapp_auth(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_secret bytea;
  v_part text;
  v_key text;
  v_val text;
  v_pairs jsonb := '{}'::jsonb;
  v_hash text;
  v_dcs text;
  v_auth_date bigint;
  v_tg bigint;
  v_user uuid;
  v_token text;
  v_profile record;
begin
  select secret into v_secret from public.bot_app_secret where id = 1;
  if v_secret is null then
    raise exception 'the app key is not set yet';
  end if;
  if coalesce(btrim(p_init_data), '') = '' then
    raise exception 'no init data';
  end if;

  foreach v_part in array string_to_array(p_init_data, '&') loop
    v_key := public.bot_url_decode(split_part(v_part, '=', 1));
    v_val := public.bot_url_decode(substr(v_part, length(split_part(v_part, '=', 1)) + 2));
    continue when coalesce(v_key, '') = '';
    if v_key = 'hash' then
      v_hash := lower(v_val);
    elsif v_key <> 'signature' then
      v_pairs := v_pairs || jsonb_build_object(v_key, v_val);
    end if;
  end loop;

  if v_hash is null then
    raise exception 'the init data carries no hash';
  end if;
  select string_agg(k || '=' || (v_pairs ->> k), E'\n' order by k)
    into v_dcs from jsonb_object_keys(v_pairs) as k;
  if encode(hmac(convert_to(v_dcs, 'UTF8'), v_secret, 'sha256'), 'hex') <> v_hash then
    raise exception 'the init data signature does not match';
  end if;

  v_auth_date := coalesce((v_pairs ->> 'auth_date')::bigint, 0);
  if v_auth_date = 0 or v_auth_date < extract(epoch from now())::bigint - 86400 then
    raise exception 'the init data is older than a day';
  end if;

  v_tg := coalesce(((v_pairs ->> 'user')::jsonb ->> 'id')::bigint, 0);
  if v_tg = 0 then
    raise exception 'the init data names no member';
  end if;

  select b.user_id into v_user from public.bot_links b where b.telegram_id = v_tg limit 1;
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'not_linked',
                              'message', 'افتح البوت الأول مرة واحدة، وبعدها افتح التطبيق من نفس الحساب.');
  end if;

  v_token := encode(gen_random_bytes(24), 'hex');
  insert into public.bot_app_sessions (token, user_id, expires_at)
  values (v_token, v_user, now() + interval '30 days');

  select id, member_code, display_name, points, invite_code into v_profile
    from public.profiles where id = v_user;

  return jsonb_build_object(
    'ok', true,
    'token', v_token,
    'me', jsonb_build_object(
      'member_code', v_profile.member_code,
      'name', v_profile.display_name,
      'points', v_profile.points,
      'invite_code', v_profile.invite_code
    )
  );
end;
$fn$;

-- ------------------------------------------------------------- the data
-- Everything the five sections need, in one call, for the member behind a live
-- session token. Read-only: the app never moves points.
create or replace function public.bot_webapp_data(
  p_token text,
  p_contest_start timestamptz default '2026-12-21 00:00:00+02',
  p_contest_end timestamptz default '2026-12-31 00:00:00+02'
)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_user uuid;
  v_me record;
  v_ads jsonb;
  v_top jsonb;
  v_contest jsonb;
begin
  select s.user_id into v_user
    from public.bot_app_sessions s
   where s.token = p_token and s.expires_at > now();
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;

  select id, member_code, display_name, points, invite_code into v_me
    from public.profiles where id = v_user;

  select coalesce(jsonb_agg(jsonb_build_object(
           'id', l.id, 'title', l.title, 'type', l.type::text,
           'ref', l.telegram_ref, 'task', l.required_action,
           'reward', l.reward_points, 'note', l.note,
           'slots_left', greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0)),
           'slots_total', coalesce(l.slots_total, 1),
           'mine', (l.owner_id = v_user),
           'claimed', exists (select 1 from public.claims c
                               where c.listing_id = l.id and c.claimant_id = v_user),
           'owner', p.display_name
         ) order by l.is_pinned desc, l.created_at desc), '[]'::jsonb)
    into v_ads
    from public.listings l
    left join public.profiles p on p.id = l.owner_id
   where l.status = 'active';

  select coalesce(jsonb_agg(jsonb_build_object(
           'place', t.place, 'member_code', p.member_code, 'name', p.display_name,
           'points', t.earned, 'mine', (t.user_id = v_user)) order by t.place), '[]'::jsonb)
    into v_top
    from (select w.user_id, w.earned,
                 row_number() over (order by w.earned desc, w.user_id) as place
            from public.bot_top_members(10) w) t
    join public.profiles p on p.id = t.user_id;

  select coalesce(jsonb_agg(jsonb_build_object(
           'place', k.place, 'member_code', p.member_code, 'name', p.display_name,
           'invites', k.invites, 'mine', (k.uid = v_user)) order by k.place), '[]'::jsonb)
    into v_contest
    from (
      select c.uid, c.invites,
             row_number() over (order by c.invites desc, c.last_at asc, c.uid asc) as place
        from (
          select p.id as uid, count(*)::int as invites,
                 max(coalesce(r.rewarded_at, r.created_at)) as last_at
            from public.referrals r
            join public.profiles p0 on p0.id = r.inviter_id
            join public.profiles p on p.id = coalesce(p0.merged_into, p0.id)
            left join public.profiles ip on ip.id = r.invitee_id
           where r.created_at >= p_contest_start
             and r.created_at < p_contest_end
             and r.rewarded_at is not null
             and r.rewarded_at < p_contest_end
             and not coalesce(p.is_test, false)
             and not (coalesce(lower(regexp_replace(btrim(ip.display_name), '\s+', ' ', 'g')), '') <> ''
                      and lower(regexp_replace(btrim(ip.display_name), '\s+', ' ', 'g'))
                          = lower(regexp_replace(btrim(p.display_name), '\s+', ' ', 'g')))
           group by 1
        ) c
    ) k
    join public.profiles p on p.id = k.uid;

  return jsonb_build_object(
    'ok', true,
    'me', jsonb_build_object(
      'member_code', v_me.member_code,
      'name', v_me.display_name,
      'points', v_me.points,
      'invite_code', v_me.invite_code
    ),
    'ads', v_ads,
    'top', v_top,
    'contest', v_contest,
    'contest_window', jsonb_build_object(
      'start', p_contest_start, 'end', p_contest_end,
      'days_left', greatest(0, ceil(extract(epoch from (p_contest_end - now())) / 86400.0))::int),
    'packs', jsonb_build_array(
      jsonb_build_object('id', 'p10000', 'points', 10000, 'stars', 30),
      jsonb_build_object('id', 'p50000', 'points', 50000, 'stars', 130),
      jsonb_build_object('id', 'p250000', 'points', 250000, 'stars', 600)
    ),
    'at', now()
  );
end;
$fn$;

-- The app talks to these two with the publishable key and nothing else.
do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_auth(text) to anon';
    execute 'grant execute on function public.bot_webapp_data(text, timestamptz, timestamptz) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_auth(text) to authenticated';
    execute 'grant execute on function public.bot_webapp_data(text, timestamptz, timestamptz) to authenticated';
  end if;
end;
$do$;

select count(*) as app_secret_rows from public.bot_app_secret;

-- One round trip instead of two.
--
-- Opening the app used to cost bot_webapp_auth and then bot_webapp_data: two
-- sequential trips to the database, each paying a full round trip on a phone.
-- This wraps both, returns the same payload bot_webapp_data returns plus the
-- session token, and leaves the two smaller functions in place for anything
-- that already calls them.
create or replace function public.bot_webapp_open(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_auth jsonb;
  v_data jsonb;
begin
  v_auth := public.bot_webapp_auth(p_init_data);
  if not coalesce((v_auth->>'ok')::boolean, false) then
    return v_auth;
  end if;
  v_data := public.bot_webapp_data(v_auth->>'token');
  if not coalesce((v_data->>'ok')::boolean, false) then
    return v_data;
  end if;
  return v_data || jsonb_build_object('token', v_auth->>'token');
end;
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_open(text) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_open(text) to authenticated';
  end if;
end;
$do$;

-- ---------------------------------------------------------------- the door
-- Every failure here is recorded and handed back as data, never raised.
--
-- A raise from this function reaches the app as a bare HTTP error, which the
-- page can only show as «حصلت مشكلة». Returning {ok:false, error:'...'} instead
-- lets the page say what is actually wrong, and the log row says why it happened
-- without anyone having to reproduce it on their phone.
--
-- The signature check accepts both readings of Telegram's rule: some clients now
-- send a `signature` field, and the data-check-string is built with it left out
-- in one reading and included in the other. Both are still a cryptographic proof
-- over the whole payload, so either match is accepted.
create table if not exists public.bot_app_auth_log (
  id bigserial primary key,
  at timestamptz not null default now(),
  error text not null,
  tg_id bigint,
  has_signature boolean,
  field_count int,
  init_len int,
  detail text
);
revoke all on public.bot_app_auth_log from public, anon, authenticated;
grant all on public.bot_app_auth_log to postgres;

create or replace function public.bot_webapp_auth(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_secret bytea;
  v_part text;
  v_key text;
  v_val text;
  v_pairs jsonb := '{}'::jsonb;
  v_all jsonb := '{}'::jsonb;
  v_hash text;
  v_sig text;
  v_dcs text;
  v_dcs_sig text;
  v_auth_date bigint;
  v_tg bigint;
  v_user uuid;
  v_token text;
  v_profile record;
  v_fields int := 0;
begin
  select secret into v_secret from public.bot_app_secret where id = 1;
  if v_secret is null then
    return jsonb_build_object('ok', false, 'error', 'no_key',
      'message', 'التطبيق لسه مش متظبط على السيرفر.');
  end if;
  if coalesce(btrim(p_init_data), '') = '' then
    insert into public.bot_app_auth_log (error, init_len)
      values ('no_init_data', coalesce(length(p_init_data), 0));
    return jsonb_build_object('ok', false, 'error', 'no_init_data',
      'message', 'افتح التطبيق من جوه تيليجرام (مفيش بيانات حساب في الصفحة).');
  end if;

  foreach v_part in array string_to_array(p_init_data, '&') loop
    v_key := public.bot_url_decode(split_part(v_part, '=', 1));
    v_val := public.bot_url_decode(substr(v_part, length(split_part(v_part, '=', 1)) + 2));
    continue when coalesce(v_key, '') = '';
    v_fields := v_fields + 1;
    if v_key = 'hash' then
      v_hash := lower(v_val);
    elsif v_key = 'signature' then
      v_sig := v_val;
    else
      v_pairs := v_pairs || jsonb_build_object(v_key, v_val);
      v_all := v_all || jsonb_build_object(v_key, v_val);
    end if;
  end loop;
  if v_sig is not null then
    v_all := v_all || jsonb_build_object('signature', v_sig);
  end if;

  if v_hash is null then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len)
      values ('no_hash', v_sig is not null, v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_hash',
      'message', 'بيانات الحساب ناقصة توقيع.');
  end if;

  select string_agg(k || '=' || (v_pairs ->> k), E'\n' order by k)
    into v_dcs from jsonb_object_keys(v_pairs) as k;
  select string_agg(k || '=' || (v_all ->> k), E'\n' order by k)
    into v_dcs_sig from jsonb_object_keys(v_all) as k;

  if encode(hmac(convert_to(v_dcs, 'UTF8'), v_secret, 'sha256'), 'hex') <> v_hash
     and (v_sig is null
          or encode(hmac(convert_to(v_dcs_sig, 'UTF8'), v_secret, 'sha256'), 'hex') <> v_hash) then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len, detail)
      values ('bad_signature', v_sig is not null, v_fields, length(p_init_data), left(v_dcs, 300));
    return jsonb_build_object('ok', false, 'error', 'bad_signature',
      'message', 'توقيع بيانات الحساب مش مطابق.');
  end if;

  v_auth_date := coalesce((v_pairs ->> 'auth_date')::bigint, 0);
  if v_auth_date = 0 or v_auth_date < extract(epoch from now())::bigint - 86400 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('stale', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'stale',
      'message', 'الجلسة قديمة — اقفل التطبيق وافتحه تاني من البوت.');
  end if;

  v_tg := coalesce(((v_pairs ->> 'user')::jsonb ->> 'id')::bigint, 0);
  if v_tg = 0 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('no_member', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_member',
      'message', 'بيانات الحساب مفيهاش رقم تيليجرام.');
  end if;

  select b.user_id into v_user from public.bot_links b where b.telegram_id = v_tg limit 1;
  if v_user is null then
    insert into public.bot_app_auth_log (error, tg_id, field_count, init_len)
      values ('not_linked', v_tg, v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'not_linked',
      'message', 'افتح البوت الأول مرة واحدة، وبعدها افتح التطبيق من نفس الحساب.');
  end if;

  v_token := encode(gen_random_bytes(24), 'hex');
  insert into public.bot_app_sessions (token, user_id, expires_at)
  values (v_token, v_user, now() + interval '30 days');

  select id, member_code, display_name, points, invite_code into v_profile
    from public.profiles where id = v_user;

  return jsonb_build_object(
    'ok', true,
    'token', v_token,
    'me', jsonb_build_object(
      'member_code', v_profile.member_code,
      'name', v_profile.display_name,
      'points', v_profile.points,
      'invite_code', v_profile.invite_code
    )
  );
end;
$fn$;

-- ------------------------------------------------- the two readings of the key
-- Telegram's docs write the key derivation as HMAC_SHA256(<bot_token>,
-- "WebAppData"), which can be read either way round. The bot token is the same
-- secret in both readings, so accepting both is exactly as strong as accepting
-- one — a forger still needs the token — and it removes a silent, total failure
-- for every member if the reading is the other one. Whichever reading matched is
-- recorded, so the code can settle on one after the first real payload.
alter table public.bot_app_secret add column if not exists secret_alt bytea;

create or replace function public.bot_webapp_secret_set(p_hex text, p_hex_alt text default null)
returns boolean
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
begin
  if p_hex is null or length(btrim(p_hex)) < 64 then
    raise exception 'a sha256 key in hex is required';
  end if;
  insert into public.bot_app_secret (id, secret, secret_alt, updated_at)
  values (1, decode(btrim(p_hex), 'hex'),
          case when p_hex_alt is null or length(btrim(p_hex_alt)) < 64 then null
               else decode(btrim(p_hex_alt), 'hex') end,
          now())
  on conflict (id) do update set secret = excluded.secret,
                                 secret_alt = excluded.secret_alt,
                                 updated_at = now();
  return true;
end;
$fn$;
revoke all on function public.bot_webapp_secret_set(text, text) from public, anon, authenticated;

create or replace function public.bot_webapp_auth(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_secret bytea;
  v_alt bytea;
  v_part text;
  v_key text;
  v_val text;
  v_pairs jsonb := '{}'::jsonb;
  v_all jsonb := '{}'::jsonb;
  v_hash text;
  v_sig text;
  v_dcs text;
  v_dcs_sig text;
  v_auth_date bigint;
  v_tg bigint;
  v_user uuid;
  v_token text;
  v_profile record;
  v_fields int := 0;
  v_matched text := null;
begin
  select secret, secret_alt into v_secret, v_alt from public.bot_app_secret where id = 1;
  if v_secret is null then
    return jsonb_build_object('ok', false, 'error', 'no_key',
      'message', 'التطبيق لسه مش متظبط على السيرفر.');
  end if;
  if coalesce(btrim(p_init_data), '') = '' then
    insert into public.bot_app_auth_log (error, init_len)
      values ('no_init_data', coalesce(length(p_init_data), 0));
    return jsonb_build_object('ok', false, 'error', 'no_init_data',
      'message', 'افتح التطبيق من جوه تيليجرام (مفيش بيانات حساب في الصفحة).');
  end if;

  foreach v_part in array string_to_array(p_init_data, '&') loop
    v_key := public.bot_url_decode(split_part(v_part, '=', 1));
    v_val := public.bot_url_decode(substr(v_part, length(split_part(v_part, '=', 1)) + 2));
    continue when coalesce(v_key, '') = '';
    v_fields := v_fields + 1;
    if v_key = 'hash' then
      v_hash := lower(v_val);
    elsif v_key = 'signature' then
      v_sig := v_val;
      v_all := v_all || jsonb_build_object('signature', v_val);
    else
      v_pairs := v_pairs || jsonb_build_object(v_key, v_val);
      v_all := v_all || jsonb_build_object(v_key, v_val);
    end if;
  end loop;

  if v_hash is null then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len)
      values ('no_hash', v_sig is not null, v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_hash',
      'message', 'بيانات الحساب ناقصة توقيع.');
  end if;

  select string_agg(k || '=' || (v_pairs ->> k), E'\n' order by k)
    into v_dcs from jsonb_object_keys(v_pairs) as k;
  select string_agg(k || '=' || (v_all ->> k), E'\n' order by k)
    into v_dcs_sig from jsonb_object_keys(v_all) as k;

  if encode(hmac(convert_to(v_dcs, 'UTF8'), v_secret, 'sha256'), 'hex') = v_hash then
    v_matched := 'key1_plain';
  elsif v_sig is not null
        and encode(hmac(convert_to(v_dcs_sig, 'UTF8'), v_secret, 'sha256'), 'hex') = v_hash then
    v_matched := 'key1_signed';
  elsif v_alt is not null
        and encode(hmac(convert_to(v_dcs, 'UTF8'), v_alt, 'sha256'), 'hex') = v_hash then
    v_matched := 'key2_plain';
  elsif v_alt is not null and v_sig is not null
        and encode(hmac(convert_to(v_dcs_sig, 'UTF8'), v_alt, 'sha256'), 'hex') = v_hash then
    v_matched := 'key2_signed';
  end if;

  if v_matched is null then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len, detail)
      values ('bad_signature', v_sig is not null, v_fields, length(p_init_data),
              v_dcs || E'\n--- hash=' || v_hash);
    return jsonb_build_object('ok', false, 'error', 'bad_signature',
      'message', 'توقيع بيانات الحساب مش مطابق.');
  end if;
  if v_matched <> 'key1_plain' then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len, detail)
      values ('ok_' || v_matched, v_sig is not null, v_fields, length(p_init_data), null);
  end if;

  v_auth_date := coalesce((v_pairs ->> 'auth_date')::bigint, 0);
  if v_auth_date = 0 or v_auth_date < extract(epoch from now())::bigint - 86400 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('stale', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'stale',
      'message', 'الجلسة قديمة — اقفل التطبيق وافتحه تاني من البوت.');
  end if;

  v_tg := coalesce(((v_pairs ->> 'user')::jsonb ->> 'id')::bigint, 0);
  if v_tg = 0 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('no_member', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_member',
      'message', 'بيانات الحساب مفيهاش رقم تيليجرام.');
  end if;

  select b.user_id into v_user from public.bot_links b where b.telegram_id = v_tg limit 1;
  if v_user is null then
    insert into public.bot_app_auth_log (error, tg_id, field_count, init_len)
      values ('not_linked', v_tg, v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'not_linked',
      'message', 'افتح البوت الأول مرة واحدة، وبعدها افتح التطبيق من نفس الحساب.');
  end if;

  v_token := encode(gen_random_bytes(24), 'hex');
  insert into public.bot_app_sessions (token, user_id, expires_at)
  values (v_token, v_user, now() + interval '30 days');

  select id, member_code, display_name, points, invite_code into v_profile
    from public.profiles where id = v_user;

  return jsonb_build_object(
    'ok', true,
    'token', v_token,
    'me', jsonb_build_object(
      'member_code', v_profile.member_code,
      'name', v_profile.display_name,
      'points', v_profile.points,
      'invite_code', v_profile.invite_code
    )
  );
end;
$fn$;

-- ------------------------------------------------------- the door, settled
-- A real payload from Telegram settled it: the data-check-string is every
-- received field except `hash` - `signature` included. The first version left
-- `signature` out, so every genuine payload failed while the repo's own tests,
-- signing with the same rule they checked with, passed. There is one key and one
-- rule now; the second key reading was only a hedge while the cause was unknown.
alter table public.bot_app_secret drop column if exists secret_alt;

create or replace function public.bot_webapp_secret_set(p_hex text)
returns boolean
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
begin
  if p_hex is null or length(btrim(p_hex)) < 64 then
    raise exception 'a sha256 key in hex is required';
  end if;
  insert into public.bot_app_secret (id, secret, updated_at)
  values (1, decode(btrim(p_hex), 'hex'), now())
  on conflict (id) do update set secret = excluded.secret, updated_at = now();
  return true;
end;
$fn$;
revoke all on function public.bot_webapp_secret_set(text) from public, anon, authenticated;

create or replace function public.bot_webapp_auth(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_secret bytea;
  v_part text;
  v_key text;
  v_val text;
  v_pairs jsonb := '{}'::jsonb;
  v_hash text;
  v_dcs text;
  v_auth_date bigint;
  v_tg bigint;
  v_user uuid;
  v_token text;
  v_profile record;
  v_fields int := 0;
begin
  select secret into v_secret from public.bot_app_secret where id = 1;
  if v_secret is null then
    return jsonb_build_object('ok', false, 'error', 'no_key',
      'message', 'التطبيق لسه مش متظبط على السيرفر.');
  end if;
  if coalesce(btrim(p_init_data), '') = '' then
    insert into public.bot_app_auth_log (error, init_len)
      values ('no_init_data', coalesce(length(p_init_data), 0));
    return jsonb_build_object('ok', false, 'error', 'no_init_data',
      'message', 'افتح التطبيق من جوه تيليجرام (مفيش بيانات حساب في الصفحة).');
  end if;

  foreach v_part in array string_to_array(p_init_data, '&') loop
    v_key := public.bot_url_decode(split_part(v_part, '=', 1));
    v_val := public.bot_url_decode(substr(v_part, length(split_part(v_part, '=', 1)) + 2));
    continue when coalesce(v_key, '') = '';
    v_fields := v_fields + 1;
    if v_key = 'hash' then
      v_hash := lower(v_val);
    else
      v_pairs := v_pairs || jsonb_build_object(v_key, v_val);
    end if;
  end loop;

  if v_hash is null then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('no_hash', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_hash',
      'message', 'بيانات الحساب ناقصة توقيع.');
  end if;

  select string_agg(k || '=' || (v_pairs ->> k), E'\n' order by k)
    into v_dcs from jsonb_object_keys(v_pairs) as k;

  if encode(hmac(convert_to(v_dcs, 'UTF8'), v_secret, 'sha256'), 'hex') <> v_hash then
    insert into public.bot_app_auth_log (error, has_signature, field_count, init_len, detail)
      values ('bad_signature', (v_pairs ? 'signature'), v_fields, length(p_init_data),
              v_dcs || E'\n--- hash=' || v_hash);
    return jsonb_build_object('ok', false, 'error', 'bad_signature',
      'message', 'توقيع بيانات الحساب مش مطابق.');
  end if;

  v_auth_date := coalesce((v_pairs ->> 'auth_date')::bigint, 0);
  if v_auth_date = 0 or v_auth_date < extract(epoch from now())::bigint - 86400 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('stale', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'stale',
      'message', 'الجلسة قديمة — اقفل التطبيق وافتحه تاني من البوت.');
  end if;

  v_tg := coalesce(((v_pairs ->> 'user')::jsonb ->> 'id')::bigint, 0);
  if v_tg = 0 then
    insert into public.bot_app_auth_log (error, field_count, init_len)
      values ('no_member', v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'no_member',
      'message', 'بيانات الحساب مفيهاش رقم تيليجرام.');
  end if;

  select b.user_id into v_user from public.bot_links b where b.telegram_id = v_tg limit 1;
  if v_user is null then
    insert into public.bot_app_auth_log (error, tg_id, field_count, init_len)
      values ('not_linked', v_tg, v_fields, length(p_init_data));
    return jsonb_build_object('ok', false, 'error', 'not_linked',
      'message', 'افتح البوت الأول مرة واحدة، وبعدها افتح التطبيق من نفس الحساب.');
  end if;

  v_token := encode(gen_random_bytes(24), 'hex');
  insert into public.bot_app_sessions (token, user_id, expires_at)
  values (v_token, v_user, now() + interval '30 days');

  select id, member_code, display_name, points, invite_code into v_profile
    from public.profiles where id = v_user;

  return jsonb_build_object(
    'ok', true,
    'token', v_token,
    'me', jsonb_build_object(
      'member_code', v_profile.member_code,
      'name', v_profile.display_name,
      'points', v_profile.points,
      'invite_code', v_profile.invite_code
    )
  );
end;
$fn$;

-- The two-argument setter was the hedge from when the key reading was unknown.
-- A default argument made `bot_webapp_secret_set('...')` ambiguous, so it goes.
drop function if exists public.bot_webapp_secret_set(text, text);
