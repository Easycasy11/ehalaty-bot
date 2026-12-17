-- The weather tool keeps each member's place, with its coordinates, so the
-- choice survives a restart. Any city in the world can be stored, not only the
-- Egyptian fast picks. One row per member, no points involved.
create table if not exists public.bot_weather (
  user_id uuid primary key references public.profiles(id) on delete cascade,
  city text not null,
  lat double precision,
  lon double precision,
  updated_at timestamptz not null default now()
);
