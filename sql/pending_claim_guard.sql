-- A listing with a claim waiting for review cannot be paused or deleted: pausing
-- would refund the held reward and deleting would drop the claim, so the member
-- who did the work would lose it. The owner reviews the claim first.
create or replace function public.listing_has_pending_claim(p_listing uuid)
returns boolean language sql security definer set search_path to 'public' as $fn$
  select exists (select 1 from public.claims c
                  where c.listing_id = p_listing and c.status = 'pending_review');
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
