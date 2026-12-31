-- A real count of app opens. A session lasts 30 days, so a returning member makes
-- no new auth row: sessions can never answer "how many members opened the app
-- today". One light row per open fixes that: who, when, which language. Nothing
-- else, and nothing that the open has to wait for.

create table if not exists public.bot_webapp_open (
  id         bigserial primary key,
  member_id  uuid not null references public.profiles(id) on delete cascade,
  opened_at  timestamptz not null default now(),
  lang       text
);

create index if not exists bot_webapp_open_time_idx on public.bot_webapp_open (opened_at);

-- Called by the app once per open, after the screen is already drawn.
create or replace function public.bot_webapp_open_log(p_token text, p_lang text default null)
returns boolean
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
begin
  if v_user is null then return false; end if;
  insert into public.bot_webapp_open (member_id, lang)
  values (v_user, case when p_lang in ('ar', 'en', 'ru') then p_lang else 'ar' end);
  return true;
end;
$fn$;

-- The reading side: per Cairo day, how many different members opened and how many
-- opens there were. Test profiles are counted apart so the real number is the one
-- the owner sees.
create or replace function public.bot_webapp_open_stats(p_days integer default 30)
returns jsonb
language sql stable security definer set search_path to 'public'
as $fn$
  with rows as (
    select (o.opened_at at time zone 'Africa/Cairo')::date as day,
           o.member_id,
           coalesce(p.is_test, false) as is_test
      from public.bot_webapp_open o
      join public.profiles p on p.id = o.member_id
     where o.opened_at >= now() - make_interval(days => greatest(coalesce(p_days, 30), 1))
  ),
  per_day as (
    select day,
           count(distinct member_id) filter (where not is_test) as members,
           count(*) filter (where not is_test) as opens,
           count(*) as opens_all
      from rows group by day
  )
  select jsonb_build_object(
    'ok', true,
    'today', (now() at time zone 'Africa/Cairo')::date,
    'days', coalesce((select jsonb_agg(to_jsonb(per_day) order by day) from per_day), '[]'::jsonb),
    'total_members', (select count(distinct member_id) filter (where not is_test) from rows),
    'total_opens', (select count(*) filter (where not is_test) from rows)
  );
$fn$;
