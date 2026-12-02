-- Answer feedback (thumbs up / down under each finished answer). CONTRACTS.md §9b.
-- Additive only. One rating per (user, answer); the user can change it (upsert on user_message_id).
-- Written by sources POST /feedback as the user (RLS pattern, §4).

create table if not exists app.feedback (
  id              bigint generated always as identity primary key,
  user_id         uuid        not null default auth.uid() references app.app_user(id) on delete cascade,
  thread_id       text        not null check (length(thread_id) between 1 and 200),
  user_message_id text        not null check (length(user_message_id) between 1 and 200),
  question        text        check (question is null or length(question) <= 500),
  rating          text        not null check (rating in ('up', 'down')),
  reasons         text[]      not null default '{}'
                  check (reasons <@ array['wrong_facts', 'missing_information', 'wrong_citation',
                                          'too_slow', 'not_useful', 'other']::text[]),
  comment         text        check (comment is null or length(comment) <= 2000),
  route           text        check (route is null or route in ('quick', 'deep')),
  duration_ms     integer     check (duration_ms is null or duration_ms >= 0),
  created_at      timestamptz not null default now(),
  updated_at      timestamptz not null default now(),
  unique (user_id, user_message_id)
);

create index if not exists feedback_created_at_idx on app.feedback (created_at desc);

alter table app.feedback enable row level security;

drop policy if exists own_read   on app.feedback;
drop policy if exists own_insert on app.feedback;
drop policy if exists own_update on app.feedback;
create policy own_read   on app.feedback for select to authenticated using (user_id = auth.uid());
create policy own_insert on app.feedback for insert to authenticated with check (user_id = auth.uid());
create policy own_update on app.feedback for update to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
-- no delete policy: ratings are changed, not removed

grant select, insert on app.feedback to authenticated;
grant update (rating, reasons, comment, question, route, duration_ms, updated_at) on app.feedback to authenticated;

-- Rating counts by route. security_invoker: a signed-in user sees only their own rows;
-- the service connection / service_role (analytics, later) sees everyone's.
create or replace view app.feedback_summary with (security_invoker = true) as
select coalesce(route, 'unknown')                       as route,
       count(*)                                          as total,
       count(*) filter (where rating = 'up')             as up,
       count(*) filter (where rating = 'down')           as down,
       round(avg(duration_ms))::integer                  as avg_duration_ms,
       max(created_at)                                   as last_at
from app.feedback
group by coalesce(route, 'unknown');

grant select on app.feedback_summary to authenticated, service_role;
