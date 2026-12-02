-- Case Intelligence MVP — core schema, access model and row-level security.
-- Runs on Supabase and on the local devdb (after supabase/local/00_supabase_compat.sql).
--
-- Schemas
--   app         demo users, their access, run log
--   servicenow  mock ServiceNow (customers, cases, journal)
--   jira        mock Jira (projects, versions, issues, comments, links)
--   sharepoint  mock SharePoint (sites, documents)
--   intel       secondary path: search chunks, record links, category map
--
-- Access rule: services connect as a privileged role, then per request run
--   SET LOCAL ROLE authenticated;
--   SELECT set_config('request.jwt.claims', '{"sub":"<user uuid>","role":"authenticated"}', true);
-- so row-level security below decides what each user can read.

create extension if not exists vector with schema extensions;

create schema if not exists app;
create schema if not exists servicenow;
create schema if not exists jira;
create schema if not exists sharepoint;
create schema if not exists intel;

-- ---------------------------------------------------------------------------
-- app: users and access
-- ---------------------------------------------------------------------------

create table app.app_user (
  id            uuid primary key,
  email         text not null unique,
  display_name  text not null,
  title         text not null,
  role          text not null check (role in ('support_engineer', 'l3_engineer', 'team_lead'))
);

-- Customers whose cases (and customer documents) the user may read.
create table app.user_customer (
  user_id     uuid not null references app.app_user(id) on delete cascade,
  customer_id text not null,
  primary key (user_id, customer_id)
);

-- Extra entitlements. Known tags:
--   sn:restricted   read restricted ServiceNow work notes
--   jira:<PROJECT>  read issues in a restricted Jira project (e.g. jira:SEC)
--   sp:restricted   read restricted SharePoint documents
create table app.user_tag (
  user_id uuid not null references app.app_user(id) on delete cascade,
  tag     text not null,
  primary key (user_id, tag)
);

-- Assignment groups a user belongs to (used for team-lead scoping in analytics).
create table app.user_group (
  user_id    uuid not null references app.app_user(id) on delete cascade,
  group_name text not null,
  primary key (user_id, group_name)
);

-- One row per agent run, written by the agent service (service connection, not RLS).
create table app.run_log (
  id            bigint generated always as identity primary key,
  user_id       uuid,
  thread_id     text,
  question      text,
  started_at    timestamptz not null default now(),
  duration_ms   integer,
  first_event_ms integer,
  tool_calls    integer,
  tokens_in     integer,
  tokens_out    integer,
  secondary_path boolean,
  status        text,
  detail        jsonb
);

-- Helper functions (security definer so RLS policies can read the access tables).
create or replace function app.has_tag(p_tag text) returns boolean
language sql stable security definer set search_path = app as $$
  select exists (select 1 from app.user_tag where user_id = auth.uid() and tag = p_tag)
$$;

create or replace function app.can_see_customer(p_customer text) returns boolean
language sql stable security definer set search_path = app as $$
  select exists (select 1 from app.user_customer where user_id = auth.uid() and customer_id = p_customer)
$$;

-- ---------------------------------------------------------------------------
-- servicenow
-- ---------------------------------------------------------------------------

create table servicenow.customer (
  id      text primary key,            -- CUST-001
  name    text not null,
  tier    text not null,               -- Gold | Silver | Bronze
  region  text not null
);

create table servicenow.case (
  number            text primary key,   -- CS0012345
  sys_id            uuid not null default gen_random_uuid(),
  customer_id       text not null references servicenow.customer(id),
  contact_name      text,
  contact_email     text,
  product           text not null,      -- Portal | Billing | Reporting
  version           text not null,      -- 8.2.1
  category          text,               -- raw, inconsistent on purpose
  subcategory       text,
  priority          text not null check (priority in ('P1', 'P2', 'P3', 'P4')),
  state             text not null check (state in ('New', 'In Progress', 'On Hold', 'Resolved', 'Closed')),
  assignment_group  text not null,
  assigned_to       text,
  short_description text not null,
  description       text,
  resolution_code   text,
  resolution_notes  text,
  opened_at         timestamptz not null,
  resolved_at       timestamptz,
  closed_at         timestamptz,
  sla_due_at        timestamptz,
  sla_breached      boolean not null default false,
  csat              smallint check (csat between 1 and 5),
  duplicate_of      text,
  updated_at        timestamptz not null
);
create index on servicenow.case (customer_id);
create index on servicenow.case (product, version);
create index on servicenow.case (opened_at);
create index case_fts on servicenow.case using gin (
  to_tsvector('english', coalesce(short_description, '') || ' ' || coalesce(description, '') || ' ' || coalesce(resolution_notes, ''))
);

