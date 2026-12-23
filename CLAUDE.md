# Rem Foundry: working rules for Claude Code

(Copied from SPEC.md section 14.)


- Read `SPEC.md` before each milestone. Work only on the current one.
- Before coding a milestone, list the steps, open questions and risks, and wait for approval.
- Write tests for the rules in section 3 before the code that has to follow them.
- Keep changes small. Run formatting, type checks and tests before saying that something is finished.
- Never weaken a rule, a test or a security setting to make something pass. Explain the problem instead.
- Do not add services, dependencies or features that are not in the spec without asking.
- Check current library documentation before using an interface. Do not rely on memory for DBOS, gVisor, Docling or AI provider interfaces.
- Mark simulated parts clearly in code and interface. Never present them as working.
- Record important technical decisions in `docs/decisions/` in half a page or less.
- Say plainly what was not tested.

