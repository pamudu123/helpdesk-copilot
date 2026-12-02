-- Watched Jira issues ("Watch a Jira fix", CONTRACTS.md §8b).
-- One row per user and issue: what the issue looked like when the user started watching (or last
-- marked it seen). The web compares it with the live Jira record on page load; no background jobs.
-- Additive and idempotent so it can be applied to an existing database.

create table if not exists app.watch (
  user_id            uuid not null default auth.uid() references app.app_user(id) on delete cascade,
  issue_key          text not null,
  seen_status        text,
  seen_fix_versions  text[] not null default '{}',
  seen_release_date  date,
  created_at         timestamptz not null default now(),
  seen_at            timestamptz not null default now(),
  primary key (user_id, issue_key)
);

alter table app.watch enable row level security;

-- Own rows only; a watch can only be created for an issue the user may read.
drop policy if exists own_read on app.watch;
drop policy if exists own_insert on app.watch;
drop policy if exists own_update on app.watch;
drop policy if exists own_delete on app.watch;
create policy own_read   on app.watch for select to authenticated using (user_id = auth.uid());
create policy own_insert on app.watch for insert to authenticated
  with check (user_id = auth.uid() and app.can_see('jira', issue_key));
create policy own_update on app.watch for update to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid() and app.can_see('jira', issue_key));
create policy own_delete on app.watch for delete to authenticated using (user_id = auth.uid());

grant select, insert, update, delete on app.watch to authenticated;
