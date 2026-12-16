-- «TOP»: the partner channels the owner recommends, shown as a section in the bot.
-- Idempotent: safe to run on every deploy (see .github/workflows/migrate.yml).
create table if not exists public.bot_top_channels (
  id bigserial primary key,
  title text not null,
  handle text,
  link text not null,
  description text,
  sort_order integer not null default 100,
  hidden boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create unique index if not exists bot_top_channels_link_key
  on public.bot_top_channels (lower(link));
create index if not exists bot_top_channels_order_idx
  on public.bot_top_channels (sort_order, id);

-- the first partner channel, added once
insert into public.bot_top_channels (title, handle, link, description, sort_order)
select 'Easy Cash', '@Easycash26', 'https://t.me/Easycash26', 'قناة إحالاتي الرسمية', 10
 where not exists (
   select 1 from public.bot_top_channels where lower(link) = lower('https://t.me/Easycash26')
 );

select id, title, handle, link, sort_order, hidden
  from public.bot_top_channels order by sort_order, id;
