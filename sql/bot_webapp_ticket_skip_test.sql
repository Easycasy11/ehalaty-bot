-- A test account's ticket is not something the owner should be paged about.
-- The seeded sampleuser accounts are flagged is_test (sql/bot_test_accounts.sql),
-- so the queue the bot reads skips them; their tickets stay in the table and
-- still count against the member's own three-open limit.

create or replace function public.bot_tickets_due(p_limit integer default 20)
returns table (user_id uuid, member_code integer, display_name text, open_count integer,
               newest text, kinds text)
language sql security definer set search_path to 'public'
as $fn$
  select t.user_id, p.member_code, p.display_name,
         count(*)::int as open_count,
         max(t.body) as newest,
         string_agg(distinct t.kind, ',') as kinds
    from public.bot_webapp_ticket t
    join public.profiles p on p.id = t.user_id
   where t.closed_at is null and t.notified_at is null
     and not coalesce(p.is_test, false)
   group by 1, 2, 3
   order by min(t.created_at)
   limit greatest(1, p_limit);
$fn$;
