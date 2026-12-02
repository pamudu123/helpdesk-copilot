-- PROPOSED (indexer builder) — not applied. Lets the indexer index restricted ServiceNow work notes safely.
--
-- Problem: intel.hybrid_search decides visibility of a ServiceNow chunk with
--   app.can_see('servicenow', coalesce(parent_id, record_id))
-- which checks only the case's customer. A chunk built from a restricted work note
-- (servicenow.journal.restricted = true, readable only with tag sn:restricted) would therefore be
-- returned, with its content, to every user who can see the case (e.g. Alice for CUST-001).
-- Likewise intel.links_for shows link evidence whenever the caller can see both ends, so a link whose
-- only evidence is a restricted note would leak the note's text.
--
-- MVP decision (in force without this migration): the indexer does NOT index restricted notes and
-- does NOT derive explicit links from them. This migration is what would let both be switched on.
--
-- Change: an optional access tag per chunk and per link; both functions require the caller to hold it.

alter table intel.chunk add column if not exists access_tag text;          -- null = no extra entitlement
alter table intel.record_link add column if not exists access_tag text;    -- set when evidence comes only from restricted text

create or replace function intel.hybrid_search(
  q_embedding  extensions.vector(384),
  q_text       text,
  k            integer default 10,
  p_sources    text[] default array['servicenow', 'jira', 'sharepoint'],
  p_exclude_ids text[] default '{}',
  p_include_other_customers boolean default true
) returns table (
  source text, record_type text, record_id text, parent_id text, chunk_id text, title text, product text,
  version text, snippet text, visible boolean, score double precision, vector_rank integer, text_rank integer
)
language sql stable security definer set search_path = intel, extensions, app, public as $$
  with
  candidates as (
    select c.*,
           app.can_see(c.source, coalesce(case when c.source = 'servicenow' then coalesce(c.parent_id, c.record_id) end, c.record_id)) as vis
    from intel.chunk c
    where c.source = any (p_sources)
      and not (c.record_id = any (p_exclude_ids))
      and not (coalesce(c.parent_id, '') = any (p_exclude_ids))
      and (c.access_tag is null or app.has_tag(c.access_tag))      -- NEW: restricted chunks need the tag
  ),
  vec as (
    select id, row_number() over (order by embedding <=> q_embedding) as r
    from candidates
    where q_embedding is not null and embedding is not null
    order by embedding <=> q_embedding
    limit greatest(k * 8, 50)
  ),
  txt as (
    select id, row_number() over (order by ts_rank_cd(content_tsv, q) desc) as r
    from candidates, websearch_to_tsquery('english', coalesce(q_text, '')) q
    where q_text is not null and q_text <> '' and content_tsv @@ q
    order by ts_rank_cd(content_tsv, q) desc
    limit greatest(k * 8, 50)
  ),
  fused as (
    select coalesce(v.id, t.id) as id,
           coalesce(1.0 / (60 + v.r), 0) + coalesce(1.0 / (60 + t.r), 0) as score,
           v.r::int as vector_rank, t.r::int as text_rank
    from vec v full outer join txt t on t.id = v.id
  ),
  ranked as (
    select c.*, f.score, f.vector_rank, f.text_rank,
           row_number() over (partition by c.source, coalesce(c.parent_id, c.record_id) order by f.score desc) as per_record
    from fused f join candidates c on c.id = f.id
    where c.vis or (p_include_other_customers and c.source = 'servicenow' and c.public_summary is not null
                    and c.access_tag is null)
  )
  select r.source, r.record_type,
         case when r.vis then r.record_id else null end,
         case when r.vis then r.parent_id else null end,
         r.id,
         case when r.vis then r.title else null end,
         r.product, r.version,
         case when r.vis then left(r.content, 600) else r.public_summary end,
         r.vis, r.score, r.vector_rank, r.text_rank
  from ranked r
  where r.per_record = 1
  order by r.score desc
  limit k
$$;

create or replace function intel.links_for(p_source text, p_record_id text)
returns table (
  link_id bigint, direction text, other_source text, other_id text, other_visible boolean, link_type text,
  status text, confidence numeric, evidence jsonb, method text
)
language sql stable security definer set search_path = intel, app, public as $$
  select l.link_id,
         case when l.from_source = p_source and l.from_id = p_record_id then 'out' else 'in' end,
         case when l.from_source = p_source and l.from_id = p_record_id then l.to_source else l.from_source end,
         case when app.can_see(o.src, o.rid) then o.rid end,
         app.can_see(o.src, o.rid),
         l.link_type, l.status, l.confidence,
         case when app.can_see(o.src, o.rid) then l.evidence else '{}'::jsonb end,
         l.method
  from intel.record_link l
  cross join lateral (
    select case when l.from_source = p_source and l.from_id = p_record_id then l.to_source else l.from_source end as src,
           case when l.from_source = p_source and l.from_id = p_record_id then l.to_id else l.from_id end as rid
  ) o
  where app.can_see(p_source, p_record_id)
    and ((l.from_source = p_source and l.from_id = p_record_id) or (l.to_source = p_source and l.to_id = p_record_id))
    and l.status <> 'rejected'
    and (l.access_tag is null or app.has_tag(l.access_tag))            -- NEW
  order by l.confidence desc nulls last
$$;

-- Indexer follow-up once applied: emit restricted-note chunks with access_tag = 'sn:restricted' (no
-- public_summary), and set record_link.access_tag = 'sn:restricted' for explicit links whose only
-- evidence is a restricted note. Also needed in sources: get_links/search_all already go through these
-- functions, so no change there.
