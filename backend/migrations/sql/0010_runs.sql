-- M3 step 5: the runner (SPEC 6.3, decision 0024).

-- A step's results (outputs by name) and what the run needs to show and continue: the agent's
-- reason, the problems that made it ask, tool calls, the question or action it waits for.
alter table run_steps
  add column results jsonb,
  add column details jsonb not null default '{}';

-- Who started a run, and why it stopped (a code the web app puts into words).
alter table runs
  add column started_by uuid,
  add column error_code text,
  add column error_detail text not null default '',
  add constraint runs_started_by foreign key (org_id, started_by) references actors (org_id, id);

create index runs_by_workflow on runs (org_id, workflow_id, created_at desc);
create index run_steps_by_run on run_steps (org_id, run_id);
