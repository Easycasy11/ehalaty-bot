-- The site's admin screen calls public.admin_stats(), so its numbers live here.
-- Test accounts (profiles flagged is_test) must not be counted as members:
-- total_users, users_today and referred_users now skip them, and the same
-- numbers for test accounts are returned as their own keys, ready for the admin
-- screen to show apart from the real members.
--
-- Everything else in the function is unchanged: the admin check, the visits
-- counters, the caller's own referral numbers, and its grants.

create or replace function public.admin_stats()
returns json
language plpgsql
security definer
set search_path to 'public'
as $function$
declare
  v_today date := (now() at time zone 'Africa/Cairo')::date;
  v_me uuid := auth.uid();
begin
  if not public.is_admin(v_me) then
    raise exception 'not allowed' using errcode = '42501';
  end if;
  return json_build_object(
    'total_users', (select count(*) from public.profiles where not is_test),
    'users_today', (select count(*) from public.profiles p
                     where not p.is_test and (p.created_at at time zone 'Africa/Cairo')::date = v_today),
    'visits_total', (select count(*) from public.site_visits),
    'visits_today', (select count(*) from public.site_visits v where (v.created_at at time zone 'Africa/Cairo')::date = v_today),
    'referred_users', (select count(*) from public.profiles p where p.referred_by is not null and not p.is_test),
    'test_accounts', (select count(*) from public.profiles where is_test),
    'test_accounts_today', (select count(*) from public.profiles p
                             where p.is_test and (p.created_at at time zone 'Africa/Cairo')::date = v_today),
    'my_referrals_total', (select count(*) from public.referrals r where r.inviter_id = v_me),
    'my_referrals_today', (select count(*) from public.referrals r where r.inviter_id = v_me and (r.created_at at time zone 'Africa/Cairo')::date = v_today),
    'my_referral_points', (select coalesce(sum(r.bonus), 0) from public.referrals r where r.inviter_id = v_me),
    'my_referral_points_today', (select coalesce(sum(r.bonus), 0) from public.referrals r where r.inviter_id = v_me and (r.created_at at time zone 'Africa/Cairo')::date = v_today),
    'referral_cap', (select value from public.app_settings where key = 'referral_cap'),
    'referral_bonus', (select value from public.app_settings where key = 'referral_bonus'),
    'since', (select min(created_at) from public.site_visits)
  );
end;
$function$;
