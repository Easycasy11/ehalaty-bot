-- Every channel the bot is an admin of, so its chat id is never lost again.
--
-- A private channel has no @username, and Telegram only tells the bot the chat
-- id in a my_chat_member update when it is added, or in a channel_post when the
-- channel posts. Neither update type used to be requested, so the id of a
-- channel Mohamed made the bot admin of was gone. From now on both are
-- requested and every channel the bot sees is written here.

create table if not exists public.bot_channels_seen (
    chat_id bigint primary key,
    title text,
    username text,
    kind text,
    added_at timestamptz not null default now(),
    last_post_at timestamptz
);

create index if not exists bot_channels_seen_added_at_idx
    on public.bot_channels_seen (added_at desc);

select count(*) as channels_seen from public.bot_channels_seen;
