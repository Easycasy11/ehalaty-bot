-- The reward loop from inside Telegram: a member claims a listing and sends proof,
-- the owner approves or rejects, and the site's own functions move the points, so
-- both channels share one ledger and one set of rules.
--
-- These functions take an explicit actor id because the bot talks to Postgres
-- directly (no JWT). They are therefore locked down: only the database owner
-- (the bot's DATABASE_URL role) may execute them, so a signed-in website user
-- cannot call them and pass somebody else's id.

-- ---------------------------------------------------------------- claim
create or replace function public.bot_create_claim(
  p_user uuid, p_listing uuid, p_proof text, p_image text default null)
returns public.claims
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_listing public.listings;
  v_row public.claims;
begin
  if p_user is null then raise exception 'missing user' using errcode = 'P0001'; end if;
  if exists (select 1 from public.profiles where id = p_user and is_banned) then
    raise exception 'banned' using errcode = '42501';
  end if;

  select * into v_listing from public.listings where id = p_listing for update;
  if not found then raise exception 'listing not found' using errcode = 'P0001'; end if;
  if v_listing.status <> 'active' then
    raise exception 'listing not active' using errcode = 'P0001';
  end if;
  if v_listing.owner_id = p_user then
    raise exception 'you cannot claim your own listing' using errcode = 'P0001';
  end if;
  if exists (select 1 from public.claims where listing_id = p_listing and claimant_id = p_user) then
    raise exception 'already claimed' using errcode = 'P0001';
  end if;
  if p_proof is null or char_length(btrim(p_proof)) < 2 then
    raise exception 'proof too short' using errcode = 'P0001';
  end if;

  insert into public.claims (listing_id, claimant_id, proof_text, proof_image_path)
  values (p_listing, p_user, left(btrim(p_proof), 1000), nullif(btrim(coalesce(p_image, '')), ''))
  returning * into v_row;

  return v_row;
end;
$fn$;

-- ---------------------------------------------------------------- approve
-- Pays the reward with the site's own approve_claim(): the same ledger rows, the
-- same "one payout per listing" rule, the same permanent-listing top-up.
create or replace function public.bot_approve_claim(p_claim uuid, p_actor uuid)
returns public.claims
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_claim public.claims;
  v_row public.claims;
begin
  select * into v_claim from public.claims where id = p_claim;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;
  if not exists (select 1 from public.listings l
                  where l.id = v_claim.listing_id and l.owner_id = p_actor) then
    raise exception 'not your listing' using errcode = '42501';
  end if;
  if v_claim.claimant_id = p_actor then
    raise exception 'you cannot review your own claim' using errcode = '42501';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_actor::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_actor)::text, true);

  v_row := public.approve_claim(p_claim);
  return v_row;
end;
$fn$;

-- ---------------------------------------------------------------- reject
create or replace function public.bot_reject_claim(p_claim uuid, p_actor uuid, p_reason text default null)
returns public.claims
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_claim public.claims;
  v_row public.claims;
begin
  select * into v_claim from public.claims where id = p_claim;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;
  if not exists (select 1 from public.listings l
                  where l.id = v_claim.listing_id and l.owner_id = p_actor) then
    raise exception 'not your listing' using errcode = '42501';
  end if;
  if v_claim.claimant_id = p_actor then
    raise exception 'you cannot review your own claim' using errcode = '42501';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_actor::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_actor)::text, true);

  v_row := public.reject_claim(p_claim, p_reason);
  return v_row;
end;
$fn$;

-- ---------------------------------------------------------------- owner edits
-- Name, description and link only: the reward is never editable from the bot,
-- exactly like the website (changing it would move money that is already held).
create or replace function public.bot_update_listing(
  p_id uuid, p_actor uuid, p_title text, p_ref text, p_action text)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_row public.listings;
begin
  if not exists (select 1 from public.listings where id = p_id and owner_id = p_actor) then
    raise exception 'not your listing' using errcode = '42501';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_actor::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_actor)::text, true);

  v_row := public.update_listing(p_id, p_title, p_ref, p_action, null);
  return v_row;
end;
$fn$;

create or replace function public.bot_set_listing_status(p_id uuid, p_actor uuid, p_status public.listing_status)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_row public.listings;
begin
  if not exists (select 1 from public.listings where id = p_id and owner_id = p_actor) then
    raise exception 'not your listing' using errcode = '42501';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_actor::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_actor)::text, true);

  v_row := public.set_listing_status(p_id, p_status);
  return v_row;
end;
$fn$;

-- Deleting a listing returns the reward that is still held, with the site's own
-- delete_listing(): it refuses when a claim on the listing was already paid.
create or replace function public.bot_delete_listing(p_id uuid, p_actor uuid)
returns void
language plpgsql security definer set search_path to 'public'
as $fn$
begin
  if not exists (select 1 from public.listings where id = p_id and owner_id = p_actor) then
    raise exception 'not your listing' using errcode = '42501';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_actor::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_actor)::text, true);

  perform public.delete_listing(p_id);
end;
$fn$;

-- ---------------------------------------------------------------- lock down
revoke all on function public.bot_create_claim(uuid, uuid, text, text) from public, anon, authenticated;
revoke all on function public.bot_approve_claim(uuid, uuid) from public, anon, authenticated;
revoke all on function public.bot_reject_claim(uuid, uuid, text) from public, anon, authenticated;
revoke all on function public.bot_update_listing(uuid, uuid, text, text, text) from public, anon, authenticated;
revoke all on function public.bot_set_listing_status(uuid, uuid, public.listing_status) from public, anon, authenticated;
revoke all on function public.bot_delete_listing(uuid, uuid) from public, anon, authenticated;

grant execute on function public.bot_create_claim(uuid, uuid, text, text) to postgres;
grant execute on function public.bot_approve_claim(uuid, uuid) to postgres;
grant execute on function public.bot_reject_claim(uuid, uuid, text) to postgres;
grant execute on function public.bot_update_listing(uuid, uuid, text, text, text) to postgres;
grant execute on function public.bot_set_listing_status(uuid, uuid, public.listing_status) to postgres;
grant execute on function public.bot_delete_listing(uuid, uuid) to postgres;
