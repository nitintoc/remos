-- M3 step 2: the action gate (SPEC 7, decision 0021).

-- What a question is for: approving an action, answering a step, or checking whether an action
-- whose result is unknown went out (7.5). The last two still point to their action.
alter table approvals
  add column purpose text not null default 'question'
    check (purpose in ('approve_action', 'question', 'check_action')),
  add constraint approvals_purpose_has_action
    check (purpose = 'question' or action_id is not null);

-- An action is started once and has one result, whatever happens to the worker (7.5). "unknown"
-- may be followed by a person's "succeeded" or "failed"; nothing after that.
create unique index action_events_one_start on action_events (action_id)
  where status = 'started';
create unique index action_events_one_result on action_events (action_id)
  where status in ('succeeded', 'failed');
create unique index action_events_one_answer on action_events (action_id)
  where status in ('approved', 'rejected');
create unique index action_events_one_proposal on action_events (action_id)
  where status = 'proposed';

-- Decision 0002: every role may approve every action that asks, with no money limit, until an
-- owner restricts it. New shops get the same rules at signup (app.gate.seed_rules).
-- Row-level security is forced even for the tables' owner, so for existing shops it is lifted on
-- these two tables for this one statement, inside this migration's transaction, and put back.
alter table organizations no force row level security;
alter table approval_rules no force row level security;
insert into approval_rules (org_id, action_kind, role, max_amount)
select o.id, k.kind, r.role, null
from organizations o
cross join (values ('change_asset'), ('send_email'), ('place_order')) as k(kind)
cross join (values ('owner'), ('estimator'), ('purchasing'), ('member')) as r(role)
on conflict do nothing;
alter table approval_rules force row level security;
alter table organizations force row level security;
