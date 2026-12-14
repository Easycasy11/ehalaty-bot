-- Telegram bot support: link a Telegram user to a site account, and let the bot
-- create a listing with exactly the site's economics (fee + reward hold).
-- Nothing here changes the website: the site never reads bot_links.

create table if not exists public.bot_links (
  telegram_id bigint primary key,
  user_id uuid not null references public.profiles(id) on delete cascade,
  telegram_username text,
  created_at timestamptz not null default now()
);

alter table public.bot_links enable row level security;
revoke all on public.bot_links from anon, authenticated;

create index if not exists bot_links_user_idx on public.bot_links (user_id);

create or replace function public.bot_create_listing(
  p_user uuid, p_type public.listing_type, p_title text, p_ref text, p_action text, p_reward integer)
returns public.listings
language plpgsql security definer set search_path = 'public'
as $fn$
declare
  v_row public.listings;
begin
  -- The bot talks to Postgres directly, so there is no JWT on the connection.
  -- Stand in for the member: the site's own create_listing() then applies every
  -- rule (fee, reward hold, listing cap, ban) exactly as it does on the website.
  if p_user is null or not exists (select 1 from public.profiles where id = p_user) then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;

  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_user::text, true);
  perform set_config('request.jwt.claims',
    json_build_object('role', 'service_role', 'sub', p_user)::text, true);

  v_row := public.create_listing(p_type, p_title, p_ref, p_action, p_reward);
  return v_row;
end;
$fn$;

select (select count(*) from information_schema.tables where table_name = 'bot_links') as table_ok,
       (select count(*) from pg_proc where proname = 'bot_create_listing') as fn_ok;
