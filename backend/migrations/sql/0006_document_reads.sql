-- M2 step 7.3: reading documents (section 10.1). One row per stored document file: where its
-- reading stands, the text the reader returned (customer content: never logged) and the type.
create table document_reads (
  org_id uuid not null references organizations(id),
  file_id uuid not null,
  state text not null default 'waiting'
    check (state in ('waiting', 'reading', 'read', 'unreadable')),
  error text check (error in (
    'unreadable', 'no_text', 'read_timeout', 'read_failed', 'not_readable_type')),
  recognised_type text check (recognised_type in (
    'purchase_order', 'quote', 'invoice', 'delivery_note', 'certificate', 'drawing', 'cad',
    'other')),
  recognise_tries int not null default 0 check (recognise_tries >= 0),
  pages int check (pages >= 0),
  read_pages int check (read_pages >= 0),
  truncated boolean not null default false,
  text_cut boolean not null default false,
  blocks jsonb,
  next_try_at timestamptz not null default now(),
  claimed_at timestamptz,
  finished_at timestamptz,
  created_at timestamptz not null default now(),
  primary key (org_id, file_id),
  foreign key (org_id, file_id) references files (org_id, id),
  check ((state = 'unreadable') = (error is not null)),
  check (state in ('read', 'unreadable') = (finished_at is not null))
);
create index document_reads_due on document_reads (next_try_at)
  where state in ('waiting', 'reading') or (state = 'read' and recognised_type is null);

alter table document_reads enable row level security;
alter table document_reads force row level security;
create policy same_org on document_reads
  using (org_id = app_org_id()) with check (org_id = app_org_id());
grant select, insert, update on document_reads to rem_app;

-- The reading loop runs without a shop (until the M3 worker). This hands it the next job as
-- ids only: which shop, which file, read or recognise. Everything else it then does inside
-- that shop's transaction, under row-level security. Owned by rem_auth (bypassrls), like the
-- sign-in functions; search_path is fixed so callers cannot substitute objects.
--   read:      waiting, or stuck in "reading" longer than p_stale (the API stopped mid-read)
--   recognise: read, type not known yet, fewer than 3 tries, not claimed in the last p_stale
-- Documents stored before this migration get their row here, on the first call.
create function reading_claim(p_stale interval)
returns table (org_id uuid, file_id uuid, job text)
language plpgsql security definer set search_path = public, pg_temp as $$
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
           case when r.state = 'read' then 'recognise' else 'read' end as job
    from document_reads r
    where r.next_try_at <= now()
      and (r.state = 'waiting'
           or (r.state = 'reading' and r.claimed_at < now() - p_stale)
           or (r.state = 'read' and r.recognised_type is null and r.recognise_tries < 3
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

grant select on assets to rem_auth;
grant select, insert, update on document_reads to rem_auth;
alter function reading_claim(interval) owner to rem_auth;
revoke all on function reading_claim(interval) from public;
grant execute on function reading_claim(interval) to rem_app;
