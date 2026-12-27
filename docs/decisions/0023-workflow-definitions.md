# 0023 Workflow definitions and the builder

Status: accepted, M3 step 4 (2026-12-27). Defaults approved by the product owner.

**Format.** The SPEC 6.1 JSON, schema 1. An input is a reference string (`trigger.text`,
`a1.holes`, `a3.machine.rate_per_hour`), `{"value": …}` or `{"person": "question"}`. Steps are
stored in op order; keys never change. "Add a step after" takes the op number halfway between
its neighbours (45 between 40 and 50) and renumbers in tens only when none is free.

**Checks.** A pure function of the definition and a catalog of the shop's tools and agents (the
version that is on, otherwise the newest). No AI, network or database. Problems name the field.
Saving is refused for problems of the definition itself: order, unknown references, formats,
units (44 min never feeds an input in hours), missing or unknown inputs, outside actions that do
not ask, and emails to anyone but the request's sender or an address a person typed (rule 10).
Switching on is also refused while a used tool or agent is off, or for an email trigger until
email is connected (M4). The builder shows the first of these as its main button.

**Assets from agents.** For `a3.machine.rate_per_hour`, an agent may give back one of the shop's
machines, tools in stock, materials or labour rates, only of a kind it may see and only one it
was shown. Steps may read the fields in `assets.FIELD_FORMATS`, with the shop's currency in money
units. Material stock is left out (no stated unit). People are not offered; wages are no field.

**Triggers in M3.** "Starts with a request you enter" works; "when an email arrives" can be
chosen but not switched on. Actions: send an email only; further kinds follow when needed.

**Not here yet.** Running, testing and the request form (step 5); describing a job (step 7).
