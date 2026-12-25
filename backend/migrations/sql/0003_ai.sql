-- M2 step 2: AI usage record and the first-start AI page.

-- One row per AI call: who asked for what purpose, which provider and model, tokens, time, result.
-- By design there is no column for prompts or answers (spec 8.1: do not log them).
create table ai_calls (
  id uuid primary key default gen_random_uuid(),
  org_id uuid not null references organizations(id),
  purpose text not null,
  provider text not null,
  model text not null,
  status text not null check (status in
    ('ok', 'invalid_output', 'blocked', 'unavailable', 'failed', 'cancelled')),
  prompt_tokens int check (prompt_tokens >= 0),
  output_tokens int check (output_tokens >= 0),
  duration_ms int not null default 0 check (duration_ms >= 0),
  retried boolean not null default false,
  created_at timestamptz not null default now()
);
create index ai_calls_recent on ai_calls (org_id, created_at desc);
alter table ai_calls enable row level security;
alter table ai_calls force row level security;
create policy same_org on ai_calls
  using (org_id = app_org_id()) with check (org_id = app_org_id());
grant select, insert on ai_calls to rem_app;   -- append-only like other history

-- "Your AI is ready" opens over the dashboard the first time only (spec 11.4).
alter table ai_settings add column intro_seen boolean not null default false;
