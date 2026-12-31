-- The points sink: what a member buys with points inside the platform, at zero
-- cost to the owner. Two products, both on the member's own ad, both paid from
-- the member's own balance through bot_add_points so the ledger says why:
--
--   pin     the ad sits at the top of the ads list and at the top of TOP for a week
--   feature the ad carries a different mark and ranks above ordinary ads
--
-- Nothing here touches money or stars, and no function can buy for another
-- member: the owner check is on listings.owner_id against the caller.

insert into public.app_settings (key, value)
values ('boost_pin_points', 6000), ('boost_feature_points', 2500),
       ('boost_pin_days', 7), ('boost_feature_days', 7)
on conflict (key) do nothing;

create table if not exists public.bot_ad_boost (
  id         bigserial primary key,
  listing_id uuid not null references public.listings(id) on delete cascade,
  member_id  uuid not null references public.profiles(id) on delete cascade,
  kind       text not null check (kind in ('pin', 'feature')),
  points     integer not null check (points > 0),
  days       integer not null check (days > 0),
  bought_at  timestamptz not null default now(),
  expires_at timestamptz not null
);

create index if not exists bot_ad_boost_live_idx on public.bot_ad_boost (listing_id, kind, expires_at desc);
create index if not exists bot_ad_boost_member_idx on public.bot_ad_boost (member_id, expires_at desc);

-- The prices, read by the bot and the app from one place.
create or replace function public.bot_ad_boost_prices()
returns jsonb
language sql stable
as $fn$
  select jsonb_build_object(
    'pin', jsonb_build_object(
      'points', coalesce((select value from public.app_settings where key = 'boost_pin_points'), 6000),
      'days',   coalesce((select value from public.app_settings where key = 'boost_pin_days'), 7),
      'label',  'تثبيت في TOP'),
    'feature', jsonb_build_object(
      'points', coalesce((select value from public.app_settings where key = 'boost_feature_points'), 2500),
      'days',   coalesce((select value from public.app_settings where key = 'boost_feature_days'), 7),
      'label',  'إعلان مميز'));
$fn$;

-- Is this listing boosted right now, and until when.
create or replace function public.bot_ad_boost_live(p_listing uuid, p_kind text)
returns jsonb
language sql stable
as $fn$
  select jsonb_build_object('live', true, 'until', b.expires_at)
    from public.bot_ad_boost b
   where b.listing_id = p_listing and b.kind = p_kind and b.expires_at > now()
   order by b.expires_at desc
   limit 1;
$fn$;

-- The one buy path. The bot calls it with the member's id, the app calls it with
-- the session token; both land here, so the rules cannot drift apart.
create or replace function public.bot_ad_boost_buy(p_user uuid, p_listing uuid, p_kind text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_owner   uuid;
  v_status  text;
  v_price   integer;
  v_days    integer;
  v_balance integer;
  v_reason  text;
  v_until   timestamptz;
begin
  if p_user is null then
    return jsonb_build_object('ok', false, 'error', 'member');
  end if;
  if p_kind is null or p_kind not in ('pin', 'feature') then
    return jsonb_build_object('ok', false, 'error', 'kind');
  end if;

  select l.owner_id, l.status::text into v_owner, v_status
    from public.listings l where l.id = p_listing;
  if v_owner is null then
    return jsonb_build_object('ok', false, 'error', 'missing');
  end if;
  -- The owner buys for their own ad, and nobody buys for anyone else.
  if v_owner <> p_user then
    return jsonb_build_object('ok', false, 'error', 'not_yours');
  end if;
  if v_status <> 'active' then
    return jsonb_build_object('ok', false, 'error', 'not_active');
  end if;
  if exists (select 1 from public.bot_ad_boost b
              where b.listing_id = p_listing and b.kind = p_kind and b.expires_at > now()) then
    return jsonb_build_object('ok', false, 'error', 'already');
  end if;

  if p_kind = 'pin' then
    v_price := coalesce((select value from public.app_settings where key = 'boost_pin_points'), 6000);
    v_days  := coalesce((select value from public.app_settings where key = 'boost_pin_days'), 7);
    v_reason := 'تثبيت في TOP (أسبوع)';
  else
    v_price := coalesce((select value from public.app_settings where key = 'boost_feature_points'), 2500);
    v_days  := coalesce((select value from public.app_settings where key = 'boost_feature_days'), 7);
    v_reason := 'إعلان مميز (أسبوع)';
  end if;

  -- The balance row is locked first, so two taps in the same second cannot spend
  -- the same points twice.
  select p.points into v_balance from public.profiles p where p.id = p_user for update;
  if coalesce(v_balance, 0) < v_price then
    return jsonb_build_object('ok', false, 'error', 'points',
                              'need', v_price, 'balance', coalesce(v_balance, 0));
  end if;

  perform public.bot_add_points(p_user, -v_price, v_reason, 'app');

  v_until := now() + make_interval(days => v_days);
  insert into public.bot_ad_boost (listing_id, member_id, kind, points, days, expires_at)
  values (p_listing, p_user, p_kind, v_price, v_days, v_until);

  select p.points into v_balance from public.profiles p where p.id = p_user;
  return jsonb_build_object('ok', true, 'kind', p_kind, 'points', v_price, 'days', v_days,
                            'balance', v_balance, 'until', v_until);
end;
$fn$;

-- The app's door: a signed session token, never a member id from the page.
create or replace function public.bot_webapp_ad_boost(p_token text, p_listing uuid, p_kind text)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
begin
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;
  return public.bot_ad_boost_buy(v_user, p_listing, p_kind);
end;
$fn$;

-- What the member's own ads show: the live boost on each, and the prices.
create or replace function public.bot_webapp_ad_boosts(p_token text)
returns jsonb
language plpgsql stable security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_out  jsonb;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select coalesce(jsonb_object_agg(b.listing_id, jsonb_build_object(
           'kind', b.kind, 'until', b.expires_at)), '{}'::jsonb)
    into v_out
    from (select distinct on (listing_id, kind) listing_id, kind, expires_at
            from public.bot_ad_boost
           where member_id = v_user and expires_at > now()
           order by listing_id, kind, expires_at desc) b;
  return jsonb_build_object('ok', true, 'boosts', v_out,
                            'prices', public.bot_ad_boost_prices(),
                            'balance', (select points from public.profiles where id = v_user));
end;
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_ad_boost(text, uuid, text) to anon';
    execute 'grant execute on function public.bot_webapp_ad_boosts(text) to anon';
    execute 'grant execute on function public.bot_ad_boost_prices() to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_ad_boost(text, uuid, text) to authenticated';
    execute 'grant execute on function public.bot_webapp_ad_boosts(text) to authenticated';
    execute 'grant execute on function public.bot_ad_boost_prices() to authenticated';
  end if;
end;
$do$;

-- ---------------------------------------------------------------- the ordering
-- The same two functions the app already reads, redefined so a live pin sorts
-- first and a live feature sorts above ordinary ads. The pin is also worth 1000
-- in the suggestion score, which is what puts a paid ad first in that list too.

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
             + case when exists (select 1 from public.bot_ad_boost b
                                  where b.listing_id = l.id and b.kind = 'pin'
                                    and b.expires_at > now()) then 1000 else 0 end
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
