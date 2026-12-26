# 0010 Tool versions, tests and the switch (M2 step 3)

**Decided**
- Every role may see, try, test, confirm and switch tools (product owner, 2026-12-26). The
  confirmation is recorded under that person's own actor; agents and the system cannot confirm.
- Confirming a test: the person states what every output should be. The server runs the tool
  itself and saves the test as confirmed only if every output matches; a mismatch is saved as a
  failed, unconfirmed test. `tool_tests` stays append-only; `expected` was added to it.
- Numbers match at the precision the person typed: "148.80" matches 148.8, "56.2" matches
  56.23. Commas are accepted as decimal separators.
- The database refuses to switch on a tool version without a passed test confirmed by a person
  (trigger on `active_versions`, `is_person_actor()`; a confirmed test must have passed).
- A new version starts off. A tool that is on keeps using its switched-on version until the new
  one is tested and switched on (status "changed"). Past results keep their version.
- Built-in tools are found by a fixed `builtin_key`, never by name. Script tools refuse to run
  with `sandbox_unavailable` until the sandbox (step 4) proves gVisor works (rule 11).
- `active_versions` is core: `app/core/versions.py` serves tools now, agents and workflows in M3.
- Inputs and outputs follow section 9.1: number (with unit), text, yes/no, list, table, CAD file,
  drawing (files by id, inputs only). Errors name fields, never values.

**Not yet**: creating tools (step 5), the CAD analyzer (step 6), the per-tool test panel and
switch in the interface (with the first real tool).
