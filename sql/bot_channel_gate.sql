-- Forced channel subscription for the bot (the website is not affected).
-- The channel lives in app_settings, so it can be changed without a deploy:
--   gate_enabled (value 1/0)  and  gate_channel (text_value: @username or chat id)
alter table public.app_settings add column if not exists text_value text;

create or replace function public.setting_text(p_key text)
returns text
language sql
stable
security definer
set search_path to 'public'
as $fn$
  select nullif(btrim(coalesce((select text_value from public.app_settings where key = p_key), '')), '');
$fn$;

insert into public.app_settings (key, value, text_value) values ('gate_enabled', 1, null)
  on conflict (key) do update set value = excluded.value;

insert into public.app_settings (key, value, text_value) values ('gate_channel', 0, '@Easycash26')
  on conflict (key) do update set text_value = excluded.text_value;

select key, value, text_value from public.app_settings order by key;
