-- Free extras for the bot: caches for the daily tools, personal reminders, the
-- weekly points contest and group protection. Everything here is idempotent, so
-- it is safe to run on every deploy (see .github/workflows/migrate.yml).
--
-- The website is not touched: every table below is `bot_` prefixed, and the only
-- shared objects are app_settings rows (inserted only when missing) and two
-- functions that move points through the same points_ledger as the site.

-- ------------------------------------------------------------------ key/value
-- Caches that must survive a restart (today's verse and dollar rate) and the
-- one-off markers that make the weekly contest pay at most once per week.
create table if not exists public.bot_kv (
  key text primary key,
  value jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

-- ------------------------------------------------------------------ reminders
create table if not exists public.bot_reminders (
  id bigserial primary key,
  telegram_id bigint not null,
  text text not null,
  due_at timestamptz not null,
  sent_at timestamptz,
  created_at timestamptz not null default now()
);
create index if not exists bot_reminders_due_idx
  on public.bot_reminders (due_at) where sent_at is null;
create index if not exists bot_reminders_owner_idx
  on public.bot_reminders (telegram_id, created_at desc);

-- ------------------------------------------------------------- group settings
-- One row per group that has protection turned on. No row means the bot stays
-- silent in that group, which is the behaviour the bot had before.
create table if not exists public.bot_group_settings (
  chat_id bigint primary key,
  title text,
  antilink boolean not null default true,
  welcome boolean not null default true,
  welcome_text text,
  updated_at timestamptz not null default now()
);

-- ------------------------------------------------------------------- settings
-- Only inserted when the key is missing, so a value Mohamed changed by hand stays.
insert into public.app_settings (key, value) values ('contest_enabled', 1) on conflict (key) do nothing;
insert into public.app_settings (key, value) values ('contest_bonus_1', 200) on conflict (key) do nothing;
insert into public.app_settings (key, value) values ('contest_bonus_2', 100) on conflict (key) do nothing;
insert into public.app_settings (key, value) values ('contest_bonus_3', 50) on conflict (key) do nothing;
-- 0 = Monday ... 6 = Sunday (Python's weekday()). Friday by default.
insert into public.app_settings (key, value) values ('contest_weekday', 4) on conflict (key) do nothing;
insert into public.app_settings (key, value) values ('reminders_enabled', 1) on conflict (key) do nothing;

-- ------------------------------------------------------------- points helper
-- One place that moves points for the bot's own features, so the balance and the
-- ledger always move together. The ledger insert is best effort: if the site's
-- ledger ever rejects a kind, the balance still moves and the reason is logged.
create or replace function public.bot_add_points(p_user uuid, p_amount integer, p_reason text, p_kind text)
returns integer
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_points integer;
begin
  if coalesce(p_amount, 0) = 0 then
    select points into v_points from public.profiles where id = p_user;
    return coalesce(v_points, 0);
  end if;
  update public.profiles set points = points + p_amount, updated_at = now()
   where id = p_user
   returning points into v_points;
  if v_points is null then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;
  begin
    insert into public.points_ledger (user_id, delta, reason, kind)
    values (p_user, p_amount, coalesce(p_reason, 'bot'), coalesce(p_kind, 'bot'));
  exception when others then
    raise warning 'bot_add_points: ledger row skipped (%): %', p_reason, sqlerrm;
  end;
  return v_points;
end;
$fn$;

-- --------------------------------------------------------------- weekly award
-- Pays one place of one contest week at most once, ever. The marker row is the
-- guard: a second call for the same week and place finds the key and pays nothing.
create or replace function public.bot_award_week(p_week text, p_place integer, p_user uuid, p_amount integer)
returns boolean
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_key text := 'contest:' || p_week || ':' || p_place;
  v_rows integer;
begin
  if p_user is null or coalesce(p_amount, 0) <= 0 then
    return false;
  end if;
  insert into public.bot_kv (key, value)
  values (v_key, jsonb_build_object('user', p_user, 'amount', p_amount, 'at', now()))
  on conflict (key) do nothing;
  get diagnostics v_rows = row_count;
  if v_rows = 0 then
    return false;
  end if;
  perform public.bot_add_points(p_user, p_amount, 'weekly contest place ' || p_place, 'contest');
  return true;
end;
$fn$;

-- ------------------------------------------------------------ contest ranking
-- Points earned during the week, from the site's own ledger. Created only when the
-- ledger has a timestamp to filter on; otherwise the bot falls back to total points.
-- Two things are left out of the ranking, and both stay out of it on purpose:
--   * the owner's own account (member code 1025), whose 10,000,000 admin grant
--     would otherwise win place one every week. It keeps its points and simply
--     never takes a place;
--   * the daily login bonus ('daily login bonus' in the ledger), which is a
--     visit, not work, so it must never move the weekly ranking.
do $do$
declare
  v_has boolean;
begin
  select exists (
    select 1 from information_schema.columns
     where table_schema = 'public' and table_name = 'points_ledger' and column_name = 'created_at'
  ) into v_has;
  if v_has then
    execute $sql$
      create or replace function public.bot_week_earners(p_start timestamptz, p_end timestamptz, p_limit integer default 3)
      returns table (user_id uuid, earned bigint)
      language sql
      security definer
      set search_path to 'public'
      as $fn$
        select l.user_id, sum(l.delta)::bigint as earned
          from public.points_ledger l
         where l.delta > 0 and l.created_at >= p_start and l.created_at < p_end
           and not exists (select 1 from public.profiles p
                            where p.id = l.user_id and p.member_code = 1025)
           and coalesce(l.reason, '') <> 'daily login bonus'
         group by l.user_id
         order by earned desc, l.user_id
         limit greatest(1, least(coalesce(p_limit, 3), 50));
      $fn$;
    $sql$;
  else
    raise warning 'points_ledger.created_at is missing: the weekly contest will rank by total points';
  end if;
end;
$do$;

create or replace function public.bot_top_members(p_limit integer default 3)
returns table (user_id uuid, earned bigint)
language sql
security definer
set search_path to 'public'
as $fn$
  select p.id as user_id, p.points::bigint as earned
    from public.profiles p
   where coalesce(p.is_banned, false) = false
   order by p.points desc, p.id
   limit greatest(1, least(coalesce(p_limit, 3), 50));
$fn$;

select key, value from public.app_settings
 where key like 'contest%' or key = 'reminders_enabled'
 order by key;
