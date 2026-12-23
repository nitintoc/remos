-- Rem Foundry first migration. Source: SPEC.md section 5.2 and 5.3.
-- Runs as rem_migrator. rem_app is the application role (no ownership, no bypassrls).
-- Additions to the spec schema are marked "added:" and only make it stricter.

revoke create on schema public from public;
grant usage on schema public to rem_app;
-- rem_auth must be able to own functions in this schema (it still cannot log in)
grant usage, create on schema public to rem_auth;

create table organizations (
  id uuid primary key default gen_random_uuid(),
  name text not null check (length(trim(name)) > 0),
  work_description text not null default '',
  biggest_time_loss text not null default '',
  currency char(3) not null default 'EUR',
  created_at timestamptz not null default now()
);

create table users (
  id uuid primary key default gen_random_uuid(),
  email text not null,
  display_name text not null,
  password_hash text not null,
  disabled_at timestamptz,
  created_at timestamptz not null default now()
);
create unique index users_email on users (lower(email));

create table memberships (
  org_id uuid not null references organizations(id),
  user_id uuid not null references users(id),
  role text not null check (role in ('owner','estimator','purchasing','member')),
  primary key (org_id, user_id)
);

create table sessions (
  token_hash bytea primary key,
  user_id uuid not null references users(id),
  org_id uuid references organizations(id),
  expires_at timestamptz not null
);

create table actors (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  type text not null check (type in ('agent','person','tool','connector','system')),
  user_id uuid references users(id),
  subject_id uuid,
  label text not null,
  unique (org_id, id),
  check ((type = 'person') = (user_id is not null)),
  -- added: a person actor must be a member of the same shop
  foreign key (org_id, user_id) references memberships (org_id, user_id)
);

create table files (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  name text not null,
  mime text not null,
  size_bytes bigint not null check (size_bytes >= 0),
  sha256 bytea not null,
  storage_key text not null unique,
  created_at timestamptz not null default now(),
  unique (org_id, id)
);

create table assets (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  lineage_id uuid not null,
  revision int not null check (revision > 0),
  kind text not null check (kind in (
    'machine','consumable_tool','material','person','labour_rate','document',
    'request','part_definition','process_plan','cost','quote','job')),
  name text not null,
  data jsonb not null default '{}',
  file_id uuid,
  created_by uuid not null,
  archived boolean not null default false,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, lineage_id, revision),
  foreign key (org_id, file_id) references files (org_id, id),
  foreign key (org_id, created_by) references actors (org_id, id)
);
create index assets_kind on assets (org_id, kind, lineage_id, revision desc);

create table wages (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  person_lineage_id uuid not null,
  amount_per_hour numeric(10,2) not null check (amount_per_hour >= 0),
  valid_from date not null,
  unique (org_id, person_lineage_id, valid_from)
);

create table tools (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  lineage_id uuid not null,
  version int not null check (version > 0),
  origin text not null check (origin in ('builtin','ai','python')),
  name text not null,
  description text not null,
  inputs jsonb not null,
  outputs jsonb not null,
  code text,
  created_by uuid not null,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, lineage_id, version),
  check ((origin = 'builtin') = (code is null)),
  foreign key (org_id, created_by) references actors (org_id, id)
);

create table tool_tests (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  tool_id uuid not null,
  input jsonb not null,
  output jsonb,
  passed boolean not null,
  confirmed_by uuid,
  created_at timestamptz not null default now(),
  foreign key (org_id, tool_id) references tools (org_id, id),
  foreign key (org_id, confirmed_by) references actors (org_id, id)
);

create table agents (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  lineage_id uuid not null,
  version int not null check (version > 0),
  name text not null,
  job text not null,
  tool_lineages uuid[] not null default '{}',
  asset_kinds text[] not null default '{}',
  outputs jsonb not null default '[]',
  ask text not null check (ask in ('always','unsure','never')),
  provider text,
  created_by uuid not null,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, lineage_id, version),
  foreign key (org_id, created_by) references actors (org_id, id)
);

