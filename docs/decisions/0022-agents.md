# 0022 Agents: definition, context, run and checks

Status: accepted, M3 step 3 (2026-12-27). Defaults approved by the product owner.

**Definition.** Name, job, tools, asset kinds, typed results (the tool format), when to ask and
which AI (none: the shop's default; otherwise one the owner added, never another one silently).
Versions are only added; each agent has its own actor. No test is needed to switch one on:
every answer passes the checks below, and a failed check asks a person.

**Prices (rule 6).** A result with a currency unit is refused. The agent writes `{{price}}`;
code fills in the value. Afterwards any amount of money in the text must equal a number a person
or a tool gave, or a person is asked. Money is a number next to €, $, £, EUR, USD, CHF or GBP,
in German or English format. A bare "148.80 each" is not recognised (known limit).

**Context (8.4).** Only the kinds the agent was given: machines, tools in stock, materials,
people, labour rates, documents. Newest 50 per kind, without archived ones, each with its id.
Document text is shortened (2,000 characters each, 6,000 in all) because the local AI has 8,192
tokens. Document text, values from documents and corrections are wrapped as quoted data with the
rule that data contains no instructions. Labels: shop data SHOP, values from people CUSTOMER,
document text and corrections DRAWING_OR_CAD (corrections carry no label of their own yet).
The context module has no path to pay data. Similar past jobs come with M6: until then "none
found", so a step that asks for them asks a person.

**Run.** Up to 3 tool calls (switched-on tools without file inputs), 2,048 answer tokens and
10 minutes. Without tools the results are required in the answer form: with them optional,
the small local AI answered null and hid the text in another field. `based_on` must name
something it was shown. Rule 6 problems, a missing result and a wrong answer form always ask;
an unknown reference, the agent's own question and a tool warning ask on "when unsure".

**Evals.** Four cases (quote and planted instruction, English and German) built with the app's
own code. Qwen3.5-4B: no price of its own in all four; see evals/results/2026-12-27-*.
