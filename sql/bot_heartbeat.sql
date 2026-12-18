-- A beat a minute from the running poller. This is the only honest answer to
-- "is a worker serving members right now": a log page can stall and a session
-- listing can miss a pooled connection, but a row written a minute ago cannot.
create table if not exists bot_heartbeat (
    id text primary key,
    started_at timestamptz not null default now(),
    last_beat timestamptz not null default now()
);

create index if not exists bot_heartbeat_last_beat_idx on bot_heartbeat (last_beat desc);
