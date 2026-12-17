-- A short, stable number every member can say out loud: "add 500 points to
-- member 1042". It is a label only. Everything inside the bot keeps using the
-- profile id and the Telegram user id, so points, the ledger and claims are
-- untouched.
--
-- The number comes from a sequence, never from count(*)+1: a sequence never
-- hands out the same value twice, even after a member is deleted, so an old
-- number can never point at a different person later.
create sequence if not exists public.member_code_seq start with 1001 increment by 1;

alter table public.profiles add column if not exists member_code integer;

-- the members who are already here get their number once, in this same run
update public.profiles
   set member_code = nextval('public.member_code_seq')
 where member_code is null;

-- a new member takes the next number inside the insert that creates the row
alter table public.profiles alter column member_code set default nextval('public.member_code_seq');
alter table public.profiles alter column member_code set not null;

create unique index if not exists profiles_member_code_key on public.profiles (member_code);

alter sequence public.member_code_seq owned by public.profiles.member_code;
