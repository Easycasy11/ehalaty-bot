-- The tiered prices the owner approved: a day or a week, for each of the two
-- products. The price lives in one table so the app, the bot and the ledger all
-- read the same number, and a member can hold one pin and one feature at the
-- same time (they are two different things) but never two of either.

create table if not exists public.bot_ad_boost_price (
  kind   text not null check (kind in ('pin', 'feature')),
  days   integer not null check (days > 0),
  points integer not null check (points > 0),
  primary key (kind, days)
);

insert into public.bot_ad_boost_price (kind, days, points) values
  ('pin', 1, 1000), ('pin', 7, 6000),
  ('feature', 1, 500), ('feature', 7, 2500)
on conflict (kind, days) do nothing;

-- Drop the older three-argument doors first: with a default on the fourth
-- argument a three-argument call would be ambiguous.
drop function if exists public.bot_webapp_ad_boost(text, uuid, text);
drop function if exists public.bot_ad_boost_buy(uuid, uuid, text);

create or replace function public.bot_ad_boost_prices()
returns jsonb
language sql stable
as $fn$
  select jsonb_build_object(
    'pin', coalesce((select jsonb_object_agg(p.days::text, p.points) from public.bot_ad_boost_price p where p.kind = 'pin'), '{}'::jsonb),
    'feature', coalesce((select jsonb_object_agg(p.days::text, p.points) from public.bot_ad_boost_price p where p.kind = 'feature'), '{}'::jsonb),
    'labels', jsonb_build_object('pin', 'تثبيت في TOP', 'feature', 'إعلان مميز'));
$fn$;

create or replace function public.bot_ad_boost_buy(p_user uuid, p_listing uuid, p_kind text, p_days integer default 7)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_owner   uuid;
  v_status  text;
  v_price   integer;
  v_balance integer;
  v_reason  text;
  v_until   timestamptz;
  v_span    text;
begin
  if p_user is null then
    return jsonb_build_object('ok', false, 'error', 'member');
  end if;
  if p_kind is null or p_kind not in ('pin', 'feature') then
    return jsonb_build_object('ok', false, 'error', 'kind');
  end if;

  select p.points into v_price
    from public.bot_ad_boost_price p
   where p.kind = p_kind and p.days = coalesce(p_days, 7);
  if v_price is null then
    return jsonb_build_object('ok', false, 'error', 'days');
  end if;

  select l.owner_id, l.status::text into v_owner, v_status
    from public.listings l where l.id = p_listing;
  if v_owner is null then
    return jsonb_build_object('ok', false, 'error', 'missing');
  end if;
  if v_owner <> p_user then
    return jsonb_build_object('ok', false, 'error', 'not_yours');
  end if;
  if v_status <> 'active' then
    return jsonb_build_object('ok', false, 'error', 'not_active');
  end if;
  -- One live boost of each kind per ad, and no more. A pin and a feature are
  -- different things, so they can run together.
  if exists (select 1 from public.bot_ad_boost b
              where b.listing_id = p_listing and b.kind = p_kind and b.expires_at > now()) then
    return jsonb_build_object('ok', false, 'error', 'already');
  end if;

  select p.points into v_balance from public.profiles p where p.id = p_user for update;
  if coalesce(v_balance, 0) < v_price then
    return jsonb_build_object('ok', false, 'error', 'points',
                              'need', v_price, 'balance', coalesce(v_balance, 0));
  end if;

  v_span := case when coalesce(p_days, 7) = 1 then 'يوم' else 'أسبوع' end;
  v_reason := case p_kind
                when 'pin' then 'تثبيت في TOP (' || v_span || ')'
                else 'إعلان مميز (' || v_span || ')'
              end;

  perform public.bot_add_points(p_user, -v_price, v_reason, 'app');

  v_until := now() + make_interval(days => coalesce(p_days, 7));
  insert into public.bot_ad_boost (listing_id, member_id, kind, points, days, expires_at)
  values (p_listing, p_user, p_kind, v_price, coalesce(p_days, 7), v_until);

  select p.points into v_balance from public.profiles p where p.id = p_user;
  return jsonb_build_object('ok', true, 'kind', p_kind, 'days', coalesce(p_days, 7),
                            'points', v_price, 'balance', v_balance, 'until', v_until);
end;
$fn$;

create or replace function public.bot_webapp_ad_boost(p_token text, p_listing uuid, p_kind text, p_days integer default 7)
returns jsonb
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
begin
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;
  return public.bot_ad_boost_buy(v_user, p_listing, p_kind, p_days);
end;
$fn$;

do $do$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    execute 'grant execute on function public.bot_webapp_ad_boost(text, uuid, text, integer) to anon';
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    execute 'grant execute on function public.bot_webapp_ad_boost(text, uuid, text, integer) to authenticated';
  end if;
end;
$do$;

-- What the member's own ads read: one entry per listing, with a live pin and a
-- live feature side by side, because the two can run together.
create or replace function public.bot_webapp_ad_boosts(p_token text)
returns jsonb
language plpgsql stable security definer set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_out  jsonb;
begin
  if v_user is null then return jsonb_build_object('ok', false, 'error', 'session'); end if;
  select coalesce(jsonb_object_agg(t.listing_id, t.obj), '{}'::jsonb)
    into v_out
    from (
      select b.listing_id,
             jsonb_object_agg(b.kind, jsonb_build_object('until', b.expires_at)) as obj
        from (select distinct on (listing_id, kind) listing_id, kind, expires_at
                from public.bot_ad_boost
               where member_id = v_user and expires_at > now()
               order by listing_id, kind, expires_at desc) b
       group by b.listing_id
    ) t;
  return jsonb_build_object('ok', true, 'boosts', v_out,
                            'prices', public.bot_ad_boost_prices(),
                            'balance', (select points from public.profiles where id = v_user));
end;
$fn$;
