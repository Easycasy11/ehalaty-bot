-- The signup reward also waits for the member's first approved task.
--
-- Mohamed's decision (2026-12-19): a new member starts at 0 points, and the
-- starter balance lands the first time one of their claims is confirmed — the
-- same moment the referral bonus to whoever invited them is paid. That makes
-- the notice the bot sends a new member true: the reward is earned by doing a
-- task, not by opening a link.
--
-- Nothing already credited is touched: every existing profile is marked as
-- already paid by the one-time backfill, guarded by a settings row so a later
-- migrate run never marks a genuinely unpaid member as paid.

alter table public.profiles add column if not exists starter_paid_at timestamptz;

do $blk$
begin
  if not exists (select 1 from public.app_settings where key = 'starter_pending_since') then
    update public.profiles set starter_paid_at = created_at where starter_paid_at is null;
    insert into public.app_settings (key, value)
      values ('starter_pending_since', (extract(epoch from now()))::bigint)
      on conflict (key) do nothing;
  end if;
end $blk$;

-- Pays one member's starter balance, once. Returns the points paid, 0 when
-- there was nothing to pay.
create or replace function public.bot_pay_starter(p_user uuid)
returns integer
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_row public.profiles;
  v_amount integer := coalesce(public.setting('starter_points'), 0);
begin
  select * into v_row from public.profiles where id = p_user for update;
  if not found or v_row.starter_paid_at is not null then return 0; end if;
  if v_amount <= 0 then return 0; end if;

  update public.profiles set points = points + v_amount, starter_paid_at = now(), updated_at = now()
   where id = p_user;
  insert into public.points_ledger (user_id, delta, reason, kind)
    values (p_user, v_amount, 'starter balance', 'starter');
  return v_amount;
end;
$fn$;

-- Signup: the profile is created with no points and no ledger row.
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_code text := nullif(upper(trim(new.raw_user_meta_data->>'invite_code')), '');
begin
  insert into public.profiles (id, display_name, telegram_username, points, pending_invite_code)
  values (
    new.id,
    coalesce(nullif(new.raw_user_meta_data->>'display_name', ''), split_part(coalesce(new.email,'member'), '@', 1)),
    nullif(new.raw_user_meta_data->>'telegram_username', ''),
    0,
    v_code
  )
  on conflict (id) do nothing;

  perform public.claim_referral(new.id);

  return new;
end;
$fn$;

-- One confirmation pays both sides: the member's starter balance and, when
-- they came through a link, the inviter's referral bonus.
create or replace function public.bot_referral_on_claim()
returns trigger
language plpgsql
security definer
set search_path to 'public'
as $fn$
begin
  perform public.bot_pay_starter(new.claimant_id);
  perform public.bot_pay_referral(new.claimant_id);
  return new;
end;
$fn$;

revoke all on function public.bot_pay_starter(uuid) from public, anon, authenticated;
grant execute on function public.bot_pay_starter(uuid) to postgres;

select count(*) filter (where starter_paid_at is null) as starter_pending,
       count(*) filter (where starter_paid_at is not null) as starter_paid
  from public.profiles;
