-- Paid promo packages: the customer has to be able to see that a decision was
-- made, even when their account has no Telegram link (the bot can only message
-- people who started it).
--
-- promo_my_updates() lists the decided orders the customer has not looked at
-- yet; promo_mark_seen() stamps them once the site has shown them. Both run as
-- the signed-in customer and never touch anyone else's rows.

alter table public.promo_orders add column if not exists customer_seen_at timestamptz;
create index if not exists promo_orders_unseen_idx
  on public.promo_orders (user_id, customer_seen_at) where customer_seen_at is null;

create or replace function public.promo_my_updates()
returns table (id uuid, channel_name text, package_size integer, price_usd integer,
               status text, reject_reason text, decided_at timestamptz)
language sql security definer set search_path to 'public'
as $fn$
  select o.id, o.channel_name, o.package_size, o.price_usd, o.status, o.reject_reason,
         coalesce(o.reviewed_at, o.paid_at, o.created_at) as decided_at
    from public.promo_orders o
   where o.user_id = auth.uid()
     and o.status in ('approved', 'rejected', 'paid')
     and o.customer_seen_at is null
   order by coalesce(o.reviewed_at, o.paid_at, o.created_at) desc
   limit 20;
$fn$;

create or replace function public.promo_mark_seen(p_ids uuid[] default null)
returns integer
language plpgsql security definer set search_path to 'public'
as $fn$
declare v_n integer := 0;
begin
  if auth.uid() is null then raise exception 'not signed in' using errcode = '42501'; end if;
  update public.promo_orders
     set customer_seen_at = now()
   where user_id = auth.uid()
     and customer_seen_at is null
     and status in ('approved', 'rejected', 'paid')
     and (p_ids is null or id = any(p_ids));
  get diagnostics v_n = row_count;
  return v_n;
end;
$fn$;

grant execute on function public.promo_my_updates() to authenticated;
grant execute on function public.promo_mark_seen(uuid[]) to authenticated;

select count(*) filter (where customer_seen_at is null and status in ('approved','rejected','paid')) as unseen_now,
       count(*) as orders
  from public.promo_orders;
