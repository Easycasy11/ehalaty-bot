-- Economy update (14 Dec 2026):
--   1. the referral bonus is 1000 points (was 10)
--   2. a task's reward can never be below 10 points (min_reward)
--   3. listings that already exist keep the reward they were published with:
--      the minimum is checked only when a listing is created, and editing a
--      listing never touches its reward.
--
-- app_settings stays the single source of truth: the website reads these values
-- through public.setting(), and the bot reads the same rows.

insert into public.app_settings (key, value) values ('min_reward', 10)
  on conflict (key) do update set value = excluded.value;

update public.app_settings set value = 1000 where key = 'referral_bonus';

-- No daily cap on invites: the row is gone, so nothing reads a limit any more.
-- What still protects the economy: one referral per invitee (unique per
-- invitee_id), no self-referral, and the inviter must exist and not be banned.
delete from public.app_settings where key = 'referral_cap';

-- The site and the bot both create listings through this function, so the floor
-- is enforced in one place for both channels.
create or replace function public.create_listing(
  p_type public.listing_type, p_title text, p_ref text, p_action text, p_reward integer)
returns public.listings
language plpgsql
security definer
set search_path to 'public'
as $function$
declare
  v_cost integer := public.setting('publish_cost');
  v_bal integer;
  v_row public.listings;
  v_active integer;
  v_min integer := public.setting('min_reward');
  v_role text := coalesce(current_setting('request.jwt.claim.role', true), '');
begin
  if auth.uid() is null and v_role <> 'service_role' then
    raise exception 'not signed in' using errcode = '42501';
  end if;
  if exists (select 1 from public.profiles where id = auth.uid() and is_banned) then
    raise exception 'banned' using errcode = '42501';
  end if;
  if coalesce(p_reward, 0) < coalesce(v_min, 0) then
    raise exception 'reward below minimum' using errcode = 'P0001';
  end if;
  -- every member can run several listings, up to a cap of active ones; the site owner is not capped
  if not public.is_admin(auth.uid()) then
    select count(*) into v_active from public.listings
     where owner_id = auth.uid() and status = 'active';
    if v_active >= public.setting('max_listings_per_member') then
      raise exception 'listing limit reached' using errcode = 'P0001';
    end if;
  end if;
  select points into v_bal from public.profiles where id = auth.uid() for update;
  if v_bal is null then raise exception 'profile missing' using errcode = 'P0001'; end if;
  if v_bal < v_cost + coalesce(p_reward, 0) then
    raise exception 'not enough points' using errcode = 'P0001';
  end if;
  update public.profiles set points = points - (v_cost + coalesce(p_reward, 0)), updated_at = now()
   where id = auth.uid();
  insert into public.listings (owner_id, type, title, telegram_ref, required_action, reward_points, status, held_points)
  values (auth.uid(), p_type, p_title, p_ref, p_action, coalesce(p_reward, 0), 'active', coalesce(p_reward, 0))
  returning * into v_row;
  if v_cost > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (auth.uid(), -v_cost, 'publish fee', 'fee', v_row.id);
  end if;
  if coalesce(p_reward, 0) > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (auth.uid(), -coalesce(p_reward, 0), 'reward held', 'hold', v_row.id);
  end if;
  return v_row;
end;
$function$;

select key, value from public.app_settings order by key;

-- claim_referral(): the daily cap is gone; everything else stays as it was.
create or replace function public.claim_referral(p_user uuid)
returns void
language plpgsql
security definer
set search_path to 'public'
as $function$
declare
  v_code text;
  v_email text;
  v_inviter uuid;
  v_inviter_email text;
  v_bonus integer := public.setting('referral_bonus');
begin
  if v_bonus <= 0 then return; end if;

  select upper(nullif(trim(p.pending_invite_code), '')), lower(coalesce(u.email, ''))
    into v_code, v_email
    from public.profiles p
    join auth.users u on u.id = p.id
   where p.id = p_user;

  if v_code is null then return; end if;

  select p.id into v_inviter
    from public.profiles p
   where upper(p.invite_code) = v_code
     and p.id <> p_user
     and p.is_banned = false;

  if v_inviter is null then
    update public.profiles set pending_invite_code = null where id = p_user;
    return;
  end if;

  select lower(u.email) into v_inviter_email from auth.users u where u.id = v_inviter;
  if v_inviter_email is null or v_inviter_email = v_email then
    update public.profiles set pending_invite_code = null where id = p_user;
    return;
  end if;

  if exists (select 1 from public.referrals where invitee_id = p_user) then
    update public.profiles set pending_invite_code = null where id = p_user;
    return;
  end if;

  insert into public.referrals (inviter_id, invitee_id, bonus) values (v_inviter, p_user, v_bonus);
  update public.profiles set points = points + v_bonus, updated_at = now() where id = v_inviter;
  insert into public.points_ledger (user_id, delta, reason, kind)
  values (v_inviter, v_bonus, 'referral bonus', 'referral');
  update public.profiles set referred_by = v_inviter, pending_invite_code = null where id = p_user;
end;
$function$;

select key, value from public.app_settings order by key;
