-- Economy minimums, round 2 (16 Dec 2026):
--   1. a task reward is at least 1000 points (min_reward)
--   2. a listing needs at least 10 people (min_slots), so the cheapest
--      listing is 10 * 1000 + publish_cost = 10,010 points
-- Both numbers live in app_settings so the website and the bot read the same
-- values. Existing listings are not touched here: create_listing reads the
-- minimums only when a listing is created, so old rows keep their own reward
-- and slot count, and editing a listing never re-checks them.

insert into public.app_settings (key, value) values ('min_reward', 1000)
  on conflict (key) do update set value = excluded.value;
insert into public.app_settings (key, value) values ('min_slots', 10)
  on conflict (key) do update set value = excluded.value;

-- ---------------------------------------------------------------- bot publish
-- Same wrapper as before, plus the people-per-listing minimum. The check sits
-- here (not inside create_listing) so the website can still publish a
-- single-place listing; only the bot enforces the new floor.
create or replace function public.bot_create_listing(
  p_user uuid, p_type public.listing_type, p_title text, p_ref text, p_action text, p_reward integer, p_slots integer default 1)
returns public.listings
language plpgsql security definer set search_path to 'public'
as $function$
declare
  v_row public.listings;
  v_min_slots integer := greatest(1, coalesce(public.setting('min_slots'), 1));
begin
  if p_user is null or not exists (select 1 from public.profiles where id = p_user) then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;
  if coalesce(p_slots, 0) < v_min_slots then
    raise exception 'slots below minimum' using errcode = 'P0001';
  end if;
  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claim.sub', p_user::text, true);
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role', 'sub', p_user)::text, true);
  v_row := public.create_listing(p_type, p_title, p_ref, p_action, p_reward, p_slots);
  return v_row;
end; $function$;
revoke all on function public.bot_create_listing(uuid, public.listing_type, text, text, text, integer, integer) from public, anon, authenticated;
grant execute on function public.bot_create_listing(uuid, public.listing_type, text, text, text, integer, integer) to postgres;

select key, value from public.app_settings
 where key in ('min_reward', 'min_slots', 'publish_cost') order by key;
