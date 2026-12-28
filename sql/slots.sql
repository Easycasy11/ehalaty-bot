-- A listing can need several people: slots_total places at reward_points each.
-- held_points always equals (slots_total - slots_taken) * reward_points while active.

alter table public.listings add column if not exists slots_total integer not null default 1;
alter table public.listings add column if not exists slots_taken integer not null default 0;

update public.listings l
   set slots_taken = coalesce((select count(*) from public.claims c
                                where c.listing_id = l.id and c.status in ('confirmed', 'pending_review')), 0)
 where l.slots_taken = 0;

update public.listings set status = 'completed'
 where status = 'active' and slots_taken >= slots_total;

alter table public.listings drop constraint if exists listings_slots_check;
alter table public.listings add constraint listings_slots_check
  check (slots_total between 1 and 500 and slots_taken between 0 and slots_total);

-- ---------------------------------------------------------------- publish
drop function if exists public.create_listing(public.listing_type, text, text, text, integer);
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
begin
  if auth.uid() is null and v_role <> 'service_role' then raise exception 'not signed in' using errcode = '42501'; end if;
  if exists (select 1 from public.profiles where id = auth.uid() and is_banned) then raise exception 'banned' using errcode = '42501'; end if;
  if coalesce(p_reward, 0) < coalesce(v_min, 0) then raise exception 'reward below minimum' using errcode = 'P0001'; end if;
  if not public.is_admin(auth.uid()) then
    select count(*) into v_active from public.listings where owner_id = auth.uid() and status = 'active';
    if v_active >= public.setting('max_listings_per_member') then raise exception 'listing limit reached' using errcode = 'P0001'; end if;
  end if;
  v_hold := coalesce(p_reward, 0) * v_slots;
  select points into v_bal from public.profiles where id = auth.uid() for update;
  if v_bal is null then raise exception 'profile missing' using errcode = 'P0001'; end if;
  if v_bal < v_cost + v_hold then raise exception 'not enough points' using errcode = 'P0001'; end if;
  update public.profiles set points = points - (v_cost + v_hold), updated_at = now() where id = auth.uid();
  insert into public.listings (owner_id, type, title, telegram_ref, required_action, reward_points, status,
                               held_points, slots_total, slots_taken)
  values (auth.uid(), p_type, p_title, p_ref, p_action, coalesce(p_reward, 0), 'active', v_hold, v_slots, 0)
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

drop function if exists public.bot_create_listing(uuid, public.listing_type, text, text, text, integer);
create or replace function public.bot_create_listing(
  p_user uuid, p_type public.listing_type, p_title text, p_ref text, p_action text, p_reward integer, p_slots integer default 1)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_row public.listings;
  v_paid integer;
begin
  if p_user is null or not exists (select 1 from public.profiles where id = p_user) then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_user::text, true);
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role', 'sub', p_user)::text, true);
  v_row := public.create_listing(p_type, p_title, p_ref, p_action, p_reward, p_slots);
  return v_row;
end; $function$;
revoke all on function public.bot_create_listing(uuid, public.listing_type, text, text, text, integer, integer) from public, anon, authenticated;
grant execute on function public.bot_create_listing(uuid, public.listing_type, text, text, text, integer, integer) to postgres;

-- ---------------------------------------------------------------- claim slots
create or replace function public.claims_slot_guard() returns trigger
language plpgsql security definer set search_path to 'public'
as $function$
declare v_listing public.listings;
begin
  select * into v_listing from public.listings where id = new.listing_id for update;
  if not found then raise exception 'listing not found' using errcode = 'P0001'; end if;
  if v_listing.status <> 'active' then raise exception 'listing not active' using errcode = 'P0001'; end if;
  if v_listing.slots_taken >= v_listing.slots_total then
    raise exception 'listing is full' using errcode = 'P0001';
  end if;
  update public.listings
     set slots_taken = slots_taken + 1,
         status = case when slots_taken + 1 >= slots_total then 'completed'::public.listing_status else status end,
         updated_at = now()
   where id = v_listing.id;
  return new;
end; $function$;

drop trigger if exists claims_slot_guard on public.claims;
create trigger claims_slot_guard before insert on public.claims
for each row execute function public.claims_slot_guard();

create or replace function public.claims_slot_release() returns trigger
language plpgsql security definer set search_path to 'public'
as $function$
begin
  if old.status = 'pending_review' and new.status = 'rejected' then
    update public.listings
       set slots_taken = greatest(0, slots_taken - 1),
           status = case when status = 'completed' and slots_taken - 1 < slots_total
                         then 'active'::public.listing_status else status end,
           updated_at = now()
     where id = old.listing_id;
  end if;
  return new;
end; $function$;

drop trigger if exists claims_slot_release on public.claims;
create trigger claims_slot_release after update on public.claims
for each row execute function public.claims_slot_release();

-- ---------------------------------------------------------------- approve
create or replace function public.approve_claim(p_claim uuid) returns public.claims
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_claim public.claims;
  v_listing public.listings;
  v_role text := coalesce(current_setting('request.jwt.claim.role', true), '');
