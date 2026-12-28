# 0027 Drafting on the AI on this computer: a short form, the app connects the steps

Status: accepted, M3 step 7b (2026-12-28). Defaults approved by the product owner.

**Why.** With the full form (0026), the bundled model on a processor read about 2,000 words of
rules and wrote about 1,000 more: up to nine minutes a try, past the 5-minute limit, and every
draft that finished broke a rule (an input name, a step order). A longer limit would only make
people wait longer for the same failure while agents and document reading queue behind it.

**What.** When the draft goes to a provider that runs inside (`is_inside`), the AI gets a short
form: per step only a name, a type and what it uses. `uses` may only be one of the shop's ids,
`send_email` or `"new"` (the form lists them, so the model cannot invent one). A "new" step
carries what the new tool or agent does and gives back, in the step itself, because that is how
the model answers anyway. The app then:
- makes the new tools and agents; one that gives money becomes a tool, never an agent (rule 6);
  an agent that picks an asset may see that asset kind;
- numbers the steps, sets the type from what a step uses, and treats a step that names only
  results its chosen tool or agent never gives as new (seen: the CAD analyzer chosen twice);
- connects inputs: same name and format first, else the one result of that format (fields of a
  picked asset count); agents get the request text and the previous step's results; an email
  goes to the sender and always asks; what it cannot connect becomes a question to a person.
The builder's rules then check the result like any draft, with one retry. Outside AI keeps the
full form.

**Result on this computer.** Two descriptions drafted in 54 and 91 seconds; both held and made
sense. Model comparison has short-form cases too.
