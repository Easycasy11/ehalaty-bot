-- The referral bonus now waits for the invitee's first approved task.
--
-- Until 2026-12-19 the inviter was paid the moment the invitee opened the bot
-- with the link, which a farm of empty accounts turned into free points. From
-- now on the referral is recorded as pending, and the money moves the first
-- time one of the invitee's claims is approved (the bot's own approve button,
-- the 24h auto-approval sweep, or the website, which all share approve_claim).
--
-- Nothing already credited is touched: every existing referral is marked as
-- paid by the one-time backfill below, guarded by a settings row so a later
-- migrate run never marks a genuinely pending referral as paid.

alter table public.referrals add column if not exists rewarded_at timestamptz;
alter table public.profiles add column if not exists task_notice_at timestamptz;

do $blk$
begin
  if not exists (select 1 from public.app_settings where key = 'referral_pending_since') then
    update public.referrals set rewarded_at = created_at where rewarded_at is null;
    insert into public.app_settings (key, value)
      values ('referral_pending_since', extract(epoch from now())::bigint::text)
      on conflict (key) do nothing;
  end if;
end $blk$;

-- Attribution: the same guards as before, but the bonus is only recorded.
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

  -- pending: no points and no ledger row until the invitee finishes a task
  insert into public.referrals (inviter_id, invitee_id, bonus) values (v_inviter, p_user, v_bonus);
  update public.profiles set referred_by = v_inviter, pending_invite_code = null where id = p_user;
end;
$function$;

-- Pays one pending referral. Returns the points paid, 0 when there was nothing
-- to pay (already paid, no referral, banned inviter, bonus off).
create or replace function public.bot_pay_referral(p_invitee uuid)
returns integer
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_row public.referrals;
  v_inviter uuid;
  v_bonus integer;
begin
  select * into v_row from public.referrals where invitee_id = p_invitee for update;
  if not found or v_row.rewarded_at is not null then return 0; end if;

  v_inviter := v_row.inviter_id;
  -- a merged account is paid on the account it now lives in
  select coalesce(p.merged_into, p.id) into v_inviter
    from public.profiles p where p.id = v_inviter;

  if v_inviter is null then return 0; end if;
  if exists (select 1 from public.profiles where id = v_inviter and coalesce(is_banned, false)) then
    return 0;  -- stays pending: if the ban is lifted it pays then
  end if;

  v_bonus := coalesce(nullif(v_row.bonus, 0), public.setting('referral_bonus'), 0);
  if v_bonus <= 0 then return 0; end if;

  update public.profiles set points = points + v_bonus, updated_at = now() where id = v_inviter;
  insert into public.points_ledger (user_id, delta, reason, kind)
    values (v_inviter, v_bonus, 'referral bonus', 'referral');
  update public.referrals set rewarded_at = now(), bonus = v_bonus where id = v_row.id;
  return v_bonus;
end;
$fn$;

-- Every path that approves a claim ends here: the bot's approve button, the
-- 24h auto-approval sweep and the website all move a claim to 'approved'.
create or replace function public.bot_referral_on_claim()
returns trigger
language plpgsql
security definer
set search_path to 'public'
as $fn$
begin
  perform public.bot_pay_referral(new.claimant_id);
  return new;
end;
$fn$;

drop trigger if exists bot_referral_pay on public.claims;
create trigger bot_referral_pay
  after update of status on public.claims
  for each row
  when (new.status = 'approved' and old.status is distinct from 'approved')
  execute function public.bot_referral_on_claim();

revoke all on function public.bot_pay_referral(uuid) from public, anon, authenticated;
grant execute on function public.bot_pay_referral(uuid) to postgres;

select count(*) filter (where rewarded_at is null) as pending,
       count(*) filter (where rewarded_at is not null) as paid
  from public.referrals;
