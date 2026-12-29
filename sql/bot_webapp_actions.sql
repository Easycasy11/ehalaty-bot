-- What the app may change, and nothing else.
--
-- Every function here resolves the member from the signed-in session token and
-- then calls the same function the bot calls (bot_create_listing,
-- bot_approve_claim, bot_reject_claim, bot_attribute_referral). The fee, the
-- minimum reward, the places, the listing limit and "the owner decides" all stay
-- in the one place they already live, so the app can never drift from the bot.
--
-- A claim is only ever decided by the owner of its listing: that check is inside
-- bot_approve_claim/bot_reject_claim, and the wrapper refuses early with a clear
-- message so the app can say something useful.

-- The member behind a live session token, or null.
create or replace function public.bot_webapp_user(p_token text)
returns uuid
language sql
security definer
set search_path to 'public'
as $fn$
  select s.user_id from public.bot_app_sessions s
   where s.token = p_token and s.expires_at > now();
$fn$;
revoke all on function public.bot_webapp_user(text) from public, anon, authenticated;

-- ------------------------------------------------------------- my listings
create or replace function public.bot_webapp_my_ads(p_token text)
returns jsonb
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_out jsonb;
begin
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;

  select coalesce(jsonb_agg(jsonb_build_object(
           'id', l.id,
           'title', l.title,
           'type', l.type::text,
           'status', l.status::text,
           'reward', l.reward_points,
           'slots_total', l.slots_total,
           'slots_taken', l.slots_taken,
           'held', l.held_points,
           'pending', coalesce((
             select jsonb_agg(jsonb_build_object(
                      'id', c.id,
                      'claimant', p.display_name,
                      'claimant_code', p.member_code,
                      'at', c.created_at,
                      'proof', c.proof_text,
                      'has_image', (c.proof_image_path is not null),
                      'check', c.check_status,
                      'check_at', c.check_at) order by c.created_at)
               from public.claims c
               join public.profiles p on p.id = c.claimant_id
              where c.listing_id = l.id and c.status = 'pending_review'), '[]'::jsonb)
         ) order by l.created_at desc), '[]'::jsonb)
    into v_out
    from public.listings l
   where l.owner_id = v_user;

  return jsonb_build_object('ok', true, 'ads', v_out,
                            'settings', jsonb_build_object(
                              'publish_cost', public.setting('publish_cost'),
                              'min_reward', public.setting('min_reward'),
                              'min_slots', public.setting('min_slots'),
                              'max_slots', 500,
                              'max_listings', public.setting('max_listings_per_member')));
end;
$fn$;

-- ---------------------------------------------------------- publish a listing
create or replace function public.bot_webapp_create_ad(
  p_token text,
  p_type text,
  p_title text,
  p_ref text,
  p_action text,
  p_reward integer,
  p_slots integer default 1
)
returns jsonb
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_row public.listings;
  v_kind public.listing_type;
begin
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;
  if coalesce(btrim(p_title), '') = '' then
    return jsonb_build_object('ok', false, 'error', 'title',
      'message', 'اكتب اسم الإعلان.');
  end if;
  if coalesce(btrim(p_ref), '') = '' then
    return jsonb_build_object('ok', false, 'error', 'ref',
      'message', 'اكتب لينك المكان (قناة/بوت/جروب).');
  end if;
  begin
    v_kind := coalesce(nullif(btrim(p_type), ''), 'bot')::public.listing_type;
  exception when others then
    return jsonb_build_object('ok', false, 'error', 'type',
      'message', 'نوع الإعلان مش معروف.');
  end;

  -- The bot's own publish path: the fee, the minimum reward, the places range
  -- and the listing limit are all checked inside it.
  begin
    v_row := public.bot_create_listing(v_user, v_kind, p_title, p_ref, p_action,
                                       p_reward, greatest(1, coalesce(p_slots, 1)));
  exception when others then
    return jsonb_build_object('ok', false, 'error', 'refused',
      'message', sqlerrm);
  end;

  return jsonb_build_object('ok', true, 'id', v_row.id,
    'title', v_row.title, 'reward', v_row.reward_points,
    'slots', v_row.slots_total, 'held', v_row.held_points);
end;
$fn$;

-- ------------------------------------------------------- decide on a claim
create or replace function public.bot_webapp_decide_claim(
  p_token text,
  p_claim uuid,
  p_approve boolean,
  p_reason text default null
)
returns jsonb
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_owner uuid;
  v_status text;
  v_row public.claims;
begin
  if v_user is null then
    return jsonb_build_object('ok', false, 'error', 'session');
  end if;

  select l.owner_id, c.status::text into v_owner, v_status
    from public.claims c join public.listings l on l.id = c.listing_id
   where c.id = p_claim;
  if v_owner is null then
    return jsonb_build_object('ok', false, 'error', 'missing',
      'message', 'المطالبة دي مش موجودة.');
  end if;
  if v_owner <> v_user then
    return jsonb_build_object('ok', false, 'error', 'not_owner',
      'message', 'المطالبة دي على إعلان مش بتاعك.');
  end if;

  begin
    if coalesce(p_approve, false) then
      v_row := public.bot_approve_claim(p_claim, v_user);
    else
      v_row := public.bot_reject_claim(p_claim, v_user, p_reason);
    end if;
  exception when others then
    return jsonb_build_object('ok', false, 'error', 'refused', 'message', sqlerrm);
  end;

  return jsonb_build_object('ok', true, 'status', v_row.status::text);
