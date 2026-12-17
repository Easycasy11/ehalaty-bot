-- Test accounts are marked, never deleted.
--
-- On 2026-12-16 a seeding/load run created 71 profiles named
-- sampleuser00xx@gmail.com between 19:03 and 19:13 UTC. They are ordinary rows
-- and must keep working if anyone signs in with one, so they are flagged
-- instead of removed, and every count that describes real members skips them.
--
-- Nothing else changes: points, claims, bot links and listings are untouched.

alter table public.profiles add column if not exists is_test boolean not null default false;

create index if not exists profiles_is_test_idx on public.profiles (is_test);

-- Exactly the seeded accounts: that name pattern inside the ten minutes they
-- were all created in. Re-running changes nothing.
update public.profiles
   set is_test = true
 where not is_test
   and display_name ilike 'sampleuser%@gmail.com'
   and created_at >= '2026-12-16 19:00:00+00'
   and created_at <  '2026-12-16 19:20:00+00';

-- The numbers anyone should read: real members, with test accounts kept apart.
create or replace function public.bot_account_counts()
returns table (profiles_total bigint, real_members bigint, test_accounts bigint,
               real_bot_members bigint, test_bot_members bigint)
language sql security definer set search_path to 'public'
as $fn$
  select (select count(*) from public.profiles),
         (select count(*) from public.profiles where not is_test),
         (select count(*) from public.profiles where is_test),
         (select count(*) from public.bot_links b join public.profiles p on p.id = b.user_id
           where not p.is_test),
         (select count(*) from public.bot_links b join public.profiles p on p.id = b.user_id
           where p.is_test);
$fn$;
revoke all on function public.bot_account_counts() from public, anon, authenticated;
grant execute on function public.bot_account_counts() to postgres;

select real_members, test_accounts, real_bot_members, test_bot_members from public.bot_account_counts();
