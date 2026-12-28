# 0025 The review screen: live price by preview, part picture by the CAD reader

Status: accepted, M3 step 6 (2026-12-27). Defaults approved by the product owner.

**Live price.** While a person checks a result, the server runs the *later tool steps* again
with the person's values (`POST /api/runs/steps/{id}/preview`) and stops at the first step that is
not a tool or that asks a person. The tools run exactly as in the run, so the price still comes
from the shop's price tool (rule 6). Nothing is saved: the reads are read-only transactions and
the results stay in memory; a test checks that no table changes. Only someone who may answer the
question may preview it, and at most four previews run at once.

**Part picture.** The same reader process as the CAD analyzer (same time and memory limits) turns
the STEP file into triangles (`cad_reader.py ... view`), at 0.1 % of the part's size, at most
300,000 triangles; a larger part says so instead of freezing the page. The holes found by the same
code as the analyzer are listed with their triangles, so the screen marks them. The result is kept
once per file content in the shop's own folder (`derived/<sha256>.partview`), never by file name.
three.js (MIT) draws it, loaded only on this screen, and draws only when something changes.

**Home.** Decisions and Actions come from the record and the gate; a person's approval or
rejection puts an action under Human. Test runs are left out (their actions are blocked with
`test_mode`; they record no decisions). Due dates are optional on a request and shown in the
person's own time zone; activity days are counted in UTC.
