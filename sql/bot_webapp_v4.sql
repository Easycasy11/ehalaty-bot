-- Round four of the app: levels, the member's own numbers, and the «عندي مشكلة»
-- ticket. Everything reads the tables the bot already writes, and the ticket is
-- the same queue an admin reads in the bot, so the app never invents a second
-- source of truth.

-- A member's level comes from what they actually finished: confirmed claims.
-- Nothing is bought, granted or guessed. The thresholds live in one row of
-- app_settings so they can be changed without a deploy.
insert into public.app_settings (key, text_value)
values ('levels', '{"silver":10,"gold":50}')
on conflict (key) do update set text_value = coalesce(public.app_settings.text_value, excluded.text_value);

create or replace function public.bot_member_level(p_tasks integer)
returns text
language sql stable
as $fn$
  with s as (select coalesce((select text_value::jsonb from public.app_settings where key = 'levels'),
                             '{"silver":10,"gold":50}'::jsonb) as v)
  select case
           when coalesce(p_tasks, 0) >= coalesce((v->>'gold')::int, 50) then 'gold'
           when coalesce(p_tasks, 0) >= coalesce((v->>'silver')::int, 10) then 'silver'
           else 'bronze'
         end
    from s;
$fn$;

-- The member's own numbers: what they finished, what it earned them, who they
-- brought in, and where they stand. One call, so «إحصائياتي» is one round trip.
create or replace function public.bot_webapp_me(p_token text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_week timestamptz := now() - interval '7 days';
  v_tasks int := 0;
  v_tasks_week int := 0;
  v_points int := 0;
  v_ref_confirmed int := 0;
  v_ref_pending int := 0;
  v_rank_top int;
  v_rank_actives int;
  v_level text;
  v_next int;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;

  select count(*) filter (where status = 'confirmed')::int,
         count(*) filter (where status = 'confirmed' and reviewed_at >= v_week)::int,
         coalesce(sum(reward_points) filter (where status = 'confirmed'), 0)::int
    into v_tasks, v_tasks_week, v_points
    from public.claims where claimant_id = v_user;

  select count(*) filter (where r.rewarded_at is not null)::int,
         count(*) filter (where r.rewarded_at is null)::int
    into v_ref_confirmed, v_ref_pending
    from public.referrals r
   where r.inviter_id = v_user;

  v_level := public.bot_member_level(v_tasks);

  -- Where they stand today, by the same two boards the app shows.
  select count(*)::int + 1 into v_rank_top
    from public.profiles p
   where not coalesce(p.is_test, false)
     and coalesce(p.points, 0) > coalesce((select points from public.profiles where id = v_user), 0);

  select count(*)::int + 1 into v_rank_actives
    from (select c.claimant_id, sum(l.reward_points)::bigint as pts
            from public.claims c join public.listings l on l.id = c.listing_id
           where c.status = 'confirmed' and c.reviewed_at >= v_week
           group by 1) t
   where t.pts > coalesce((select sum(l.reward_points)::bigint
                             from public.claims c join public.listings l on l.id = c.listing_id
                            where c.claimant_id = v_user and c.status = 'confirmed'
                              and c.reviewed_at >= v_week), 0);

  v_next := case v_level
              when 'bronze' then coalesce((select (text_value::jsonb->>'silver')::int from public.app_settings
                                            where key = 'levels'), 10)
              when 'silver' then coalesce((select (text_value::jsonb->>'gold')::int from public.app_settings
                                            where key = 'levels'), 50)
              else null end;

  return jsonb_build_object(
    'ok', true,
    'level', v_level,
    'tasks', v_tasks,
    'tasks_week', v_tasks_week,
    'points_from_tasks', v_points,
    'referrals_confirmed', v_ref_confirmed,
    'referrals_pending', v_ref_pending,
    'rank_top', v_rank_top,
    'rank_actives', v_rank_actives,
    'next_level_at', v_next,
    'to_next', case when v_next is null then 0 else greatest(0, v_next - v_tasks) end);
end;
$fn$;

-- «عندي مشكلة»: a ticket that reaches the bot's administrator, so a member never
-- has to find a private message. Three open tickets per member at a time is the
-- cap; a fourth answers with a clear error instead of piling up.
create table if not exists public.bot_webapp_ticket (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles(id) on delete cascade,
  kind text not null default 'other',
  body text not null,
  created_at timestamptz not null default now(),
  notified_at timestamptz,
  closed_at timestamptz
);
create index if not exists bot_webapp_ticket_open on public.bot_webapp_ticket (created_at)
  where closed_at is null;
alter table public.bot_webapp_ticket enable row level security;
revoke all on public.bot_webapp_ticket from public, anon, authenticated;

create or replace function public.bot_webapp_ticket(p_token text, p_kind text, p_body text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_open int;
  v_kind text := lower(coalesce(nullif(btrim(p_kind), ''), 'other'));
  v_body text := btrim(coalesce(p_body, ''));
  v_id uuid;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  if v_kind not in ('ad', 'points', 'proof', 'app', 'other') then v_kind := 'other'; end if;
  if length(v_body) < 5 then return jsonb_build_object('ok', false, 'error', 'too_short'); end if;
  if length(v_body) > 1200 then v_body := left(v_body, 1200); end if;

  select count(*)::int into v_open
    from public.bot_webapp_ticket
   where user_id = v_user and closed_at is null and created_at > now() - interval '7 days';
  if v_open >= 3 then return jsonb_build_object('ok', false, 'error', 'too_many'); end if;

  insert into public.bot_webapp_ticket (user_id, kind, body)
  values (v_user, v_kind, v_body)
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end;
$fn$;

-- The bot's own sweep reads the queue: one line per member with the number of
-- tickets waiting, so the administrator hears about it once, not once per ticket.
create or replace function public.bot_tickets_due(p_limit integer default 20)
returns table (user_id uuid, member_code integer, display_name text, open_count integer,
               newest text, kinds text)
language sql security definer set search_path to 'public'
as $fn$
  select t.user_id, p.member_code, p.display_name,
         count(*)::int as open_count,
         max(t.body) as newest,
         string_agg(distinct t.kind, ',') as kinds
    from public.bot_webapp_ticket t
    join public.profiles p on p.id = t.user_id
   where t.closed_at is null and t.notified_at is null
   group by 1, 2, 3
   order by min(t.created_at)
   limit greatest(1, p_limit);
$fn$;

create or replace function public.bot_ticket_mark(p_user uuid)
returns void
language sql security definer set search_path to 'public'
as $fn$
  update public.bot_webapp_ticket
     set notified_at = now()
   where user_id = p_user and closed_at is null and notified_at is null;
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_me(text) to anon';
    execute 'grant execute on function public.bot_webapp_ticket(text, text, text) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_me(text) to authenticated';
    execute 'grant execute on function public.bot_webapp_ticket(text, text, text) to authenticated';
  end if;
end;
$do$;