create table workflows (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  lineage_id uuid not null,
  version int not null check (version > 0),
  name text not null,
  definition jsonb not null,
  created_by uuid not null,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, lineage_id, version),
  foreign key (org_id, created_by) references actors (org_id, id)
);

create table active_versions (
  org_id uuid not null references organizations(id),
  subject text not null check (subject in ('tool','agent','workflow')),
  lineage_id uuid not null,
  version int not null,
  primary key (org_id, subject, lineage_id)
);

create table runs (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  workflow_id uuid not null,
  mode text not null default 'live' check (mode in ('live','test')),
  status text not null check (status in ('queued','running','waiting','done','failed','cancelled')),
  trigger_asset_id uuid,
  replaces_run_id uuid,
  due_at timestamptz,
  created_at timestamptz not null default now(),
  finished_at timestamptz,
  unique (org_id, id),
  foreign key (org_id, workflow_id) references workflows (org_id, id),
  foreign key (org_id, trigger_asset_id) references assets (org_id, id),
  foreign key (org_id, replaces_run_id) references runs (org_id, id)
);

create table run_steps (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  run_id uuid not null,
  step_key text not null,
  attempt int not null default 1,
  status text not null check (status in ('running','waiting','done','failed')),
  actor_id uuid not null,
  actor_version int,
  provider text,
  model text,
  input_refs jsonb not null default '[]',
  output_asset_id uuid,
  error_code text,
  started_at timestamptz not null default now(),
  finished_at timestamptz,
  unique (org_id, id),
  unique (org_id, run_id, step_key, attempt),
  foreign key (org_id, run_id) references runs (org_id, id),
  foreign key (org_id, actor_id) references actors (org_id, id),
  foreign key (org_id, output_asset_id) references assets (org_id, id)
);

create table decisions (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  run_step_id uuid,
  actor_id uuid not null,
  title text not null,
  choice jsonb not null,
  reason text not null default '',
  replaces_id uuid,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  foreign key (org_id, run_step_id) references run_steps (org_id, id),
  foreign key (org_id, actor_id) references actors (org_id, id),
  foreign key (org_id, replaces_id) references decisions (org_id, id)
);
create index decisions_recent on decisions (org_id, created_at desc);

create table actions (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  run_step_id uuid,
  kind text not null,
  title text not null,
  payload jsonb not null,
  payload_hash bytea not null,
  is_external boolean not null,
  proposed_by uuid not null,
  idempotency_key text not null,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  unique (org_id, idempotency_key),
  foreign key (org_id, run_step_id) references run_steps (org_id, id),
  foreign key (org_id, proposed_by) references actors (org_id, id)
);
create index actions_recent on actions (org_id, created_at desc);

create table action_events (
  id bigint generated always as identity primary key,
  org_id uuid not null references organizations(id),
  action_id uuid not null,
  status text not null check (status in (
    'proposed','approved','rejected','started','succeeded','failed','unknown')),
  actor_id uuid not null,
  detail text not null default '',
  created_at timestamptz not null default now(),
  foreign key (org_id, action_id) references actions (org_id, id),
  foreign key (org_id, actor_id) references actors (org_id, id)
);

create table approvals (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  run_step_id uuid,
  action_id uuid,
  title text not null,
  why text not null,
  facts jsonb not null default '[]',
  allowed_role text not null,
  payload_hash bytea,
  due_at timestamptz,
  created_at timestamptz not null default now(),
  unique (org_id, id),
  check ((action_id is null) = (payload_hash is null)),
  foreign key (org_id, run_step_id) references run_steps (org_id, id),
  foreign key (org_id, action_id) references actions (org_id, id)
);

create table approval_answers (
  approval_id uuid primary key,
  org_id uuid not null references organizations(id),
  actor_id uuid not null,
  answer text not null check (answer in ('approve','change','reject')),
  reason text not null default '',
  changes jsonb,
  created_at timestamptz not null default now(),
  check (answer = 'approve' or length(trim(reason)) > 0),
  foreign key (org_id, approval_id) references approvals (org_id, id),
  foreign key (org_id, actor_id) references actors (org_id, id)
);

