-- A Stars charge we could not credit is real money, and the Actions log that
-- holds its reference expires in days. Keep the reference here until it is
-- settled by hand: one row per charge, written before the member is answered.
create table if not exists public.bot_payment_issues (
    id bigserial primary key,
    telegram_payment_charge_id text not null unique,
    telegram_id bigint,
    package text,
    stars integer,
    provider_payment_charge_id text,
    payload text,
    reason text,
    created_at timestamptz not null default now()
);

create index if not exists bot_payment_issues_created_idx on public.bot_payment_issues (created_at desc);
