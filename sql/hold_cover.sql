-- Only the points a member actually paid into a listing's hold come back to them.
--
-- A listing's held_points can be bigger than what its owner paid. The 2026-12-16
-- free raise (sql/bot_economy_raise_all.sql) and topup_hold.py raise held_points so
-- the remaining places can still be paid, and charge nobody: that part is the
-- platform's cover. Until this file, pausing or deleting such a listing refunded
-- the whole held_points to the owner's balance, so the platform's cover came back
-- as spendable points. On 2026-12-28, 30 active listings carried 6,322,640 such
-- points (biggest single: 1,476,000).
--
-- listing_paid_points() reads what the owner really paid for one listing from the
-- ledger: the 'reward held' charges minus every hold refund. set_listing_status
-- and delete_listing now refund the smaller of held_points and that number, so a
-- pause or delete can never turn cover into points. The cover itself simply goes
-- away with the hold: no member's balance grows by it.
--
-- The raise and topup scripts need no change: they only move held_points, and the
-- paid part is read from the ledger every time.

create or replace function public.listing_paid_points(p_listing uuid)
returns integer
language sql stable security definer set search_path to 'public'
as $fn$
  select greatest(0, coalesce(-sum(delta), 0))::int
    from public.points_ledger
   where listing_id = p_listing
     and kind in ('hold', 'refund');
$fn$;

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
  if p_status = 'paused' and public.listing_has_pending_claim(p_id) then
    raise exception 'pending claim on this listing' using errcode = 'P0001';
  end if;
  if p_status = 'active' and v_row.status <> 'active' and not public.is_admin(auth.uid()) then
    select count(*) into v_active from public.listings where owner_id = auth.uid() and status = 'active' and id <> p_id;
    if v_active >= public.setting('max_listings_per_member') then raise exception 'listing limit reached' using errcode = 'P0001'; end if;
  end if;

  if p_status = 'paused' and v_row.status = 'active' and v_row.held_points > 0 then
    -- only what the owner paid: the rest of the hold is the platform's cover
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
  if public.listing_has_pending_claim(p_id) then
    raise exception 'pending claim on this listing' using errcode = 'P0001';
  end if;
  if v_row.slots_taken >= v_row.slots_total then
    raise exception 'listing already paid' using errcode = 'P0001';
  end if;
  if v_row.held_points > 0 then
    -- only what the owner paid: the rest of the hold is the platform's cover
    v_paid := least(v_row.held_points, public.listing_paid_points(p_id));
    if v_paid > 0 then
      update public.profiles set points = points + v_paid, updated_at = now() where id = auth.uid();
      insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
      values (auth.uid(), v_paid, 'hold refunded', 'refund', p_id);
    end if;
  end if;
  delete from public.listings where id = p_id;
end; $function$;