create table approval_rules (
  org_id uuid not null references organizations(id),
  action_kind text not null,
  role text not null,
  max_amount numeric(12,2),
  primary key (org_id, action_kind, role)
);

create table links (
  org_id uuid not null references organizations(id),
  from_type text not null check (from_type in ('asset','decision','action')),
  from_id uuid not null,
  relation text not null check (relation in ('based_on','produced','about')),
  to_type text not null check (to_type in ('asset','decision','action')),
  to_id uuid not null,
  primary key (org_id, from_type, from_id, relation, to_type, to_id)
);
create index links_reverse on links (org_id, to_type, to_id);

create table outcomes (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  asset_id uuid not null,
  metric text not null check (metric in (
    'minutes_per_part','cost_per_part','scrap_parts','quote_won')),
  value numeric not null,
  note text not null default '',
  recorded_by uuid not null,
  created_at timestamptz not null default now(),
  foreign key (org_id, asset_id) references assets (org_id, id),
  foreign key (org_id, recorded_by) references actors (org_id, id)
);

create table suggestions (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  source_asset_id uuid not null,
  source_location text not null default '',
  target_kind text not null,
  target_lineage_id uuid,
  proposed jsonb not null,
  answer text check (answer in ('accepted','ignored')),
  answered_by uuid,
  answered_at timestamptz,
  created_at timestamptz not null default now(),
  check ((answer is null) = (answered_by is null)),
  foreign key (org_id, source_asset_id) references assets (org_id, id),
  foreign key (org_id, answered_by) references actors (org_id, id)
);

create table ai_settings (
  org_id uuid primary key references organizations(id),
  hosting text not null default 'inside' check (hosting in ('inside','own_cloud','hosted')),
  providers text[] not null,
  default_provider text not null,
  keep_files_inside boolean not null default true,
  check (default_provider = any (providers))
);

create table connections (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  connector text not null,
  config jsonb not null default '{}',
  secret_ref text,
  connected_at timestamptz,
  unique (org_id, connector)
);

-- ---------------------------------------------------------------------------
-- Row-level security (section 5.3). Every table with org_id, plus organizations.
-- ---------------------------------------------------------------------------
create function app_org_id() returns uuid language sql stable as
  $$ select nullif(current_setting('app.org_id', true), '')::uuid $$;
create function app_user_id() returns uuid language sql stable as
  $$ select nullif(current_setting('app.user_id', true), '')::uuid $$;

do $$
declare t text;
begin
  for t in
    select c.table_name from information_schema.columns c
    join information_schema.tables tb
      on tb.table_name = c.table_name and tb.table_schema = c.table_schema
    where c.table_schema = 'public' and c.column_name = 'org_id' and tb.table_type = 'BASE TABLE'
  loop
    execute format('alter table %I enable row level security', t);
    execute format('alter table %I force row level security', t);
    execute format(
      'create policy same_org on %I using (org_id = app_org_id()) with check (org_id = app_org_id())', t);
  end loop;
end $$;

-- added: a shop sees only itself
alter table organizations enable row level security;
alter table organizations force row level security;
create policy same_org on organizations
  using (id = app_org_id()) with check (id = app_org_id());

-- added: users has no org_id. A user is visible to the app only as themself
-- or as a member of the current shop (the memberships policy limits the subquery).
alter table users enable row level security;
alter table users force row level security;
create policy self_or_same_org on users
  using (id = app_user_id() or exists (select 1 from memberships m where m.user_id = users.id));

