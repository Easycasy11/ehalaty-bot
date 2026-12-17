-- The translation tool keeps a per-member daily character count, so one person
-- cannot spend the provider's whole free allowance for the day. Nothing is paid
-- and no points are involved; the row simply resets by being a new day.
create table if not exists public.bot_translate_usage (
  user_id uuid not null references public.profiles(id) on delete cascade,
  used_on date not null,
  chars int not null default 0,
  primary key (user_id, used_on)
);
