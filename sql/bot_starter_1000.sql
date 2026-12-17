-- The welcome balance for a brand-new signup: 1000 points, from now on only.
--
-- Nothing here touches an existing member: the setting is read when an account
-- is created, so only accounts created after this row changes get 1000. No
-- balance is rewritten and nothing is backfilled.

insert into public.app_settings (key, value) values ('starter_points', 1000)
  on conflict (key) do update set value = 1000;

select key, value from public.app_settings where key = 'starter_points';