-- ---------------------------------------------------------------------------
-- added: references that are not foreign keys must stay inside the shop.
-- These run as the caller, so row-level security hides other shops' rows.
-- ---------------------------------------------------------------------------
create function check_ref(p_kind text, p_ref uuid) returns boolean language plpgsql stable as $$
begin
  if p_ref is null then return true; end if;
  return case p_kind
    when 'asset'    then exists (select 1 from assets where id = p_ref)
    when 'decision' then exists (select 1 from decisions where id = p_ref)
    when 'action'   then exists (select 1 from actions where id = p_ref)
    when 'asset_lineage'    then exists (select 1 from assets where lineage_id = p_ref)
    when 'person_lineage'   then exists (select 1 from assets where lineage_id = p_ref and assets.kind = 'person')
    when 'tool_lineage'     then exists (select 1 from tools where lineage_id = p_ref)
    when 'agent_lineage'    then exists (select 1 from agents where lineage_id = p_ref)
    when 'workflow_lineage' then exists (select 1 from workflows where lineage_id = p_ref)
    else false  -- unknown kinds fail closed
  end;
end $$;

create function links_same_org() returns trigger language plpgsql as $$
begin
  if not check_ref(new.from_type, new.from_id) or not check_ref(new.to_type, new.to_id) then
    raise exception 'link points outside this shop' using errcode = '23503';
  end if;
  return new;
end $$;
create trigger links_same_org before insert on links for each row execute function links_same_org();

create function wages_same_org() returns trigger language plpgsql as $$
begin
  if not check_ref('person_lineage', new.person_lineage_id) then
    raise exception 'wage points to an unknown person' using errcode = '23503';
  end if;
  return new;
end $$;
create trigger wages_same_org before insert or update on wages
  for each row execute function wages_same_org();

create function active_versions_same_org() returns trigger language plpgsql as $$
begin
  if not (case new.subject
      when 'tool' then exists (select 1 from tools where lineage_id = new.lineage_id and version = new.version)
      when 'agent' then exists (select 1 from agents where lineage_id = new.lineage_id and version = new.version)
      when 'workflow' then exists (select 1 from workflows where lineage_id = new.lineage_id and version = new.version)
      else false
    end) then
    raise exception 'active version points to an unknown version' using errcode = '23503';
  end if;
  return new;
end $$;
create trigger active_versions_same_org before insert or update on active_versions
  for each row execute function active_versions_same_org();

create function agents_same_org() returns trigger language plpgsql as $$
declare l uuid;
begin
  foreach l in array new.tool_lineages loop
    if not check_ref('tool_lineage', l) then
      raise exception 'agent uses an unknown tool' using errcode = '23503';
    end if;
  end loop;
  return new;
end $$;
create trigger agents_same_org before insert on agents for each row execute function agents_same_org();

create function actors_same_org() returns trigger language plpgsql as $$
begin
  if new.subject_id is not null and not (
       (new.type = 'agent' and check_ref('agent_lineage', new.subject_id))
    or (new.type = 'tool'  and check_ref('tool_lineage', new.subject_id))) then
    raise exception 'actor points to an unknown agent or tool' using errcode = '23503';
  end if;
  return new;
end $$;
create trigger actors_same_org before insert or update on actors
  for each row execute function actors_same_org();

create function suggestions_same_org() returns trigger language plpgsql as $$
begin
  if not check_ref('asset_lineage', new.target_lineage_id) then
    raise exception 'suggestion points to an unknown asset' using errcode = '23503';
  end if;
  return new;
end $$;
create trigger suggestions_same_org before insert or update on suggestions
  for each row execute function suggestions_same_org();

-- ---------------------------------------------------------------------------
-- Login functions (section 5.3): the only way the app reaches sessions and
-- password hashes. They run as rem_auth, which may bypass row-level security
-- but owns nothing and has only the grants below.
-- ---------------------------------------------------------------------------
grant select, insert, update on users to rem_auth;
grant select on memberships, organizations to rem_auth;
grant select, insert, update, delete on sessions to rem_auth;

create function auth_create_user(p_email text, p_display_name text, p_password_hash text)
returns uuid language sql security definer set search_path = public, pg_temp as $$
  insert into users (email, display_name, password_hash)
  values (trim(p_email), trim(p_display_name), p_password_hash) returning id
