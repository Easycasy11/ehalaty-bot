-- «مهام النهاردة» (three ads fixed for the Cairo day) and the daily login bonus.
--
-- Both are once per account per Cairo day, and both are idempotent by
-- construction: the primary-key row is the guard, so a second tap, a second
-- worker or a retried update can never pick twice or pay twice.
--
-- Every table is bot_ prefixed and the website is not touched: the only shared
-- object is points_ledger, through bot_add_points (sql/bot_extras.sql).

-- ------------------------------------------------------------ the day's three
-- One row per member per day, written the first time the member opens the
-- screen, so a new ad arriving at noon cannot push today's third card out.
create table if not exists public.bot_daily_picks (
  user_id uuid not null references public.profiles(id) on delete cascade,
  pick_date date not null,
  listing_ids uuid[] not null default '{}',
  created_at timestamptz not null default now(),
  primary key (user_id, pick_date)
);

-- --------------------------------------------------------- the daily login bonus
create table if not exists public.bot_daily_bonus (
  user_id uuid not null references public.profiles(id) on delete cascade,
  bonus_date date not null,
  points integer not null,
  created_at timestamptz not null default now(),
  primary key (user_id, bonus_date)
);

-- One row per member who already had the "you can spend your points" message.
create table if not exists public.bot_first_task_notice (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  claim_id uuid,
  sent_at timestamptz not null default now()
);

-- Claims the one message: true the first time, false every time after. The
-- insert is the guard, so the owner's approval, the auto-approval sweep and the
-- website can never send it twice.
create or replace function public.bot_first_task_take(p_user uuid, p_claim uuid default null)
returns boolean
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_rows integer;
begin
  if p_user is null then
    return false;
  end if;
  insert into public.bot_first_task_notice (user_id, claim_id)
  values (p_user, p_claim)
  on conflict (user_id) do nothing;
  get diagnostics v_rows = row_count;
  return v_rows > 0;
end;
$fn$;

-- The 30 points of the first visit of the day. Returns the new balance when it
-- paid, and null when today was already paid, so the bot says nothing then.
-- The ledger reason is fixed and the weekly contest filters on it, which is why
-- it must stay exactly 'daily login bonus'.
create or replace function public.bot_daily_bonus(p_user uuid, p_day date, p_points integer default 30)
returns integer
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_amount integer := greatest(1, coalesce(p_points, 30));
  v_rows integer;
begin
  if p_user is null or p_day is null then
    return null;
  end if;
  insert into public.bot_daily_bonus (user_id, bonus_date, points)
  values (p_user, p_day, v_amount)
  on conflict (user_id, bonus_date) do nothing;
  get diagnostics v_rows = row_count;
  if v_rows = 0 then
    return null;
  end if;
  return public.bot_add_points(p_user, v_amount, 'daily login bonus', 'daily');
end;
$fn$;

-- The day's three ads: the ones this member can still do, in an order that is
-- fixed for the whole day. The md5 seed is the member and the day, so the same
-- member gets the same three all day without the bot storing anything first;
-- the bot stores the result anyway (bot_daily_picks) so the cards stay put even
-- when ads fill up or new ones arrive.
create or replace function public.bot_today_candidates(p_user uuid, p_day date, p_limit integer default 3)
returns setof uuid
language sql
security definer
set search_path to 'public'
as $fn$
  select l.id
    from public.listings l
   where l.status = 'active'
     and coalesce(l.slots_taken, 0) < coalesce(l.slots_total, 1)
     and coalesce(l.held_points, 0) >= coalesce(l.reward_points, 0)
     and l.owner_id <> p_user
     and not exists (select 1 from public.claims c
                      where c.listing_id = l.id and c.claimant_id = p_user)
   order by md5(l.id::text || ':' || p_day::text || ':' || p_user::text)
   limit greatest(1, least(coalesce(p_limit, 3), 10));
$fn$;

-- Members whose claim was approved and who never got the "you can spend your
-- points now" message. The website approves claims without telling the bot, so
-- the sweep asks this instead of trusting the bot's own approval path.
create or replace function public.bot_first_task_pending(p_limit integer default 50)
returns table (user_id uuid, claim_id uuid)
language sql
security definer
set search_path to 'public'
as $fn$
  select distinct on (c.claimant_id) c.claimant_id as user_id, c.id as claim_id
    from public.claims c
   where c.status = 'confirmed'
     and not exists (select 1 from public.bot_first_task_notice n
                      where n.user_id = c.claimant_id)
   order by c.claimant_id, c.reviewed_at nulls last
   limit greatest(1, least(coalesce(p_limit, 50), 200));
$fn$;

-- Members who already had a claim approved before this feature existed are
-- marked as told, so the first deploy never mass-messages the whole membership.
-- The cutoff is fixed on purpose: a later migrate run must not swallow an
-- approval that happened after it.
insert into public.bot_first_task_notice (user_id, claim_id, sent_at)
select s.claimant_id, s.id, now()
  from (select distinct on (c.claimant_id) c.claimant_id, c.id
          from public.claims c
         where c.status = 'confirmed'
           and c.reviewed_at is not null
           and c.reviewed_at < '2026-12-27 13:00:00+02'
         order by c.claimant_id, c.reviewed_at desc) s
on conflict (user_id) do nothing;

select count(*) as daily_bonus_rows from public.bot_daily_bonus;
