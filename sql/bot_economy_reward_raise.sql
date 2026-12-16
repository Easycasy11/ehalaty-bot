-- Raise the reward on one owner's active listings to a new value, keeping the
-- people count exactly as it is (slots_total and slots_taken are not touched).
-- The extra hold comes out of the owner's balance in one transaction: either
-- every listing moves or nothing does.
--
-- held_points stays equal to (slots_total - slots_taken) * reward_points, the
-- same rule create_listing uses, so approve/reject/refund keep working.
create or replace function public.bot_raise_listing_reward(p_owner uuid, p_new_reward integer)
returns table(listing_id uuid, old_reward integer, new_reward integer, slots_left integer, extra_hold integer)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  r record;
  v_extra integer := 0;
  v_bal integer;
begin
  if p_owner is null or not exists (select 1 from public.profiles where id = p_owner) then
    raise exception 'profile missing' using errcode = 'P0001';
  end if;
  if coalesce(p_new_reward, 0) < coalesce(public.setting('min_reward'), 0) then
    raise exception 'reward below minimum' using errcode = 'P0001';
  end if;

  select coalesce(sum((p_new_reward - l.reward_points)
                      * greatest(0, l.slots_total - l.slots_taken)), 0)
    into v_extra
    from public.listings l
   where l.owner_id = p_owner
     and l.status = 'active'
     and l.reward_points < p_new_reward;

  if v_extra <= 0 then
    return;
  end if;

  select points into v_bal from public.profiles where id = p_owner for update;
  if coalesce(v_bal, 0) < v_extra then
    raise exception 'not enough points: need % have %', v_extra, coalesce(v_bal, 0) using errcode = 'P0001';
  end if;

  update public.profiles set points = points - v_extra where id = p_owner;

  for r in select l.id, l.reward_points, l.slots_total, l.slots_taken
             from public.listings l
            where l.owner_id = p_owner
              and l.status = 'active'
              and l.reward_points < p_new_reward
            order by l.created_at loop
    update public.listings
       set reward_points = p_new_reward,
           held_points = greatest(0, r.slots_total - r.slots_taken) * p_new_reward,
           updated_at = now()
     where id = r.id;
    listing_id := r.id;
    old_reward := r.reward_points;
    new_reward := p_new_reward;
    slots_left := greatest(0, r.slots_total - r.slots_taken);
    extra_hold := slots_left * (p_new_reward - r.reward_points);
    return next;
  end loop;
end; $fn$;
revoke all on function public.bot_raise_listing_reward(uuid, integer) from public, anon, authenticated;
grant execute on function public.bot_raise_listing_reward(uuid, integer) to postgres;
