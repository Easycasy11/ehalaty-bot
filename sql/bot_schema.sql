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
returns public.listings language plpgsql security definer set search_path = public as $$
declare
  v_cost integer := public.setting('publish_cost');
  v_bal integer;
  v_row public.listings;
  v_active integer;
begin
  if not public.is_service_role() then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  if p_user is null then
    raise exception 'missing user' using errcode = 'P0001';
  end if;
  if exists (select 1 from public.profiles where id = p_user and is_banned) then
    raise exception 'banned' using errcode = '42501';
  end if;
  if p_title is null or char_length(btrim(p_title)) < 2 then
    raise exception 'name too short' using errcode = 'P0001';
  end if;
  if p_ref is null or char_length(btrim(p_ref)) < 3 then
    raise exception 'link too short' using errcode = 'P0001';
  end if;
  if p_action is null or char_length(btrim(p_action)) < 2 then
    raise exception 'description too short' using errcode = 'P0001';
  end if;
  if not public.is_admin(p_user) then
    select count(*) into v_active from public.listings where owner_id = p_user and status = 'active';
    if v_active >= public.setting('max_listings_per_member') then
      raise exception 'listing limit reached' using errcode = 'P0001';
    end if;
  end if;
  select points into v_bal from public.profiles where id = p_user for update;
  if v_bal is null then raise exception 'profile missing' using errcode = 'P0001'; end if;
  if v_bal < v_cost + coalesce(p_reward, 0) then
    raise exception 'not enough points' using errcode = 'P0001';
  end if;
  update public.profiles set points = points - (v_cost + coalesce(p_reward, 0)), updated_at = now()
   where id = p_user;
  insert into public.listings (owner_id, type, title, telegram_ref, required_action, reward_points, status, held_points)
  values (p_user, p_type, btrim(p_title), btrim(p_ref), btrim(p_action), coalesce(p_reward, 0), 'active', coalesce(p_reward, 0))
  returning * into v_row;
  if v_cost > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (p_user, -v_cost, 'publish fee', 'fee', v_row.id);
  end if;
  if coalesce(p_reward, 0) > 0 then
    insert into public.points_ledger (user_id, delta, reason, kind, listing_id)
    values (p_user, -coalesce(p_reward, 0), 'reward held', 'hold', v_row.id);
  end if;
  return v_row;
end;
$$;

select (select count(*) from information_schema.tables where table_name = 'bot_links') as table_ok,
       (select count(*) from pg_proc where proname = 'bot_create_listing') as fn_ok;