-- Comments (customer-visible) and work notes (internal). restricted = only sn:restricted users.
create table servicenow.journal (
  id          bigint generated always as identity primary key,
  case_number text not null references servicenow.case(number) on delete cascade,
  kind        text not null check (kind in ('comment', 'work_note')),
  restricted  boolean not null default false,
  author      text not null,
  body        text not null,
  created_at  timestamptz not null
);
create index on servicenow.journal (case_number, created_at);
create index journal_fts on servicenow.journal using gin (to_tsvector('english', body));

-- ---------------------------------------------------------------------------
-- jira
-- ---------------------------------------------------------------------------

create table jira.project (
  key        text primary key,          -- PORT | BILL | REP | SEC
  name       text not null,
  restricted boolean not null default false
);

create table jira.version (
  project_key  text not null references jira.project(key),
  name         text not null,            -- 8.2.3
  release_date date,
  released     boolean not null default false,
  primary key (project_key, name)
);

create table jira.issue (
  key              text primary key,      -- PORT-4821
  project_key      text not null references jira.project(key),
  issue_type       text not null check (issue_type in ('Bug', 'Story', 'Task', 'Epic')),
  summary          text not null,
  description      text,
  status           text not null,         -- Open | In Progress | In Review | Done | Won't Fix
  priority         text,
  components       text[] not null default '{}',
  labels           text[] not null default '{}',
  affects_versions text[] not null default '{}',
  fix_versions     text[] not null default '{}',
  reporter         text,
  assignee         text,
  created_at       timestamptz not null,
  updated_at       timestamptz not null,
  resolved_at      timestamptz
);
create index on jira.issue (project_key);
create index issue_fts on jira.issue using gin (
  to_tsvector('english', coalesce(summary, '') || ' ' || coalesce(description, ''))
);

create table jira.comment (
  id         bigint generated always as identity primary key,
  issue_key  text not null references jira.issue(key) on delete cascade,
  author     text not null,
  body       text not null,
  created_at timestamptz not null
);
create index on jira.comment (issue_key, created_at);

create table jira.issue_link (
  id        bigint generated always as identity primary key,
  from_key  text not null references jira.issue(key) on delete cascade,
  to_key    text not null references jira.issue(key) on delete cascade,
  link_type text not null check (link_type in ('blocks', 'relates to', 'duplicates', 'is caused by'))
);

-- ---------------------------------------------------------------------------
-- sharepoint
-- ---------------------------------------------------------------------------

create table sharepoint.site (
  id   text primary key,                -- support-kb
  name text not null,
  url  text not null
);

create table sharepoint.document (
  id            text primary key,       -- DOC-0001
  site_id       text not null references sharepoint.site(id),
  library       text not null,
  title         text not null,
  doc_type      text not null check (doc_type in ('runbook', 'release_note', 'solution_design', 'how_to',
                                                  'meeting_notes', 'sow', 'customer_doc', 'wiki')),
  file_name     text not null,
  content       text not null,          -- Markdown body (stands in for extracted file text)
  product       text,
  version_scope text,                   -- e.g. "8.x" or "8.2.0-8.2.2"
  customer_id   text,                   -- set for customer documents
  access_tag    text,                   -- null = everyone; 'sp:restricted' = restricted
  author        text,
  created_at    timestamptz not null,
  modified_at   timestamptz not null
);
create index document_fts on sharepoint.document using gin (
  to_tsvector('english', title || ' ' || content)
);

-- ---------------------------------------------------------------------------
-- intel: secondary path (populated by indexer/, read through functions only)
-- ---------------------------------------------------------------------------

create table intel.chunk (
  id             text primary key,      -- servicenow:CS0012345:0
  source         text not null check (source in ('servicenow', 'jira', 'sharepoint')),
  record_type    text not null,         -- case | journal | issue | comment | document
  record_id      text not null,         -- id the source MCP server understands (case number, issue key, doc id)
  parent_id      text,                  -- e.g. case number for a journal chunk
  customer_id    text,
  product        text,
  version        text,
  title          text,
  content        text not null,         -- masked text
  public_summary text,                  -- masked technical summary safe to show across customers (cases only)
  content_tsv    tsvector generated always as (to_tsvector('english', coalesce(title, '') || ' ' || content)) stored,
  embedding      extensions.vector(384),  -- BAAI/bge-small-en-v1.5 via fastembed
  content_hash   text not null,
  pipeline_ver   text not null,
  updated_at     timestamptz not null default now()
);
create index on intel.chunk (source, record_id);
create index chunk_tsv on intel.chunk using gin (content_tsv);
create index chunk_vec on intel.chunk using hnsw (embedding extensions.vector_cosine_ops);

