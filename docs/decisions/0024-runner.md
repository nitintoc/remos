# 0024 The runner: one durable loop, answers queue the next part

Status: accepted, M3 step 5 (2026-12-27). Defaults approved by the product owner.

**One loop.** The worker's DBOS workflow `run_segment(org, run)` calls `advance` until the run
waits, is done or failed. `advance` does one thing (a tool, an agent, a question, an action) and
saves the result before the step counts as done; a repeat after a crash reads what was saved, so
a tool or the AI runs again only if nothing was saved. An advisory lock per run lets one part work
at a time. Only ids go into DBOS.

**No lost signals, so no periodic job.** SPEC 6.3 asks for a job that repeats signals lost
between saving an answer and signalling. Here the answer queues the next part
(`enqueue_in_transaction`, id `run:question`) in the same transaction that saves it: there is no
"in between", so the planned one-minute job is left out.

**Asking.** A step's own `ask` decides (7.3): "always" asks, "unsure" asks on any problem,
"never" asks only when nothing usable is left or money did not come from a tool. "Ask a person"
inputs are asked when the run reaches the step. Change: the new value is a person's decision
that replaces the AI's, and later steps use it. Say no: the run stops with the reason and can be
started again from the beginning with the same request and version.

**Emails.** The gate no longer queues the sending of an action that belongs to a run: the run
carries it out as a step, so only one path can ever attempt it (decision 0021 still applies:
"started" first, a second attempt marks it unknown). Test runs: the gate blocks it and the run
shows "Would send", with no approval. Test runs record no decisions, so they never teach or count.

**Retries.** Only "AI not answering" and "AI busy" (and the database not reachable), after 10 s,
1 min and 5 min with DBOS's durable sleep. Anything else stops the step with a plain message.

**Trust (rule 10).** The request's text, sender and subject and an agent's outputs reach later
agents as quoted data with the strictest label. Tool results, people's answers, fixed values and
asset fields are trusted, for example as the source of money in an email.

**The worker's access** (approved by the product owner). Runs read the request's file, call the
sandbox and the AI, and may use an outside AI key. The worker gets the files and the keys
mounted read-only (it can never store a key or change a file), the sandbox network and the
local AI address. Still no ports, no migrator password and no Docker access.
