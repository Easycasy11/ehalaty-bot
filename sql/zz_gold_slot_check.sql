-- A one-off proof that «ذهبي» really gets one extra place, run and rolled back.
--
-- Everything below happens inside one transaction that ends in ROLLBACK, so no
-- row survives: the test profile, its fifty finished ads, its fifty accepted
-- tasks and the ad it publishes are all gone when psql closes the file. The
-- proof is the NOTICE line the migration log prints.
--
-- Expected: tasks=50 level=gold asked=10 slots_total=11 held=11000 paid_hold=10000
-- (the owner pays for ten places; the eleventh is platform cover).

begin;

insert into public.profiles (id, display_name, is_test, points, invite_code, language)
values ('00000000-0000-4000-8000-00000000beef', 'zz test gold verify (rolled back)', true,
        5000000, 'ZZGOLDTEST', 'ar');

insert into public.listings (owner_id, type, title, telegram_ref, required_action,
                             reward_points, status, held_points, slots_total, slots_taken)
select '00000000-0000-4000-8000-00000000beef', 'channel', 'zz test ' || g,
       'https://t.me/zztest', 'zz', 0, 'completed', 0, 1, 1
  from generate_series(1, 50) g;

insert into public.claims (listing_id, claimant_id, status, reviewed_at, proof_text)
select l.id, '00000000-0000-4000-8000-00000000beef', 'confirmed', now(), 'zz'
  from public.listings l
 where l.owner_id = '00000000-0000-4000-8000-00000000beef'
   and l.title like 'zz test %';

do $do$
declare
  v_tasks  integer;
  v_level  text;
  v_row    public.listings;
  v_paid   integer;
begin
  v_tasks := public.bot_member_tasks('00000000-0000-4000-8000-00000000beef');
  v_level := public.bot_member_level_of('00000000-0000-4000-8000-00000000beef');
  v_row := public.bot_create_listing('00000000-0000-4000-8000-00000000beef', 'channel',
                                     'zz gold slot check', 'https://t.me/zztest', 'zz', 1000, 10);
  select coalesce(-sum(delta), 0) into v_paid
    from public.points_ledger
   where listing_id = v_row.id and kind = 'hold';
  raise notice 'RESULT tasks=% level=% asked=10 slots_total=% held=% paid_hold=%',
    v_tasks, v_level, v_row.slots_total, v_row.held_points, v_paid;
end;
$do$;

rollback;
