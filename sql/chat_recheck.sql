-- A listing published before the bot became an admin in its channel/group stays
-- flagged bot_is_admin = false forever, because listings_to_watch() only looks at
-- listings that are already flagged. This returns the ones worth asking Telegram
-- about again, so adding the bot as an admin starts the automatic check by itself.
create or replace function public.listings_to_recheck()
returns table (id uuid, owner_id uuid, telegram_ref text, title text, type public.listing_type)
language sql
security definer
set search_path to 'public'
as $fn$
  select l.id, l.owner_id, l.telegram_ref, l.title, l.type
    from public.listings l
   where l.bot_is_admin = false
     and l.type in ('group', 'channel')
     and l.status <> 'paused'
     and l.telegram_ref is not null
     and (l.chat_checked_at is null or l.chat_checked_at < now() - interval '6 hours')
   order by l.chat_checked_at nulls first
   limit 20;
$fn$;

revoke all on function public.listings_to_recheck() from public, anon, authenticated;
grant execute on function public.listings_to_recheck() to postgres;
