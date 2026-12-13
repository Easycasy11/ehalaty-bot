-- Automatic clawback: when @EhalatyaiBot is an admin in the listing's channel,
-- the worker checks every member who was paid and claws back anyone who left.
alter table public.listings add column if not exists chat_id bigint;
alter table public.listings add column if not exists bot_is_admin boolean not null default false;
alter table public.listings add column if not exists chat_checked_at timestamptz;
alter table public.listings add column if not exists chat_check_note text;
alter table public.claims add column if not exists left_report_source text;

drop function if exists public.report_member_left(uuid, uuid);

create or replace function public.report_member_left(p_claim uuid, p_reporter uuid default null, p_source text default 'owner')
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
  v_source text := coalesce(nullif(trim(p_source), ''), 'owner');
begin
  select * into v_claim from public.claims where id = p_claim for update;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;

  select * into v_listing from public.listings where id = v_claim.listing_id;
  if not found then raise exception 'listing missing' using errcode = 'P0001'; end if;

  if v_source <> 'auto' and v_listing.owner_id <> p_reporter then
    raise exception 'not your listing' using errcode = '42501';
  end if;
  if v_claim.status <> 'confirmed' then
    raise exception 'this member has no paid reward on this listing' using errcode = 'P0001';
  end if;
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
     set left_reported_at = now(),
         left_reported_by = case when v_source = 'auto' then null else p_reporter end,
         clawback_points = v_amount,
         left_report_source = v_source
   where id = p_claim;

  return v_amount;
end;
$fn$;

-- one row per listing whose channel the bot can police
create or replace function public.listings_to_watch()
returns table (listing_id uuid, owner_id uuid, chat_id bigint, telegram_ref text, title text)
language sql
security definer
set search_path to 'public'
as $fn$
  select l.id, l.owner_id, l.chat_id, l.telegram_ref, l.title
    from public.listings l
   where l.bot_is_admin = true
     and l.chat_id is not null
     and (l.chat_checked_at is null or l.chat_checked_at < now() - interval '6 hours')
     and exists (
       select 1 from public.claims c
        where c.listing_id = l.id and c.status = 'confirmed' and c.left_reported_at is null
     );
$fn$;

create or replace function public.bot_set_chat_status(p_listing uuid, p_chat bigint, p_admin boolean, p_note text)
returns void language sql security definer set search_path to 'public' as $fn$
  update public.listings
     set chat_id = p_chat, bot_is_admin = coalesce(p_admin, false),
         chat_checked_at = now(), chat_check_note = p_note
   where id = p_listing;
$fn$;

-- the reward itself is still paid at most once per claim; a clawback row may sit next to it
drop index if exists public.points_ledger_one_payout_per_claim_user;
create unique index points_ledger_one_payout_per_claim_user
  on public.points_ledger (claim_id, user_id)
  where claim_id is not null and kind in ('reward', 'reward_out');
