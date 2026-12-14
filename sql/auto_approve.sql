-- 24h auto-approval: if the listing owner does not review a pending claim in
-- time, the claim is approved automatically with the site's own approve_claim(),
-- so the member is paid from the reward that is already held for it.
-- Runs from the bot's existing sweep thread; the website shares the same rows.

insert into public.app_settings (key, value) values ('auto_approve_hours', 24)
on conflict (key) do nothing;

create or replace function public.auto_approve_due_claims(p_hours integer default null, p_limit integer default 50)
returns table (claim_id uuid, listing_id uuid, claimant_id uuid, owner_id uuid, reward_points integer, title text)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_hours integer := coalesce(p_hours, nullif(public.setting('auto_approve_hours'), 0), 24);
  v_claim public.claims;
  r record;
begin
  -- Stand in for the system, the same way the bot's other wrappers do.
  perform set_config('request.jwt.claim.role', 'service_role', true);
  perform set_config('request.jwt.claims', json_build_object('role', 'service_role')::text, true);

  for r in
    select c.id, c.listing_id, c.claimant_id, l.owner_id, l.reward_points, l.title
      from public.claims c
      join public.listings l on l.id = c.listing_id
     where c.status = 'pending_review'
       and c.created_at <= now() - make_interval(hours => greatest(1, v_hours))
       -- only when the reward for this slot is still held (paused listings
       -- refunded the hold, so they wait until they are resumed)
       and l.held_points >= l.reward_points
     order by c.created_at
     limit greatest(1, p_limit)
     for update of c skip locked
  loop
    begin
      v_claim := public.approve_claim(r.id);
      claim_id := r.id;
      listing_id := r.listing_id;
      claimant_id := r.claimant_id;
      owner_id := r.owner_id;
      reward_points := r.reward_points;
      title := r.title;
      return next;
    exception when others then
      -- one bad claim never stops the sweep, and approve_claim() itself
      -- refuses anything that is no longer pending, so nothing pays twice
      raise warning 'auto approve failed for claim %: %', r.id, sqlerrm;
    end;
  end loop;
end; $fn$;

revoke all on function public.auto_approve_due_claims(integer, integer) from public, anon, authenticated;
grant execute on function public.auto_approve_due_claims(integer, integer) to postgres;