create table intel.record_link (
  link_id      bigint generated always as identity primary key,
  from_source  text not null,
  from_id      text not null,
  to_source    text not null,
  to_id        text not null,
  link_type    text not null check (link_type in ('references', 'similar_to', 'fixed_by', 'documented_in')),
  status       text not null check (status in ('verified', 'inferred', 'candidate', 'conflicting', 'confirmed', 'rejected')),
  confidence   numeric(4, 3),
  evidence     jsonb not null default '{}',
  method       text not null check (method in ('explicit', 'blocking+semantic', 'user')),
  pipeline_ver text not null,
  created_at   timestamptz not null default now(),
  reviewed_by  uuid,
  reviewed_at  timestamptz,
  unique (from_source, from_id, to_source, to_id, link_type)
);
create index on intel.record_link (from_source, from_id);
create index on intel.record_link (to_source, to_id);

create table intel.category_map (
  source         text not null,
  source_value   text not null,
  standard_value text not null,
  primary key (source, source_value)
);

-- ---------------------------------------------------------------------------
-- Visibility: one function used by policies, check_access tools and intel functions
-- ---------------------------------------------------------------------------

create or replace function app.can_see(p_source text, p_record_id text) returns boolean
language plpgsql stable security definer set search_path = app, servicenow, jira, sharepoint as $$
begin
  if p_source = 'servicenow' then
    return exists (select 1 from servicenow.case c where c.number = p_record_id and app.can_see_customer(c.customer_id));
  elsif p_source = 'jira' then
    return exists (select 1 from jira.issue i join jira.project p on p.key = i.project_key
                   where i.key = p_record_id and (not p.restricted or app.has_tag('jira:' || p.key)));
  elsif p_source = 'sharepoint' then
    return exists (select 1 from sharepoint.document d where d.id = p_record_id
                   and (d.access_tag is null or app.has_tag(d.access_tag))
                   and (d.customer_id is null or app.can_see_customer(d.customer_id)));
  end if;
  return false;
end $$;

-- ---------------------------------------------------------------------------
-- Row-level security
-- ---------------------------------------------------------------------------

alter table app.app_user       enable row level security;
alter table app.user_customer  enable row level security;
alter table app.user_tag       enable row level security;
alter table app.user_group     enable row level security;
alter table app.run_log        enable row level security;
alter table servicenow.customer enable row level security;
alter table servicenow.case     enable row level security;
alter table servicenow.journal  enable row level security;
alter table jira.project        enable row level security;
alter table jira.version        enable row level security;
alter table jira.issue          enable row level security;
alter table jira.comment        enable row level security;
alter table jira.issue_link     enable row level security;
alter table sharepoint.site     enable row level security;
alter table sharepoint.document enable row level security;
alter table intel.chunk         enable row level security;   -- no policies: functions only
alter table intel.record_link   enable row level security;   -- no policies: functions only
alter table intel.category_map  enable row level security;

create policy self_read on app.app_user      for select to authenticated using (id = auth.uid());
create policy self_read on app.user_customer for select to authenticated using (user_id = auth.uid());
create policy self_read on app.user_tag      for select to authenticated using (user_id = auth.uid());
create policy self_read on app.user_group    for select to authenticated using (user_id = auth.uid());

create policy read on servicenow.customer for select to authenticated using (app.can_see_customer(id));
create policy read on servicenow.case     for select to authenticated using (app.can_see_customer(customer_id));
create policy read on servicenow.journal  for select to authenticated using (
  (not restricted or app.has_tag('sn:restricted'))
  and exists (select 1 from servicenow.case c where c.number = case_number and app.can_see_customer(c.customer_id))
);

create policy read on jira.project for select to authenticated using (not restricted or app.has_tag('jira:' || key));
create policy read on jira.version for select to authenticated using (
  exists (select 1 from jira.project p where p.key = project_key and (not p.restricted or app.has_tag('jira:' || p.key)))
);
create policy read on jira.issue for select to authenticated using (
  exists (select 1 from jira.project p where p.key = project_key and (not p.restricted or app.has_tag('jira:' || p.key)))
);
create policy read on jira.comment    for select to authenticated using (app.can_see('jira', issue_key));
create policy read on jira.issue_link for select to authenticated using (app.can_see('jira', from_key) and app.can_see('jira', to_key));

create policy read on sharepoint.site     for select to authenticated using (true);
create policy read on sharepoint.document for select to authenticated using (
  (access_tag is null or app.has_tag(access_tag))
  and (customer_id is null or app.can_see_customer(customer_id))
);

create policy read on intel.category_map for select to authenticated using (true);

-- ---------------------------------------------------------------------------
-- Grants: authenticated may only read
-- ---------------------------------------------------------------------------

grant usage on schema app, servicenow, jira, sharepoint, intel to authenticated;
grant select on all tables in schema app, servicenow, jira, sharepoint to authenticated;
grant select on intel.category_map to authenticated;
revoke select on app.run_log from authenticated;
grant execute on function app.has_tag(text), app.can_see_customer(text), app.can_see(text, text) to authenticated;