begin
  select * into v_claim from public.claims where id = p_claim for update;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;
  if not (public.is_admin(auth.uid()) or public.is_service_role() or public.owns_listing(v_claim.listing_id)) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if v_claim.claimant_id = auth.uid() and not public.is_service_role() then
    raise exception 'you cannot review your own claim' using errcode = '42501';
  end if;
  if v_claim.status <> 'pending_review' then raise exception 'claim is already %', v_claim.status using errcode = 'P0001'; end if;
  select * into v_listing from public.listings where id = v_claim.listing_id for update;
  if not found then raise exception 'listing missing' using errcode = 'P0001'; end if;
  if v_listing.owner_id = v_claim.claimant_id then raise exception 'claimant owns this listing' using errcode = 'P0001'; end if;
  if v_listing.is_permanent then
    perform public.ensure_owner_funds(v_listing);
    update public.profiles set points = points - v_listing.reward_points, updated_at = now() where id = v_listing.owner_id;
    insert into public.points_ledger (user_id, claim_id, listing_id, delta, reason, kind)
    values (v_listing.owner_id, v_claim.id, v_listing.id, -v_listing.reward_points, 'reward paid', 'reward_out');
  else
    if v_listing.held_points < v_listing.reward_points then raise exception 'reward not held' using errcode = 'P0001'; end if;
    update public.listings set held_points = held_points - v_listing.reward_points, updated_at = now()
     where id = v_listing.id;
  end if;
  update public.profiles set points = points + v_listing.reward_points, updated_at = now() where id = v_claim.claimant_id;
  insert into public.points_ledger (user_id, claim_id, listing_id, delta, reason, kind)
  values (v_claim.claimant_id, v_claim.id, v_listing.id, v_listing.reward_points, 'claim reward', 'reward');
  update public.claims set status = 'confirmed', reviewed_at = now(), reviewed_by = auth.uid()
   where id = p_claim returning * into v_claim;
  return v_claim;
end; $function$;

-- ---------------------------------------------------------------- pause / resume
create or replace function public.set_listing_status(p_id uuid, p_status public.listing_status)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_row public.listings;
  v_active integer;
  v_need integer;
  v_bal integer;
  v_paid integer;
begin
  select * into v_row from public.listings where id = p_id for update;
  if not found then raise exception 'listing not found' using errcode = 'P0001'; end if;
  if v_row.owner_id <> auth.uid() then raise exception 'not allowed' using errcode = '42501'; end if;
  if v_row.is_permanent then raise exception 'permanent listing' using errcode = 'P0001'; end if;
  if p_status = 'completed' then raise exception 'not allowed' using errcode = '42501'; end if;
  if p_status = 'active' and v_row.status <> 'active' and not public.is_admin(auth.uid()) then
    select count(*) into v_active from public.listings where owner_id = auth.uid() and status = 'active' and id <> p_id;
    if v_active >= public.setting('max_listings_per_member') then raise exception 'listing limit reached' using errcode = 'P0001'; end if;
  end if;

  if p_status = 'paused' and v_row.status = 'active' and v_row.held_points > 0 then
    -- only what the owner paid: the rest of the hold is the platform's cover (sql/hold_cover.sql)
    v_paid := least(v_row.held_points, public.listing_paid_points(p_id));
    if v_paid > 0 then
      update public.profiles set points = points + v_paid, updated_at = now() where id = auth.uid();
      insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
      values (auth.uid(), v_paid, 'hold refunded (paused)', 'refund', p_id);
    end if;
    update public.listings set held_points = 0 where id = p_id;
  end if;

  if p_status = 'active' and v_row.status = 'paused' then
    v_need := greatest(0, (v_row.slots_total - v_row.slots_taken) * v_row.reward_points);
    if v_need > 0 then
      select points into v_bal from public.profiles where id = auth.uid() for update;
      if coalesce(v_bal, 0) < v_need then raise exception 'not enough points' using errcode = 'P0001'; end if;
      update public.profiles set points = points - v_need, updated_at = now() where id = auth.uid();
      insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
      values (auth.uid(), -v_need, 'reward held (resumed)', 'hold', p_id);
      update public.listings set held_points = v_need where id = p_id;
    end if;
  end if;

  update public.listings set status = p_status, updated_at = now() where id = p_id returning * into v_row;
  return v_row;
end; $function$;

-- ---------------------------------------------------------------- delete
create or replace function public.delete_listing(p_id uuid) returns void
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_row public.listings;
  v_paid integer;
begin
  select * into v_row from public.listings where id = p_id for update;
  if not found then raise exception 'listing not found' using errcode = 'P0001'; end if;
  if v_row.owner_id <> auth.uid() then raise exception 'not allowed' using errcode = '42501'; end if;
  if v_row.is_permanent then raise exception 'permanent listing' using errcode = 'P0001'; end if;
  if v_row.slots_taken >= v_row.slots_total then
    raise exception 'listing already paid' using errcode = 'P0001';
  end if;
  if v_row.held_points > 0 then
    -- only what the owner paid: the rest of the hold is the platform's cover (sql/hold_cover.sql)
    v_paid := least(v_row.held_points, public.listing_paid_points(p_id));
    if v_paid > 0 then
      update public.profiles set points = points + v_paid, updated_at = now() where id = auth.uid();
      insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
      values (auth.uid(), v_paid, 'hold refunded', 'refund', p_id);
    end if;
  end if;
  delete from public.listings where id = p_id;
end; $function$;
