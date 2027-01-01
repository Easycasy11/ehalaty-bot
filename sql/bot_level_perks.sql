-- The levels earn something (owner approved 1 Jan 2027):
--   «فضي»  (10 accepted tasks): a crown next to the name, and a place ahead of a
--          bronze member when their points are exactly equal on TOP.
--   «ذهبي» (50 accepted tasks): everything silver has, plus one extra place on
--          every ad he publishes, paid by the platform, not by him.
--
-- The level is read from the tasks that were really accepted (claims confirmed),
-- the same number «إحصائياتي» shows, so nothing here is a second definition.

create or replace function public.bot_member_tasks(p_user uuid)
returns integer
language sql stable security definer set search_path to 'public'
as $fn$
  select count(*)::int from public.claims c
   where c.claimant_id = p_user and c.status = 'confirmed';
$fn$;

create or replace function public.bot_member_level_of(p_user uuid)
returns text
language sql stable security definer set search_path to 'public'
as $fn$
  select public.bot_member_level(public.bot_member_tasks(p_user));
$fn$;

-- TOP keeps points first; the level only breaks an exact tie, so nobody jumps
-- ahead of a member with more points.
create or replace function public.bot_top_members(p_limit integer default 3)
returns table (user_id uuid, earned bigint)
language sql security definer set search_path to 'public'
as $fn$
  select p.id as user_id, p.points::bigint as earned
    from public.profiles p
   where coalesce(p.is_banned, false) = false
   order by p.points desc,
            case public.bot_member_level(public.bot_member_tasks(p.id))
              when 'gold' then 3 when 'silver' then 2 else 1 end desc,
            p.id
   limit greatest(1, least(coalesce(p_limit, 3), 50));
$fn$;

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
           'owner', p.display_name,
           'pinned', exists (select 1 from public.bot_ad_boost b
                              where b.listing_id = l.id and b.kind = 'pin'
                                and b.expires_at > now()),
           'featured', exists (select 1 from public.bot_ad_boost b
                                where b.listing_id = l.id and b.kind = 'feature'
                                  and b.expires_at > now())
         ) order by
             exists (select 1 from public.bot_ad_boost b
                      where b.listing_id = l.id and b.kind = 'pin' and b.expires_at > now()) desc,
             exists (select 1 from public.bot_ad_boost b
                      where b.listing_id = l.id and b.kind = 'feature' and b.expires_at > now()) desc,
             l.is_pinned desc, l.created_at desc), '[]'::jsonb)
    into v_ads
    from public.listings l
    left join public.profiles p on p.id = l.owner_id
   where l.status = 'active';

  select coalesce(jsonb_agg(jsonb_build_object(
           'place', t.place, 'member_code', p.member_code, 'name', p.display_name,
           'points', t.earned, 'level', t.level, 'mine', (t.user_id = v_user)) order by t.place), '[]'::jsonb)
    into v_top
    from (select w.user_id, w.earned,
                 public.bot_member_level_of(w.user_id) as level,
                 row_number() over (order by w.earned desc,
                    case public.bot_member_level_of(w.user_id)
                      when 'gold' then 3 when 'silver' then 2 else 1 end desc,
                    w.user_id) as place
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

create or replace function public.create_listing(
  p_type public.listing_type, p_title text, p_ref text, p_action text, p_reward integer, p_slots integer default 1)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_cost integer := public.setting('publish_cost');
  v_bal integer;
  v_row public.listings;
  v_active integer;
  v_min integer := public.setting('min_reward');
  v_role text := coalesce(current_setting('request.jwt.claim.role', true), '');
  v_slots integer := greatest(1, least(coalesce(p_slots, 1), 500));
  v_hold integer;
  v_bonus integer := 0;
begin
  if auth.uid() is null and v_role <> 'service_role' then raise exception 'not signed in' using errcode = '42501'; end if;
  if exists (select 1 from public.profiles where id = auth.uid() and is_banned) then raise exception 'banned' using errcode = '42501'; end if;
  if coalesce(p_reward, 0) < coalesce(v_min, 0) then raise exception 'reward below minimum' using errcode = 'P0001'; end if;
  if not public.is_admin(auth.uid()) then
    select count(*) into v_active from public.listings where owner_id = auth.uid() and status = 'active';
    if v_active >= public.setting('max_listings_per_member') then raise exception 'listing limit reached' using errcode = 'P0001'; end if;
  end if;
  -- «ذهبي»: one extra place on the platform. The owner pays for the places he
  -- asked for; the extra one is cover, exactly like the raise in
  -- sql/hold_cover.sql, so listing_paid_points() still reads only his money and
  -- a pause or delete never turns cover into spendable points.
  v_bonus := case when public.bot_member_level_of(auth.uid()) = 'gold' then 1 else 0 end;
  v_hold := coalesce(p_reward, 0) * v_slots;
  select points into v_bal from public.profiles where id = auth.uid() for update;
  if v_bal is null then raise exception 'profile missing' using errcode = 'P0001'; end if;
  if v_bal < v_cost + v_hold then raise exception 'not enough points' using errcode = 'P0001'; end if;
  update public.profiles set points = points - (v_cost + v_hold), updated_at = now() where id = auth.uid();
  insert into public.listings (owner_id, type, title, telegram_ref, required_action, reward_points, status,
                               held_points, slots_total, slots_taken)
  values (auth.uid(), p_type, p_title, p_ref, p_action, coalesce(p_reward, 0), 'active',
          v_hold + coalesce(p_reward, 0) * v_bonus, v_slots + v_bonus, 0)
  returning * into v_row;
  if v_cost > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (auth.uid(), -v_cost, 'publish fee', 'fee', v_row.id);
  end if;
  if v_hold > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (auth.uid(), -v_hold, 'reward held', 'hold', v_row.id);
  end if;
  return v_row;
end; $function$;
