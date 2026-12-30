-- Round three of the app: owner statistics, the daily bonus from the app, and
-- suggested ads. Everything here reads the same tables the bot writes, and the
-- daily bonus calls the bot's own bot_daily_bonus(), so the two can never pay
-- twice: the row (member, Cairo day) is the single lock.

-- Who opened an ad. One row per member per ad, so "opened" counts people, not
-- taps; the owner's own opens are never recorded.
create table if not exists public.bot_listing_opens (
  listing_id uuid not null references public.listings(id) on delete cascade,
  user_id uuid not null references public.profiles(id) on delete cascade,
  opened_at timestamptz not null default now(),
  primary key (listing_id, user_id)
);
alter table public.bot_listing_opens enable row level security;
revoke all on public.bot_listing_opens from public, anon, authenticated;

create or replace function public.bot_webapp_ad_open(p_token text, p_listing uuid)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_owner uuid;
  v_status text;
  v_counted boolean := false;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select owner_id, status::text into v_owner, v_status
    from public.listings where id = p_listing;
  if v_owner is null then return jsonb_build_object('ok', false, 'error', 'not_found'); end if;
  if v_owner = v_user then return jsonb_build_object('ok', true, 'counted', false); end if;
  if v_status <> 'active' then return jsonb_build_object('ok', true, 'counted', false); end if;
  -- counted says whether this tap added a new member to the ad's number, so a
  -- second tap from the same member answers false and the owner's figure never
  -- moves twice for one person.
  with ins as (
    insert into public.bot_listing_opens (listing_id, user_id)
    values (p_listing, v_user)
    on conflict (listing_id, user_id) do nothing
    returning 1
  )
  select exists (select 1 from ins) into v_counted;
  return jsonb_build_object('ok', true, 'counted', v_counted);
end;
$fn$;

-- What the owner sees: how many members opened each ad, how many finished it,
-- and the completion rate. Only the owner's own ads are returned.
create or replace function public.bot_webapp_ad_stats(p_token text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_out jsonb;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', l.id,
           'title', l.title,
           'status', l.status::text,
           'opens', coalesce(o.n, 0),
           'done', coalesce(c.done, 0),
           'waiting', coalesce(c.waiting, 0),
           'rejected', coalesce(c.rejected, 0),
           'rate', case when coalesce(o.n, 0) > 0
                        then round((coalesce(c.done, 0)::numeric * 100) / o.n, 0)::int
                        else 0 end,
           'slots_left', greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0)),
           'slots_total', coalesce(l.slots_total, 1),
           'reward', l.reward_points,
           'created_at', l.created_at) order by l.created_at desc), '[]'::jsonb)
    into v_out
    from public.listings l
    left join (select listing_id, count(*)::int as n from public.bot_listing_opens group by 1) o
           on o.listing_id = l.id
    left join (select listing_id,
                      count(*) filter (where status = 'confirmed')::int as done,
                      count(*) filter (where status = 'pending_review')::int as waiting,
                      count(*) filter (where status = 'rejected')::int as rejected
                 from public.claims group by 1) c
           on c.listing_id = l.id
   where l.owner_id = v_user;
  return jsonb_build_object('ok', true, 'ads', v_out);
end;
$fn$;

