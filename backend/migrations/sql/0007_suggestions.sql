-- M2 step 7.4: suggestions found in documents (section 10.1 step 3, decision 0017).

-- Only materials, consumable tools and machines can be suggested. Never people, labour rates or
-- wages (rule 9): the application checks this too, and this is the backstop.
alter table suggestions add constraint suggestions_target_kinds
  check (target_kind in ('material', 'consumable_tool', 'machine'));
-- The pending list and "is the same suggestion already waiting?"
create index suggestions_pending on suggestions (org_id, created_at) where answer is null;

-- Looking for suggestions is a third job in the reading queue, after the type is known.
alter table document_reads
  add column suggest_tries int not null default 0 check (suggest_tries >= 0),
  add column suggested_at timestamptz,
  add column suggest_cut boolean not null default false;

drop index document_reads_due;
create index document_reads_due on document_reads (next_try_at)
  where state in ('waiting', 'reading') or (state = 'read' and suggested_at is null);

-- As in 0006, plus:
--   suggest:   read, type known and not CAD or drawing, text found, not looked at yet, fewer
--              than 3 tries, not claimed in the last p_stale
-- Documents read before this migration are looked at too.
create or replace function reading_claim(p_stale interval)
returns table (org_id uuid, file_id uuid, job text)
language plpgsql security definer set search_path = public, pg_temp as $$
#variable_conflict use_column
begin
  insert into document_reads (org_id, file_id)
    select distinct a.org_id, a.file_id from assets a
    where a.kind = 'document' and a.file_id is not null
      and not exists (select 1 from document_reads r
                      where r.org_id = a.org_id and r.file_id = a.file_id)
  on conflict do nothing;

  return query
  with next as (
    select r.org_id, r.file_id,
           case when r.state <> 'read' then 'read'
                when r.recognised_type is null then 'recognise'
                else 'suggest' end as job
    from document_reads r
    where r.next_try_at <= now()
      and (r.state = 'waiting'
           or (r.state = 'reading' and r.claimed_at < now() - p_stale)
           or (r.state = 'read' and r.recognised_type is null and r.recognise_tries < 3
               and (r.claimed_at is null or r.claimed_at < now() - p_stale))
           or (r.state = 'read' and r.recognised_type is not null
               and r.recognised_type not in ('cad', 'drawing') and r.blocks is not null
               and r.suggested_at is null and r.suggest_tries < 3
               and (r.claimed_at is null or r.claimed_at < now() - p_stale)))
    order by r.next_try_at, r.created_at
    limit 1
    for update skip locked
  )
  update document_reads r
     set state = case when next.job = 'read' then 'reading' else r.state end,
         claimed_at = now()
    from next
   where r.org_id = next.org_id and r.file_id = next.file_id
  returning r.org_id, r.file_id, next.job;
end $$;
