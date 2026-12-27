# 0020 Workflow engine: DBOS in the shop database, run by a separate worker

Status: accepted, M3 step 1 (2026-12-27).

**Decided.** Workflows run on DBOS Transact 3.9.0 (MIT), as SPEC 6.3 names. Its tables live in
schema `dbos` of the shop database, created by `rem_migrator` at the end of every Alembic
upgrade. DBOS's own grant gives all rights, so we grant `rem_app` only select, insert, update
and delete (no truncate, triggers or create). A separate worker process (`python -m
app.workflows.worker`, same image as the API) runs them. The API only queues work, with
`enqueue_in_transaction` on its own database connection, so queued work exists exactly when the
rows that describe it were saved (rule 4). The workflow id is the run id: queuing twice is once.

**Only plain values.** DBOS stores inputs and step results with pickle by default. Pickled data
read back from the database could run code, so we use our own serializer: JSON with ids,
numbers, text, lists and maps only, and nothing is unpickled. Only ids go in (SPEC 6.3).

**Offline and open source only.** No Conductor (DBOS's cloud console), no telemetry export, no
paid add-on: `dbos-enterprise` is not installed, and a test checks that none of the settings that
would load it is set. DBOS's paid "suspend" (waiting days without holding a thread) is replaced
by segments: when a run reaches a question it saves its state and the workflow ends; the answer
starts the next segment as a new workflow (id `run:segment`). Our tables are the truth.

**Application version fixed at "1".** DBOS by default only resumes workflows from the same code
hash, so any update would strand interrupted runs. Runs follow saved workflow definitions, not
code shape; a change to the runner's step order must give a new version and drain old runs.

**Tested.** A worker killed with SIGKILL during step 3 of 3: a new worker finishes the run, steps
1 and 2 do not run again, step 3 runs twice. So every step must be safe to repeat.
