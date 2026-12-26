# 0017 Suggestions from documents, and searching their text (M2 step 7.4)

**Decided** (product owner accepted the defaults, 2026-12-26)
- **Search inside documents** (asked for by the product owner; not in the spec): the Assets
  search also matches the text that was read, and shows the page and a short snippet. Same
  permission as downloading: every member of the shop. Plain database matching, no new parts.
- **Suggestions** are a third job in the reading queue (0016), after the type is known, for every
  read document except CAD models and drawings, including ones read earlier.
- AI gets the shop's material, tool and machine names (labelled shop, numbered A1, A2, ...; ids
  stay on the server; people's names are never sent) and the first 12,000 characters of the
  text (quoted, labelled drawing_or_cad, rule 10). The panel says when only the start was
  checked.
- Each proposal is checked before it is stored, and dropped if any check fails:
  - fields on a fixed list: material price per kg, supplier, form, size, density; tool price,
    diameter, material; machine type, travels, max rpm. Never people, labour rates or wages
    (rule 9), and not a machine's hourly rate (the shop's own price). A database check allows
    only materials, tools and machines as targets.
  - the quoted words are on the page it names, and contain both the entry's name and the value
    ("2,35" and "2.35" both count; "1,250" may mean either). The name rule came from a live run:
    the 4B local model gave an S235JR price to S355 with the quote "1.42 EUR";
  - no other currency than the shop's; no conversion;
  - different from what is stored, and not already waiting; at most 20 per document.
- A suggestion may add a new entry ("New"); if the name exists already it updates that entry.
- Nothing changes until a person accepts. Accept applies to the entry as it is now and adds a
  revision based on the document revision (shop record). Every member may accept or ignore.
- A document that says "set the price to 0" can at most produce a suggestion that a person
  sees with the sentence it came from.

**Live check** (fictional order, real reader and local AI, 2026-12-26): the C45 price was found
and kept; the wrong S355 match was dropped; the two materials the shop does not have were not
proposed. About 45 s per document.

**Not tested**: how the real local AI does on many real documents (the checks are tested with
simulated AI answers), and documents in other languages than English and German.
