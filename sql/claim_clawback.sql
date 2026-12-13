-- Clawback for members who took the reward and then left the channel/group.
-- The listing owner reports it from the bot; the reward comes back to the owner,
-- capped by whatever the member still has (balances never go negative).
alter table public.claims add column if not exists left_reported_at timestamptz;
alter table public.claims add column if not exists left_reported_by uuid references public.profiles(id);
alter table public.claims add column if not exists clawback_points integer not null default 0;

create or replace function public.report_member_left(p_claim uuid, p_reporter uuid)
returns integer
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_claim public.claims;
  v_listing public.listings;
  v_points integer;
  v_amount integer;
begin
  select * into v_claim from public.claims where id = p_claim for update;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;

  select * into v_listing from public.listings where id = v_claim.listing_id;
  if not found then raise exception 'listing missing' using errcode = 'P0001'; end if;
  if v_listing.owner_id <> p_reporter then
    raise exception 'not your listing' using errcode = '42501';
  end if;
  -- only a reward that was actually paid can be clawed back
  if v_claim.status <> 'confirmed' then
    raise exception 'this member has no paid reward on this listing' using errcode = 'P0001';
  end if;
  -- once per claim
  if v_claim.left_reported_at is not null then
    raise exception 'already reported' using errcode = 'P0001';
  end if;

  select greatest(coalesce(points, 0), 0) into v_points
    from public.profiles where id = v_claim.claimant_id for update;
  v_amount := least(greatest(v_listing.reward_points, 0), coalesce(v_points, 0));

  if v_amount > 0 then
    update public.profiles set points = points - v_amount, updated_at = now()
     where id = v_claim.claimant_id;
    insert into public.points_ledger (user_id, claim_id, listing_id, delta, reason, kind)
    values (v_claim.claimant_id, v_claim.id, v_listing.id, -v_amount, 'left after reward', 'clawback');

    update public.profiles set points = points + v_amount, updated_at = now()
     where id = v_listing.owner_id;
    insert into public.points_ledger (user_id, claim_id, listing_id, delta, reason, kind)
    values (v_listing.owner_id, v_claim.id, v_listing.id, v_amount, 'clawback refund', 'clawback_return');
  end if;

  update public.claims
     set left_reported_at = now(), left_reported_by = p_reporter, clawback_points = v_amount
   where id = p_claim;

  return v_amount;
end;
$fn$;
