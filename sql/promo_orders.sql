-- Paid promotion packages: a visitor orders "we show your channel to N members",
-- pays manually (USDT or whatever the admin says), and the admin confirms.
-- No automatic money: the bot only carries the order and the decisions.
create table if not exists public.promo_orders (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references public.profiles(id) on delete set null,
  channel_name text not null,
  channel_link text not null,
  package_size integer not null,
  price_usd integer not null,
  contact text,
  status text not null default 'pending' check (status in ('pending','approved','paid','rejected')),
  reject_reason text,
  note text,
  created_at timestamptz not null default now(),
  reviewed_at timestamptz,
  reviewed_by uuid,
  paid_at timestamptz,
  admin_notified_at timestamptz,
  customer_notified_at timestamptz
);
create index if not exists promo_orders_status_idx on public.promo_orders (status, created_at desc);

alter table public.promo_orders enable row level security;
drop policy if exists promo_orders_insert_own on public.promo_orders;
create policy promo_orders_insert_own on public.promo_orders for insert to authenticated
  with check (user_id = auth.uid());
drop policy if exists promo_orders_select_own on public.promo_orders;
create policy promo_orders_select_own on public.promo_orders for select to authenticated
  using (user_id = auth.uid() or public.is_admin(auth.uid()));
grant select, insert on public.promo_orders to authenticated;

insert into public.app_settings (key, value) values
  ('promo_price_100', 5), ('promo_price_500', 20), ('promo_price_1000', 35)
on conflict (key) do nothing;
insert into public.app_settings (key, value, text_value) values
  ('promo_payment_instructions', 0,
   'الدفع يدوي: حوّل المبلغ على محفظة USDT (شبكة TRC20) وهنبعتلك العنوان، وبعدها ابعت صورة التحويل وهنأكد الطلب.')
on conflict (key) do nothing;

create or replace function public.promo_package_price(p_size integer)
returns integer language sql stable security definer set search_path to 'public' as $fn$
  select coalesce((select value from public.app_settings where key = 'promo_price_' || p_size), 0);
$fn$;

create or replace function public.create_promo_order(
  p_channel_name text, p_channel_link text, p_package integer, p_contact text default null)
returns public.promo_orders
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_row public.promo_orders;
  v_price integer;
begin
  if auth.uid() is null then raise exception 'not signed in' using errcode = '42501'; end if;
  if p_package is null or p_package not in (100, 500, 1000) then
    raise exception 'unknown package' using errcode = 'P0001';
  end if;
  if coalesce(btrim(p_channel_name), '') = '' then raise exception 'channel name is required' using errcode = 'P0001'; end if;
  if coalesce(btrim(p_channel_link), '') = '' then raise exception 'channel link is required' using errcode = 'P0001'; end if;
  v_price := public.promo_package_price(p_package);
  if coalesce(v_price, 0) <= 0 then raise exception 'package price is not set' using errcode = 'P0001'; end if;
  insert into public.promo_orders (user_id, channel_name, channel_link, package_size, price_usd, contact)
  values (auth.uid(), left(btrim(p_channel_name), 120), left(btrim(p_channel_link), 300), p_package, v_price,
          nullif(left(btrim(coalesce(p_contact, '')), 200), ''))
  returning * into v_row;
  return v_row;
end; $fn$;

create or replace function public.set_promo_order_status(p_id uuid, p_status text, p_reason text default null)
returns public.promo_orders
language plpgsql security definer set search_path to 'public'
as $fn$
declare v_row public.promo_orders;
begin
  if not (public.is_admin(auth.uid()) or public.is_service_role()) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if p_status not in ('pending','approved','paid','rejected') then
    raise exception 'unknown status' using errcode = 'P0001';
  end if;
  select * into v_row from public.promo_orders where id = p_id for update;
  if not found then raise exception 'order not found' using errcode = 'P0001'; end if;
  if p_status = 'paid' and v_row.status not in ('approved', 'paid') then
    raise exception 'order was not approved yet' using errcode = 'P0001';
  end if;
  update public.promo_orders
     set status = p_status,
         reject_reason = case when p_status = 'rejected' then nullif(btrim(coalesce(p_reason, '')), '') else null end,
         reviewed_at = now(),
         reviewed_by = auth.uid(),
         paid_at = case when p_status = 'paid' then now() else paid_at end,
         customer_notified_at = case when p_status = 'pending' then null else customer_notified_at end
   where id = p_id
  returning * into v_row;
  return v_row;
end; $fn$;

-- what the bot has to tell people: new orders for the admin, decisions for the customer
create or replace function public.promo_orders_to_notify()
returns table (id uuid, user_id uuid, channel_name text, channel_link text, package_size integer,
               price_usd integer, contact text, status text, admin_notified_at timestamptz,
               customer_notified_at timestamptz, created_at timestamptz, reject_reason text)
language sql security definer set search_path to 'public' as $fn$
  select o.id, o.user_id, o.channel_name, o.channel_link, o.package_size, o.price_usd, o.contact,
         o.status, o.admin_notified_at, o.customer_notified_at, o.created_at, o.reject_reason
    from public.promo_orders o
   where (o.status = 'pending' and o.admin_notified_at is null)
      or (o.status in ('approved', 'rejected', 'paid') and o.customer_notified_at is null)
   order by o.created_at
   limit 20;
$fn$;

create or replace function public.mark_promo_notified(p_id uuid, p_side text)
returns void language plpgsql security definer set search_path to 'public' as $fn$
begin
  if p_side = 'admin' then
    update public.promo_orders set admin_notified_at = now() where id = p_id;
  else
    update public.promo_orders set customer_notified_at = now() where id = p_id;
  end if;
end; $fn$;

revoke all on function public.create_promo_order(text, text, integer, text) from public, anon;
revoke all on function public.set_promo_order_status(uuid, text, text) from public, anon;
revoke all on function public.promo_orders_to_notify() from public, anon, authenticated;
revoke all on function public.mark_promo_notified(uuid, text) from public, anon, authenticated;
grant execute on function public.create_promo_order(text, text, integer, text) to authenticated;
grant execute on function public.set_promo_order_status(uuid, text, text) to authenticated;
grant execute on function public.promo_orders_to_notify() to postgres;
grant execute on function public.mark_promo_notified(uuid, text) to postgres;