end;
$fn$;

-- ------------------------------------------------------------- badge markers
alter table public.profiles add column if not exists app_seen_ads_at timestamptz;
alter table public.profiles add column if not exists app_seen_balance_at timestamptz;

create or replace function public.bot_webapp_seen(p_token text, p_what text)
returns boolean
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
begin
  if v_user is null then return false; end if;
  if p_what = 'ads' then
    update public.profiles set app_seen_ads_at = now() where id = v_user;
  elsif p_what = 'balance' then
    update public.profiles set app_seen_balance_at = now() where id = v_user;
  end if;
  return true;
end;
$fn$;

-- What the red dots mean: something arrived since this member last looked.
create or replace function public.bot_webapp_badges(p_token text)
returns jsonb
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_user uuid := public.bot_webapp_user(p_token);
  v_ads int := 0;
  v_bal int := 0;
  v_seen_ads timestamptz;
  v_seen_bal timestamptz;
begin
  if v_user is null then
    return jsonb_build_object('ads', 0, 'balance', 0, 'claims', 0);
  end if;
  select coalesce(app_seen_ads_at, '-infinity'::timestamptz),
         coalesce(app_seen_balance_at, '-infinity'::timestamptz)
    into v_seen_ads, v_seen_bal
    from public.profiles where id = v_user;

  select count(*) into v_ads
    from public.listings l
   where l.status = 'active' and l.owner_id <> v_user and l.created_at > v_seen_ads;

  select count(*) into v_bal
    from public.points_ledger l
   where l.user_id = v_user and l.delta > 0 and l.created_at > v_seen_bal;

  return jsonb_build_object(
    'ads', v_ads,
    'balance', v_bal,
    'claims', (select count(*) from public.claims c join public.listings l on l.id = c.listing_id
                where l.owner_id = v_user and c.status = 'pending_review'));
end;
$fn$;

-- The app's own entry points get execute; nothing else does.
do $do$
declare r text;
begin
  foreach r in array array['anon', 'authenticated'] loop
    if exists (select 1 from pg_roles where rolname = r) then
      execute format('grant execute on function public.bot_webapp_my_ads(text) to %I', r);
      execute format('grant execute on function public.bot_webapp_create_ad(text, text, text, text, text, integer, integer) to %I', r);
      execute format('grant execute on function public.bot_webapp_decide_claim(text, uuid, boolean, text) to %I', r);
      execute format('grant execute on function public.bot_webapp_seen(text, text) to %I', r);
      execute format('grant execute on function public.bot_webapp_badges(text) to %I', r);
    end if;
  end loop;
end;
$do$;

-- A field out of initData, decoded the same way the door decodes it.
create or replace function public.bot_init_param(p_init_data text, p_key text)
returns text
language plpgsql
immutable
set search_path to 'public'
as $fn$
declare
  v_part text;
  v_key text;
begin
  if coalesce(p_init_data, '') = '' then return null; end if;
  foreach v_part in array string_to_array(p_init_data, '&') loop
    v_key := public.bot_url_decode(split_part(v_part, '=', 1));
    if v_key = p_key then
      return public.bot_url_decode(substr(v_part, length(split_part(v_part, '=', 1)) + 2));
    end if;
  end loop;
  return null;
end;
$fn$;

-- Opening the app: one trip, and an invite link that opens the app directly.
--
-- A share link now looks like t.me/EhalatyaiBot?startapp=<code>, so the friend
-- lands in the app instead of the bot's chat. Telegram hands that code over as
-- start_param inside initData, and it is attributed here with the same function
-- the bot uses for ?start=. Attribution only records the invite; the bonus is
-- still paid when the invitee's first task is approved.
create or replace function public.bot_webapp_open(p_init_data text)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'extensions'
as $fn$
declare
  v_auth jsonb;
  v_data jsonb;
  v_user uuid;
  v_start text;
begin
  v_auth := public.bot_webapp_auth(p_init_data);
  if not coalesce((v_auth->>'ok')::boolean, false) then
    return v_auth;
  end if;
  v_data := public.bot_webapp_data(v_auth->>'token');
  if not coalesce((v_data->>'ok')::boolean, false) then
    return v_data;
  end if;

  v_user := public.bot_webapp_user(v_auth->>'token');
  v_start := public.bot_init_param(p_init_data, 'start_param');
  if v_user is not null and coalesce(btrim(v_start), '') <> '' then
    begin
      perform public.bot_attribute_referral(v_user, v_start);
    exception when others then
      null;  -- an invite that cannot be attributed must never stop the app opening
    end;
  end if;

  return v_data
    || jsonb_build_object('token', v_auth->>'token')
    || jsonb_build_object('badges', public.bot_webapp_badges(v_auth->>'token'));
end;
$fn$;
