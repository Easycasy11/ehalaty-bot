-- Raise the reward on every ACTIVE listing to a new value, keeping each
-- listing's people count exactly as it is (slots_total and slots_taken are not
-- touched, so "how many people are left" does not change).
--
-- The owner's instruction on 2026-12-16: this upgrade is free for every listing
-- owner, so nothing is taken from anybody's balance. The extra hold is covered
-- by the platform: held_points is set to (slots_total - slots_taken) * new
-- reward, which is the same rule create_listing uses, so approve / reject /
-- refund keep paying the new reward out of the listing itself.
create or replace function public.bot_raise_all_listing_rewards(p_new_reward integer)
returns table(listing_id uuid, owner_id uuid, old_reward integer, new_reward integer,
              slots_left integer, extra_hold integer)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  r record;
begin
  if coalesce(p_new_reward, 0) < coalesce(public.setting('min_reward'), 0) then
    raise exception 'reward below minimum' using errcode = 'P0001';
  end if;

  for r in select l.id, l.owner_id, l.reward_points, l.slots_total, l.slots_taken
             from public.listings l
            where l.status = 'active'
              and l.reward_points < p_new_reward
            order by l.created_at loop
    update public.listings
       set reward_points = p_new_reward,
           held_points = greatest(0, r.slots_total - r.slots_taken) * p_new_reward,
           updated_at = now()
     where id = r.id;
    listing_id := r.id;
    owner_id := r.owner_id;
    old_reward := r.reward_points;
    new_reward := p_new_reward;
    slots_left := greatest(0, r.slots_total - r.slots_taken);
    extra_hold := slots_left * (p_new_reward - r.reward_points);
    return next;
  end loop;
end; $fn$;
revoke all on function public.bot_raise_all_listing_rewards(integer) from public, anon, authenticated;
grant execute on function public.bot_raise_all_listing_rewards(integer) to postgres;
