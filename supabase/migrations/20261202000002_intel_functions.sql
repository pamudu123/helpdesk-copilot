-- Secondary path read functions. Users never read intel tables directly; these functions apply
-- visibility and the cross-customer rule, and the history MCP server calls them as the user.

-- Hybrid search: reciprocal-rank fusion of full-text rank and vector rank.
-- Visible records return their masked content. Invisible ServiceNow cases from other customers
-- return only public_summary with customer and title removed (cross-customer rule).
-- Invisible Jira and SharePoint records are dropped.
create or replace function intel.hybrid_search(
  q_embedding  extensions.vector(384),
  q_text       text,
  k            integer default 10,
  p_sources    text[] default array['servicenow', 'jira', 'sharepoint'],
  p_exclude_ids text[] default '{}',
  p_include_other_customers boolean default true
) returns table (
  source       text,
  record_type  text,
  record_id    text,
  parent_id    text,
  chunk_id     text,
  title        text,
  product      text,
  version      text,
  snippet      text,
  visible      boolean,
  score        double precision,
  vector_rank  integer,
  text_rank    integer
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
    where c.vis or (p_include_other_customers and c.source = 'servicenow' and c.public_summary is not null)
  )
  select r.source,
         r.record_type,
         case when r.vis then r.record_id else null end,
         case when r.vis then r.parent_id else null end,
         r.id,
         case when r.vis then r.title else null end,
         r.product,
         r.version,
         case when r.vis then left(r.content, 600) else r.public_summary end,
         r.vis,
         r.score,
         r.vector_rank,
         r.text_rank
  from ranked r
  where r.per_record = 1
  order by r.score desc
  limit k
$$;

-- Similar cases for a case number: uses the stored embedding of the case's main chunk.
create or replace function intel.similar_cases(
  p_case_number text,
  k integer default 10,
  p_include_other_customers boolean default true
) returns table (
  record_id  text,
  title      text,
  product    text,
  version    text,
  snippet    text,
  visible    boolean,
  similarity double precision
)
language sql stable security definer set search_path = intel, extensions, app, servicenow, public as $$
  with q as (
    select embedding from intel.chunk
    where source = 'servicenow' and record_type = 'case' and record_id = p_case_number
    limit 1
  ),
  base as (
    select c.record_id, c.title, c.product, c.version, c.content, c.public_summary,
           app.can_see('servicenow', c.record_id) as vis,
           1 - (c.embedding <=> q.embedding) as similarity
    from intel.chunk c, q
    where c.source = 'servicenow' and c.record_type = 'case'
      and c.record_id <> p_case_number
      and app.can_see('servicenow', p_case_number)          -- caller must be able to see the anchor case
      and not exists (select 1 from servicenow.case d where d.number = c.record_id and d.duplicate_of = p_case_number)
    order by c.embedding <=> q.embedding
    limit k * 4
  )
  select case when vis then record_id end,
         case when vis then title end,
         product, version,
         case when vis then left(content, 600) else public_summary end,
         vis, similarity
  from base
  where vis or (p_include_other_customers and public_summary is not null)
  order by similarity desc
  limit k
$$;

-- Stored links touching a record. The other end is described only if the caller can see it.
create or replace function intel.links_for(p_source text, p_record_id text)
returns table (
  link_id      bigint,
  direction    text,
  other_source text,
  other_id     text,
  other_visible boolean,
  link_type    text,
  status       text,
  confidence   numeric,
  evidence     jsonb,
  method       text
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
  order by l.confidence desc nulls last
$$;

-- Engineer feedback on a link (the only write a user can make). Caller must see both ends.
create or replace function intel.review_link(p_link_id bigint, p_decision text)
returns void
language plpgsql volatile security definer set search_path = intel, app, public as $$
declare l intel.record_link;
begin
  if p_decision not in ('confirmed', 'rejected') then
    raise exception 'decision must be confirmed or rejected';
  end if;
  select * into l from intel.record_link where link_id = p_link_id;
  if not found or not app.can_see(l.from_source, l.from_id) or not app.can_see(l.to_source, l.to_id) then
    raise exception 'link not found';
  end if;
  update intel.record_link
     set status = p_decision, reviewed_by = auth.uid(), reviewed_at = now()
   where link_id = p_link_id;
end $$;

grant execute on function intel.hybrid_search(extensions.vector, text, integer, text[], text[], boolean) to authenticated;
grant execute on function intel.similar_cases(text, integer, boolean) to authenticated;
grant execute on function intel.links_for(text, text) to authenticated;
grant execute on function intel.review_link(bigint, text) to authenticated;
