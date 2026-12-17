-- A claim left on an ad that stayed paused for two weeks is closed with a clear
-- message to the claimant. Pausing refunds the reward the ad was holding, so
-- such a claim can never be approved while the ad is paused; leaving it open
-- only tells the member to wait for something that will not happen.
--
-- Rejection goes through public.bot_reject_claim with the ad's own owner as the
-- actor, which is the same path the owner's ❌ button uses: the slot is freed
-- the same way and no points move anywhere. Only claims that are still
-- pending_review and sit on a paused ad are touched, so a second run does
-- nothing, and a claim on an active ad is never selected.
insert into public.app_settings (key, value) values ('stale_paused_claim_days', 14)
on conflict (key) do nothing;

create or replace function public.close_stale_paused_claims(p_days integer default null, p_limit integer default 50)
returns table (claim_id uuid, claimant_id uuid, listing_id uuid, title text, paused_days integer)
language plpgsql security definer set search_path to 'public'
as $fn$
declare
  v_days integer := coalesce(p_days, nullif(public.setting('stale_paused_claim_days'), 0), 14);
  r record;
begin
  for r in
    select c.id, c.claimant_id, l.id as listing_id, l.owner_id, l.title, l.updated_at
      from public.claims c
      join public.listings l on l.id = c.listing_id
     where c.status = 'pending_review'
       and l.status = 'paused'
       and l.updated_at <= now() - make_interval(days => greatest(1, v_days))
     order by c.created_at
     limit greatest(1, p_limit)
  loop
    begin
      perform public.bot_reject_claim(r.id, r.owner_id, 'auto: the ad stayed paused');
      claim_id := r.id;
      claimant_id := r.claimant_id;
      listing_id := r.listing_id;
      title := r.title;
      paused_days := greatest(0, floor(extract(epoch from (now() - r.updated_at)) / 86400))::integer;
      return next;
    exception when others then
      raise warning 'close_stale_paused_claims: claim % stayed open: %', r.id, sqlerrm;
    end;
  end loop;
end;
$fn$;

revoke all on function public.close_stale_paused_claims(integer, integer) from public, anon, authenticated;
grant execute on function public.close_stale_paused_claims(integer, integer) to postgres;
