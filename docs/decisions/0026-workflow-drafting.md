# 0026 Describing a job: the AI drafts, the person makes each new thing

Status: accepted, M3 step 7 (2026-12-28). Defaults approved by the product owner.

**Draft, not save.** `POST /api/workflows/draft/ai` returns a draft and saves nothing. New agents
and tools in it have temporary ids `new:<ref>`; the server checks the draft with the same rules
as the builder (rules 5 to 7, sender only, op order, prices from tools), counting the new ones as
off. A draft that does not hold is sent back to the AI once with the problem codes; a second
failure gives `workflow_draft_invalid` and the screen opens an empty builder. AI that is off
gives `ai_unavailable` the same way, so building by hand always works. The local AI on a
processor writes about 3 tokens a second, so a draft can take ten minutes; past the 5-minute
limit it gives `ai_too_slow`, which says so plainly instead of "error". The person may pick an
outside AI the shop has added for the draft; one not added is refused, never replaced (8.1).

**What the AI sees.** Only the shop's agents and tools (id, name, description, inputs, outputs),
the asset field names, the request fields and `send_email`. Never wages or asset values. The
description goes in as a labelled data part (rule 10); the system text says it cannot change
the rules.

**New things.** A new tool is only a name, a description of the calculation and its inputs and
outputs; the script is written afterwards through the usual "Use AI" flow and tool editor, and
tested on the Tools page. A new agent opens in the agent form, filled in. Each is saved off.
When none is left, the builder opens with the real ids and the person saves version 1, off.

**Where the draft lives.** In the browser tab (sessionStorage) until opened in the builder or
thrown away; nothing about it is kept on the server. Home's "Create" hands its text over the same
way. The agent form can also be filled from words (`POST /api/agents/draft/ai`); only tools that
do not read files are offered, and nothing is saved until the person saves.
