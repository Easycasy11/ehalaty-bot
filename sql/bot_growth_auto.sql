-- Growth automation: one channel post a day, and one nudge two days after a
-- member joins if they have invited nobody.
--
-- Both switches start at 0: nothing goes out until the copy is approved, and
-- turning them on is one row in app_settings, no deploy.

create table if not exists public.bot_channel_posts (
  post_date date primary key,
  kind text not null,
  chat_id bigint,
  message_id bigint,
  created_at timestamptz not null default now()
);

-- One row per member, ever: the primary key is what makes the nudge once-only.
create table if not exists public.bot_nudges (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  sent_at timestamptz not null default now()
);

insert into public.app_settings (key, value, text_value) values ('autopost_enabled', 0, null)
  on conflict (key) do nothing;
insert into public.app_settings (key, value, text_value) values ('nudge_enabled', 0, null)
  on conflict (key) do nothing;
insert into public.app_settings (key, value, text_value) values ('autopost_channel', 0, '@Easycash26')
  on conflict (key) do nothing;

select key, value, text_value from public.app_settings
 where key in ('autopost_enabled', 'nudge_enabled', 'autopost_channel') order by key;
