-- The member's language: Arabic (default), English or Russian.
-- NULL means they have not chosen yet, so the bot asks once on /start.
alter table public.profiles add column if not exists language text;
alter table public.profiles drop constraint if exists profiles_language_check;
alter table public.profiles add constraint profiles_language_check
  check (language is null or language in ('ar','en','ru'));
