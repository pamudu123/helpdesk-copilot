-- PROPOSED (deployment): least-privilege login roles for the deployed services, so `agent` and
-- `sources` stop connecting as `postgres`. Apply on Supabase only; the local devdb keeps using
-- `postgres`. See docs/DEPLOYMENT_PLAN.md (F7).
--
-- Roles are created WITHOUT a password. Set one per role yourself in the Supabase SQL editor
-- (never commit it):
--   alter role sources_svc with password '<generate>';
--   alter role agent_svc   with password '<generate>';
-- Then use them in the transaction-pooler URL, e.g.
--   postgresql://sources_svc.<project-ref>:<password>@<pooler-host>:6543/postgres

-- ---------------------------------------------------------------------------
-- sources_svc: every user query runs as `authenticated` (SET LOCAL ROLE) so RLS decides.
-- ---------------------------------------------------------------------------
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'sources_svc') then
    create role sources_svc login noinherit;
  end if;
end $$;

-- Needed for `SET LOCAL ROLE authenticated` (Database.as_user).
grant authenticated to sources_svc;

-- Demo control "edit a Jira issue" (sources/rest.py `_jira_edit`) runs as the service itself.
grant usage on schema jira to sources_svc;
grant select, update on jira.issue to sources_svc;
create policy sources_svc_demo_edit on jira.issue for all to sources_svc using (true) with check (true);

-- ---------------------------------------------------------------------------
-- agent_svc: LangGraph checkpoints in schema `langgraph`, and inserts into app.run_log.
-- ---------------------------------------------------------------------------
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'agent_svc') then
    create role agent_svc login;
  end if;
end $$;

-- Postgres 16+: creating a schema owned by another role needs SET ROLE rights on it.
grant agent_svc to postgres;
create schema if not exists langgraph authorization agent_svc;
-- agent/persistence.py runs `create schema if not exists langgraph` at start-up, which checks
-- the CREATE privilege on the database before it sees that the schema exists.
grant create on database postgres to agent_svc;

-- Transaction-mode pooler connections cannot carry a per-connection search_path, so the role
-- defaults to the checkpoint schema (agent/persistence.py checkpoint_pool_kwargs).
alter role agent_svc set search_path = langgraph, public;

grant usage on schema app to agent_svc;
grant insert on app.run_log to agent_svc;
create policy agent_svc_insert on app.run_log for insert to agent_svc with check (true);
