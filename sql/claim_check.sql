-- Automatic check of a claim against Telegram, recorded on the claim itself.
--
-- When a member sends a proof for a channel or group ad, the bot asks Telegram
-- (getChatMember) whether the member is really there, and stores the answer with
-- its time and the chat it was checked in. The owner sees it as evidence instead
-- of a screenshot, and a claim the check found the member missing goes to a human
-- (the owner and the admin) instead of the 24h auto-approval.
--
-- check_status: 'member' | 'not_member' | 'unknown'
--   unknown = Telegram gave no answer (the bot is not an administrator there);
--   nothing is recorded then, and the proof stays exactly what it was: a photo.
--
-- verify_auto_pay stays 0 until Mohamed decides whether a passing check should be
-- paid on the spot. With 1, a claim the check passed is approved immediately with
-- the same approve_claim() the owner's own button uses.

alter table public.claims add column if not exists check_status text;
alter table public.claims add column if not exists check_at timestamptz;
alter table public.claims add column if not exists check_chat text;
alter table public.claims add column if not exists check_detail text;

insert into public.app_settings (key, value) values ('verify_auto_pay', 0)
on conflict (key) do nothing;

-- The bot records the verdict it got from Telegram. Only the bot calls this.
create or replace function public.bot_claim_check(
  p_claim uuid,
  p_status text,
  p_chat text default null,
  p_detail text default null
)
returns public.claims
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_row public.claims;
  v_status text := lower(coalesce(btrim(p_status), ''));
begin
  if v_status not in ('member', 'not_member', 'unknown') then
    raise exception 'bad check status: %', p_status using errcode = 'P0001';
  end if;
  update public.claims
     set check_status = v_status,
         check_at = now(),
         check_chat = nullif(btrim(coalesce(p_chat, '')), ''),
         check_detail = nullif(btrim(coalesce(p_detail, '')), '')
   where id = p_claim
   returning * into v_row;
  if not found then raise exception 'claim not found' using errcode = 'P0001'; end if;
  return v_row;
end; $fn$;

-- Pay a claim the check passed, without waiting for the owner: the same
-- approve_claim() the owner's button runs, so the hold, the ledger and the
-- notification rules are identical.
create or replace function public.auto_approve_claim_now(p_claim uuid)
returns public.claims
language plpgsql security definer set search_path to 'public'
as $fn$
begin
  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role')::text, true);
  return public.approve_claim(p_claim);
end; $fn$;

-- The 24h sweep must never pay a claim the check found the member missing:
-- a human decides those.
create or replace function public.auto_approve_due_claims(p_hours integer default null, p_limit integer default 50)
returns table (claim_id uuid, listing_id uuid, claimant_id uuid, owner_id uuid, reward_points integer, title text)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_hours integer := coalesce(p_hours, nullif(public.setting('auto_approve_hours'), 0), 24);
  v_claim public.claims;
  r record;
begin
  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role')::text, true);

  for r in
    select c.id, c.listing_id, c.claimant_id, l.owner_id, l.reward_points, l.title
      from public.claims c
      join public.listings l on l.id = c.listing_id
     where c.status = 'pending_review'
       and c.created_at <= now() - make_interval(hours => greatest(1, v_hours))
       and coalesce(c.check_status, '') <> 'not_member'
       and l.held_points >= l.reward_points
     order by c.created_at
     limit greatest(1, p_limit)
     for update of c skip locked
  loop
    begin
      v_claim := public.approve_claim(r.id);
      claim_id := r.id;
      listing_id := r.listing_id;
      claimant_id := r.claimant_id;
      owner_id := r.owner_id;
      reward_points := r.reward_points;
      title := r.title;
      return next;
    exception when others then
      raise warning 'auto approve failed for claim %: %', r.id, sqlerrm;
    end;
  end loop;
end; $fn$;

revoke all on function public.bot_claim_check(uuid, text, text, text) from public, anon, authenticated;
revoke all on function public.auto_approve_claim_now(uuid) from public, anon, authenticated;
revoke all on function public.auto_approve_due_claims(integer, integer) from public, anon, authenticated;
grant execute on function public.bot_claim_check(uuid, text, text, text) to postgres;
grant execute on function public.auto_approve_claim_now(uuid) to postgres;
grant execute on function public.auto_approve_due_claims(integer, integer) to postgres;
