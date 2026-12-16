-- One row per member per broadcast campaign, so a re-run never messages the
-- same person twice and a member who blocked the bot is never tried again.
create table if not exists public.bot_broadcast_log (
  id bigserial primary key,
  campaign text not null,
  user_id uuid not null,
  telegram_id bigint,
  status text not null,             -- sent | blocked | failed
  error text,
  created_at timestamptz not null default now(),
  unique (campaign, user_id)
);
create index if not exists bot_broadcast_log_campaign_idx
  on public.bot_broadcast_log (campaign, status);
create index if not exists bot_broadcast_log_blocked_idx
  on public.bot_broadcast_log (user_id) where status = 'blocked';

alter table public.bot_broadcast_log enable row level security;
revoke all on public.bot_broadcast_log from public, anon, authenticated;
grant all on public.bot_broadcast_log to postgres;

select campaign, status, count(*) from public.bot_broadcast_log group by 1, 2 order by 1, 2;