-- The daily login bonus, from the app. bot_daily_bonus() is the lock: the
-- (member, Cairo day) row. Whichever comes first — the bot's first message of
-- the day or a tap in the app — pays, and the other one gets nothing.
create or replace function public.bot_webapp_daily(p_token text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_day date := (now() at time zone 'Africa/Cairo')::date;
  v_points integer := 30;
  v_taken boolean;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select exists (select 1 from public.bot_daily_bonus
                  where user_id = v_user and bonus_date = v_day) into v_taken;
  return jsonb_build_object('ok', true, 'amount', v_points, 'taken', v_taken,
                            'day', v_day);
end;
$fn$;

create or replace function public.bot_webapp_take_daily(p_token text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_day date := (now() at time zone 'Africa/Cairo')::date;
  v_points integer := 30;
  v_balance integer;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  v_balance := public.bot_daily_bonus(v_user, v_day, v_points);
  if v_balance is null then
    select coalesce(points, 0) into v_balance from public.profiles where id = v_user;
    return jsonb_build_object('ok', true, 'paid', false, 'points', v_balance);
  end if;
  return jsonb_build_object('ok', true, 'paid', true, 'amount', v_points, 'points', v_balance);
end;
$fn$;

-- «إعلانات مقترحة ليك»: the ads this member is most likely to finish. Scored on
-- what they already do (the type and the owners of their finished tasks), on the
-- reward, and on freshness. Own, already-claimed and full ads never appear.
create or replace function public.bot_webapp_suggest(p_token text, p_limit integer default 3)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_out jsonb;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', s.id, 'title', s.title, 'type', s.type,
           'reward', s.reward_points, 'ref', s.telegram_ref, 'task', s.required_action,
           'slots_left', s.slots_left, 'slots_total', s.slots_total,
           'owner', s.owner_name, 'score', s.score) order by s.score desc, s.created_at desc), '[]'::jsonb)
    into v_out
    from (select * from (
      select l.id, l.title, l.type::text as type, l.reward_points, l.telegram_ref,
             l.required_action, l.created_at, p.display_name as owner_name,
             greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0)) as slots_left,
             coalesce(l.slots_total, 1) as slots_total,
             (least(l.reward_points, 20000) / 100.0)
             + case when exists (select 1 from public.claims c
                                  where c.claimant_id = v_user and c.status = 'confirmed'
                                    and c.listing_id in (select id from public.listings l2
                                                          where l2.type = l.type))
                    then 40 else 0 end
             + case when exists (select 1 from public.claims c
                                  join public.listings l3 on l3.id = c.listing_id
                                 where c.claimant_id = v_user and c.status = 'confirmed'
                                   and l3.owner_id = l.owner_id)
                    then 30 else 0 end
             + case when l.created_at > now() - interval '3 days' then 15 else 0 end
             - case when coalesce(l.slots_total, 1) > 1
                     and greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0))
                         < coalesce(l.slots_total, 1) / 10.0
                    then 10 else 0 end as score
        from public.listings l
        left join public.profiles p on p.id = l.owner_id
       where l.status = 'active'
         and l.owner_id <> v_user
         and coalesce(l.slots_taken, 0) < coalesce(l.slots_total, 1)
         and coalesce(l.held_points, 0) >= coalesce(l.reward_points, 0)
         and not exists (select 1 from public.claims c
                          where c.listing_id = l.id and c.claimant_id = v_user)
    ) s
   where s.score > 0
   order by s.score desc, s.created_at desc
   limit greatest(1, least(coalesce(p_limit, 3), 10))) s;
  return jsonb_build_object('ok', true, 'ads', v_out);
end;
$fn$;

-- One alert per ad when its places are about to run out, so the owner can top
-- the reward up before the ad stalls.
create table if not exists public.bot_slot_alert (
  listing_id uuid primary key references public.listings(id) on delete cascade,
  slots_left integer not null,
  sent_at timestamptz not null default now()
);
alter table public.bot_slot_alert enable row level security;
revoke all on public.bot_slot_alert from public, anon, authenticated;

create or replace function public.bot_slot_alerts_due(p_limit integer default 100)
returns table (listing_id uuid, owner_id uuid, title text, slots_left integer, slots_total integer, reward integer)
language sql security definer set search_path to 'public'
as $fn$
  select l.id, l.owner_id, l.title,
         greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0)) as slots_left,
         coalesce(l.slots_total, 1) as slots_total,
         l.reward_points
    from public.listings l
    left join public.bot_slot_alert a on a.listing_id = l.id
    join public.profiles p on p.id = l.owner_id
   where l.status = 'active'
     and not coalesce(l.is_permanent, false)
     and coalesce(l.slots_total, 1) > 1
     and greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0)) > 0
     and greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0))
         <= greatest(1, floor(coalesce(l.slots_total, 1) * 0.1))
     and (a.sent_at is null or a.sent_at < now() - interval '3 days')
     and not coalesce(p.is_test, false)
   order by greatest(0, coalesce(l.slots_total, 1) - coalesce(l.slots_taken, 0))
   limit greatest(1, p_limit);
$fn$;

create or replace function public.bot_slot_alert_mark(p_listing uuid, p_left integer)
returns void
language sql security definer set search_path to 'public'
as $fn$
  insert into public.bot_slot_alert (listing_id, slots_left)
  values (p_listing, p_left)
  on conflict (listing_id) do update set slots_left = excluded.slots_left, sent_at = now();
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_ad_open(text, uuid) to anon';
    execute 'grant execute on function public.bot_webapp_ad_stats(text) to anon';
    execute 'grant execute on function public.bot_webapp_daily(text) to anon';
    execute 'grant execute on function public.bot_webapp_take_daily(text) to anon';
    execute 'grant execute on function public.bot_webapp_suggest(text, integer) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_ad_open(text, uuid) to authenticated';
    execute 'grant execute on function public.bot_webapp_ad_stats(text) to authenticated';
    execute 'grant execute on function public.bot_webapp_daily(text) to authenticated';
    execute 'grant execute on function public.bot_webapp_take_daily(text) to authenticated';
    execute 'grant execute on function public.bot_webapp_suggest(text, integer) to authenticated';
  end if;
end;
$do$;
