-- Members whose Telegram blocked the bot: a send comes back 403 "bot was
-- blocked by the user", so the bot cannot tell them anything. The row is shown
-- once on their balance screen with a button that opens the bot, and removed the
-- moment a message goes through again. No points, no money.
create table if not exists public.bot_notify_off (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  blocked_at timestamptz not null default now()
);