$$;

create function auth_user_for_login(p_email text)
returns table (user_id uuid, password_hash text, disabled boolean)
language sql stable security definer set search_path = public, pg_temp as $$
  select id, password_hash, disabled_at is not null from users where lower(email) = lower(trim(p_email))
$$;

create function auth_set_password_hash(p_user_id uuid, p_password_hash text)
returns void language sql security definer set search_path = public, pg_temp as $$
  update users set password_hash = p_password_hash where id = p_user_id
$$;

create function auth_memberships(p_user_id uuid)
returns table (org_id uuid, org_name text, role text)
language sql stable security definer set search_path = public, pg_temp as $$
  select m.org_id, o.name, m.role from memberships m join organizations o on o.id = m.org_id
  where m.user_id = p_user_id order by o.created_at
$$;

create function auth_create_session(p_token_hash bytea, p_user_id uuid, p_org_id uuid, p_expires_at timestamptz)
returns void language plpgsql security definer set search_path = public, pg_temp as $$
begin
  if p_org_id is not null and not exists (
      select 1 from memberships where user_id = p_user_id and org_id = p_org_id) then
    raise exception 'not a member of this shop' using errcode = '42501';
  end if;
  insert into sessions (token_hash, user_id, org_id, expires_at)
  values (p_token_hash, p_user_id, p_org_id, p_expires_at);
end $$;

-- Returns the session only while it is valid, the user is enabled and still a member.
create function auth_resolve_session(p_token_hash bytea)
returns table (user_id uuid, org_id uuid, role text, display_name text, org_name text)
language sql stable security definer set search_path = public, pg_temp as $$
  select s.user_id, s.org_id, m.role, u.display_name, o.name
  from sessions s
  join users u on u.id = s.user_id and u.disabled_at is null
  left join memberships m on m.user_id = s.user_id and m.org_id = s.org_id
  left join organizations o on o.id = s.org_id
  where s.token_hash = p_token_hash and s.expires_at > now()
    and (s.org_id is null or m.role is not null)
$$;

create function auth_delete_session(p_token_hash bytea)
returns void language sql security definer set search_path = public, pg_temp as $$
  delete from sessions where token_hash = p_token_hash
$$;

create function auth_delete_expired_sessions()
returns void language sql security definer set search_path = public, pg_temp as $$
  delete from sessions where expires_at <= now()
$$;

do $$
declare f text;
begin
  for f in select p.oid::regprocedure::text from pg_proc p
           where p.pronamespace = 'public'::regnamespace and p.proname like 'auth\_%'
  loop
    execute format('alter function %s owner to rem_auth', f);
    execute format('revoke all on function %s from public', f);
    execute format('grant execute on function %s to rem_app', f);
  end loop;
end $$;

-- ---------------------------------------------------------------------------
-- Grants for the application role (section 5.3).
-- History and versioned tables: select and insert only (rule 5).
-- ---------------------------------------------------------------------------
grant select on organizations to rem_app;
grant insert on organizations to rem_app;
grant update (name, work_description, biggest_time_loss, currency) on organizations to rem_app;
-- users: no password hashes, no direct insert (use auth_create_user)
grant select (id, email, display_name, disabled_at, created_at) on users to rem_app;
grant select, insert on memberships to rem_app;
grant update (role) on memberships to rem_app;
-- sessions: only through the auth_ functions, no direct grants

grant select, insert on
  decisions, actions, action_events, approvals, approval_answers, links, outcomes,
  assets, tools, tool_tests, agents, workflows, wages, files, actors
to rem_app;
grant update (label) on actors to rem_app;

grant select, insert, update, delete on active_versions, approval_rules to rem_app;
grant select, insert, update on runs, run_steps, ai_settings, connections, suggestions to rem_app;
grant delete on connections to rem_app;
grant usage on all sequences in schema public to rem_app;
grant execute on function app_org_id(), app_user_id(), check_ref(text, uuid) to rem_app;
