# 0013 Creating your own tools (M2 step 5)

**Decided** (product owner accepted the defaults, 2026-12-26)
- Two ways, one editor: AI writes a draft (name, inputs, outputs, script) from a description, or
  the person adds a Python script. Both end on the same page, where they check, test and save.
  Edit opens the newest version; saving it creates the next version, untested and off.
- The server reads a script by parsing it (Python's `ast`), never by running it. It needs one
  `def run(...)` with named inputs, standard library imports only, and every `return` written as
  a dictionary with text keys, all giving the same outputs. Otherwise saving is refused and the
  page says how to fix it.
- The listed inputs and outputs must match the script by name, both ways, or nothing is saved.
  Units are guessed from names (`length_mm` is mm); every number must have a unit, so the person
  checks each one.
- "Test it" runs the unsaved script in the sandbox (decision 0012); nothing is stored. Switching
  on still needs a confirmed test of the saved version (decision 0010).
- AI drafts go through the same checks. One retry, with the problems found listed for the AI;
  then `ai_draft_invalid`. The page says AI wrote it and asks the person to check the arithmetic.
- Browser tests run two at a time (`workers: 2`). With four, browsers, CAD runs and sandbox boxes
  starve this laptop's CPU; a trivial script then exceeded the 10 s limit.

**Found**: with the local model (Qwen3.5-4B on CPU) a draft takes 100–120 s, not 10–60 s. One of
two real drafts had a wrong price formula that passed every structural check. Only the test with
a known result catches that, which is why nothing is used before a person confirms one.

**Not tested**: drafts from outside AI providers (step 8); the AI way end to end in the browser
(simulated there; tested against the real local model by hand and in API tests with a fake).
