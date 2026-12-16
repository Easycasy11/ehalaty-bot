-- Telegram Stars shop for the bot. One row per paid invoice, keyed by the
-- charge id Telegram hands us, so the same payment can never be credited twice
-- (a repeated successful_payment update, a re-delivered update, or a retry).
create table if not exists public.bot_payments (
  id bigserial primary key,
  user_id uuid not null,
  telegram_id bigint,
  package text not null,
  points integer not null,
  stars integer not null,
  currency text not null default 'XTR',
  telegram_payment_charge_id text not null unique,
  provider_payment_charge_id text,
  payload text,
  raw jsonb,
  created_at timestamptz not null default now()
);
create index if not exists bot_payments_user_idx on public.bot_payments (user_id, created_at desc);
create index if not exists bot_payments_created_idx on public.bot_payments (created_at desc);

alter table public.bot_payments enable row level security;
revoke all on public.bot_payments from public, anon, authenticated;
grant all on public.bot_payments to postgres;

-- Credits the points once. Returns credited=false when that charge id is
-- already in the table (nothing is added a second time).
create or replace function public.bot_credit_stars_payment(
  p_user uuid, p_telegram_id bigint, p_package text, p_points integer, p_stars integer,
  p_charge_id text, p_provider_charge_id text default null, p_payload text default null,
  p_raw jsonb default null)
returns table(credited boolean, balance integer)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_row_id bigint;
  v_balance integer;
begin
  if p_user is null or not exists (select 1 from public.profiles where id = p_user) then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;
  if coalesce(btrim(p_charge_id), '') = '' then
    raise exception 'charge id missing' using errcode = 'P0001';
  end if;
  if coalesce(p_points, 0) <= 0 then
    raise exception 'points must be positive' using errcode = 'P0001';
  end if;

  insert into public.bot_payments (user_id, telegram_id, package, points, stars,
                                   telegram_payment_charge_id, provider_payment_charge_id,
                                   payload, raw)
  values (p_user, p_telegram_id, p_package, p_points, p_stars,
          btrim(p_charge_id), p_provider_charge_id, p_payload, p_raw)
  on conflict (telegram_payment_charge_id) do nothing
  returning id into v_row_id;

  if v_row_id is null then
    select points into v_balance from public.profiles where id = p_user;
    credited := false;
    balance := coalesce(v_balance, 0);
    return next;
    return;
  end if;

  update public.profiles
     set points = coalesce(points, 0) + p_points
   where id = p_user
  returning points into v_balance;

  -- same ledger the task payouts use, so a Stars purchase shows up in the
  -- member's point history next to everything else
  begin
    insert into public.points_ledger (user_id, delta, reason, kind)
    values (p_user, p_points, 'stars ' || p_package, 'stars');
  exception when others then
    raise warning 'bot_credit_stars_payment: ledger row skipped (%): %', p_package, sqlerrm;
  end;

  credited := true;
  balance := coalesce(v_balance, 0);
  return next;
end; $fn$;
revoke all on function public.bot_credit_stars_payment(uuid, bigint, text, integer, integer, text, text, text, jsonb)
  from public, anon, authenticated;
grant execute on function public.bot_credit_stars_payment(uuid, bigint, text, integer, integer, text, text, text, jsonb)
  to postgres;

-- Admin totals: how many purchases, how many Stars, how many points, how many buyers.
create or replace function public.bot_stars_stats()
returns table(payments bigint, stars bigint, points bigint, buyers bigint, last_at timestamptz)
language sql security definer set search_path to 'public'
as $fn$
  select count(*), coalesce(sum(stars), 0), coalesce(sum(points), 0),
         count(distinct user_id), max(created_at)
    from public.bot_payments;
$fn$;
revoke all on function public.bot_stars_stats() from public, anon, authenticated;
grant execute on function public.bot_stars_stats() to postgres;

select count(*) as payments_so_far from public.bot_payments;
