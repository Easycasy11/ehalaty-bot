-- The API key the owner sends through the bot chat. It is one row, it is never
-- selected for display, and row level security keeps it out of reach of the
-- anon/authenticated roles: only the bot's own service connection reads it.
create table if not exists public.bot_ai_key (
    id smallint primary key default 1,
    provider text not null default 'unknown',
    api_key text not null,
    updated_at timestamptz not null default now(),
    last_used_at timestamptz,
    last_ok_at timestamptz,
    last_error text,
    error_at timestamptz,
    constraint bot_ai_key_single_row check (id = 1)
);

alter table public.bot_ai_key enable row level security;
