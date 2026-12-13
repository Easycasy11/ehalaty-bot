-- Bot referral attribution: a Telegram deep link (t.me/<bot>?start=<code>)
-- lands here. The site's own claim_referral() does the real work (unique
-- invitee, daily cap, ledger entry), so both channels share one ledger.
create or replace function public.bot_attribute_referral(p_user uuid, p_code text)
returns text
language plpgsql
security definer
set search_path to 'public'
as $fn$
declare
  v_code text := upper(nullif(trim(coalesce(p_code, '')), ''));
  v_ok boolean;
begin
  if v_code is null then return 'no_code'; end if;
  if not exists (select 1 from public.profiles where id = p_user) then return 'no_user'; end if;
  if exists (select 1 from public.referrals where invitee_id = p_user) then return 'already'; end if;

  update public.profiles set pending_invite_code = v_code where id = p_user;
  perform public.claim_referral(p_user);

  select exists (select 1 from public.referrals where invitee_id = p_user) into v_ok;
  return case when v_ok then 'ok' else 'ignored' end;
end;
$fn$;
