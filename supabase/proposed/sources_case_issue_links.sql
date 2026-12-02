-- PROPOSAL (sources builder) — optional, not required for the MVP.
--
-- history.cross_source_stats currently runs as the user:
--   servicenow.case (RLS) CROSS JOIN LATERAL intel.links_for('servicenow', c.number) JOIN jira.issue (RLS)
-- That is correct but calls links_for once per visible case (~1 s for 4,000 cases on devdb).
-- This single-pass security-definer function returns the same visible (case, issue, status) pairs
-- and would let the stats query drop the per-case lateral call. Visibility rules are identical:
-- both ends must pass app.can_see, rejected links are excluded.

create or replace function intel.case_issue_links()
returns table (case_number text, issue_key text, link_type text, status text, confidence numeric)
language sql stable security definer set search_path = intel, app, public as $$
  select l.from_id, l.to_id, l.link_type, l.status, l.confidence
  from intel.record_link l
  where l.from_source = 'servicenow' and l.to_source = 'jira'
    and l.link_type in ('references', 'fixed_by')
    and l.status <> 'rejected'
    and app.can_see('servicenow', l.from_id)
    and app.can_see('jira', l.to_id)
$$;

grant execute on function intel.case_issue_links() to authenticated;
