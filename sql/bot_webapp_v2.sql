-- The member's own points history and the weekly "active member" board, read from
-- the same table the bot uses (points_ledger) so the app can never disagree with
-- the bot about a single point.
--
-- bot_webapp_ledger: every movement on the balance, newest first: the amount, what
-- it was (task reward, publish fee, hold, refund, clawback, grant, referral, stars),
-- and when. The label comes from the ledger's own kind, so nothing is invented.
--
-- bot_webapp_actives: the badge (did this member complete any task in the last 7
-- days, and how many points it earned) and the weekly board of the members who
-- earned the most from tasks in the last 7 days. Only task rewards count: a
-- referral bonus or an admin grant never puts anyone on this board.

create or replace function public.bot_webapp_ledger(p_token text, p_limit integer default 40)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid;
  v_bal integer;
  v_rows jsonb;
begin
  select s.user_id into v_user
    from public.bot_app_sessions s
   where s.token = p_token and s.expires_at > now();
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;

  select coalesce(points, 0) into v_bal from public.profiles where id = v_user;

  select coalesce(jsonb_agg(jsonb_build_object(
           'delta', l.delta,
           'kind', l.kind,
           'reason', l.reason,
           'label', case l.kind
                      when 'reward' then 'مكافأة مهمة'
                      when 'reward_out' then 'مكافأة إعلان دائم'
                      when 'hold' then 'حجز مكافأة إعلان'
                      when 'fee' then 'رسوم نشر إعلان'
                      when 'refund' then 'استرجاع حجز'
                      when 'clawback' then 'خصم مغادرة'
                      when 'clawback_return' then 'رجوع خصم'
                      when 'grant' then 'منحة'
                      when 'stars' then 'شراء نقاط بالنجوم'
                      when 'referral' then 'مكافأة إحالة'
                      when 'starter' then 'رصيد البداية'
                      when 'daily' then 'مكافأة الدخول اليومي'
                      when 'contest' then 'جائزة المسابقة الأسبوعية'
                      when 'merge' then 'دمج حساب'
                      else coalesce(l.reason, l.kind)
                    end,
           'at', l.created_at) order by l.created_at desc), '[]'::jsonb)
    into v_rows
    from (select id, delta, kind, reason, created_at
            from public.points_ledger
           where user_id = v_user
           order by created_at desc
           limit greatest(1, least(coalesce(p_limit, 40), 100))) l;

  return jsonb_build_object('ok', true, 'points', v_bal, 'rows', v_rows);
end;
$fn$;

create or replace function public.bot_webapp_actives(p_token text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid;
  v_tasks integer := 0;
  v_points integer := 0;
  v_board jsonb;
begin
  select s.user_id into v_user
    from public.bot_app_sessions s
   where s.token = p_token and s.expires_at > now();
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;

  select count(*)::int, coalesce(sum(l.delta), 0)::int
    into v_tasks, v_points
    from public.points_ledger l
   where l.user_id = v_user
     and l.kind = 'reward'
     and l.claim_id is not null
     and l.created_at >= now() - interval '7 days';

  select coalesce(jsonb_agg(jsonb_build_object(
           'place', t.place, 'member_code', p.member_code, 'name', p.display_name,
           'tasks', t.tasks, 'points', t.earned, 'mine', (t.user_id = v_user))
           order by t.place), '[]'::jsonb)
    into v_board
    from (select w.user_id, w.earned, w.tasks,
                 row_number() over (order by w.earned desc, w.user_id) as place
            from (select l.user_id,
                         sum(l.delta) as earned,
                         count(*)::int as tasks
                    from public.points_ledger l
                    join public.profiles p on p.id = l.user_id
                   where l.kind = 'reward'
                     and l.claim_id is not null
                     and l.created_at >= now() - interval '7 days'
                     and not coalesce(p.is_test, false)
                   group by l.user_id) w) t
    join public.profiles p on p.id = t.user_id
   where t.place <= 10;

  return jsonb_build_object(
    'ok', true,
    'badge', jsonb_build_object('active', (v_tasks > 0), 'tasks', v_tasks, 'points', v_points),
    'window_days', 7,
    'board', v_board
  );
end;
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_ledger(text, integer) to anon';
    execute 'grant execute on function public.bot_webapp_actives(text) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_ledger(text, integer) to authenticated';
    execute 'grant execute on function public.bot_webapp_actives(text) to authenticated';
  end if;
end;
$do$;

-- Where the bot's short notices keep their last send, so a member never gets the
-- same reminder twice in a row.
create table if not exists public.bot_notice_state (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  last_at timestamptz not null default now(),
  last_kind text
);
alter table public.bot_notice_state enable row level security;
revoke all on public.bot_notice_state from public, anon, authenticated;

-- One short notice per member: points that arrived, or proofs waiting on them.
-- bot_notice_due returns the members worth telling right now (nobody twice inside
-- notice_hours), with the numbers the message needs; bot_notice_mark records the
-- send so the same member is left alone for another notice_hours.
insert into public.app_settings (key, value) values ('notice_hours', 6)
on conflict (key) do nothing;

create or replace function public.bot_notice_due(p_hours integer default 6, p_limit integer default 200)
returns table (user_id uuid, credits integer, credit_points integer, waiting integer)
language sql security definer set search_path to 'public'
as $fn$
  with base as (
    select p.id,
           coalesce(s.last_at, now() - interval '24 hours') as since,
           s.last_at
      from public.profiles p
      left join public.bot_notice_state s on s.user_id = p.id
     where not coalesce(p.is_banned, false)
       and not coalesce(p.is_test, false)
       and (s.last_at is null or s.last_at < now() - make_interval(hours => greatest(1, p_hours)))
  ), counted as (
    select b.id,
           (select count(*)::int from public.points_ledger l
             where l.user_id = b.id and l.delta > 0
               and l.kind in ('reward', 'referral', 'grant', 'stars', 'clawback_return', 'refund')
               and l.created_at > greatest(b.since, now() - interval '24 hours')) as credits,
           (select coalesce(sum(l.delta), 0)::int from public.points_ledger l
             where l.user_id = b.id and l.delta > 0
               and l.kind in ('reward', 'referral', 'grant', 'stars', 'clawback_return', 'refund')
               and l.created_at > greatest(b.since, now() - interval '24 hours')) as credit_points,
           (select count(*)::int from public.claims c
              join public.listings l2 on l2.id = c.listing_id
             where l2.owner_id = b.id and c.status = 'pending_review') as waiting
      from base b
  )
  select id, credits, credit_points, waiting
    from counted
   where credits > 0 or waiting > 0
   order by waiting desc, credit_points desc
   limit greatest(1, p_limit);
$fn$;

create or replace function public.bot_notice_mark(p_user uuid, p_kind text default null)
returns void
language sql security definer set search_path to 'public'
as $fn$
  insert into public.bot_notice_state (user_id, last_at, last_kind)
  values (p_user, now(), p_kind)
  on conflict (user_id) do update set last_at = now(), last_kind = excluded.last_kind;
$fn$;

revoke all on function public.bot_notice_due(integer, integer) from public, anon, authenticated;
revoke all on function public.bot_notice_mark(uuid, text) from public, anon, authenticated;
grant execute on function public.bot_notice_due(integer, integer) to postgres;
grant execute on function public.bot_notice_mark(uuid, text) to postgres;
