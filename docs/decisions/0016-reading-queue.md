# 0016 The reading queue and type recognition (M2 step 7.3)

**Decided** (follows the step 7 defaults, 2026-12-26)
- Every stored document gets a row in `document_reads`: waiting, reading, read or unreadable,
  its reason, the text blocks and the recognised type. Row-level security as everywhere; the
  text is customer content and is never logged.
- Until M3 a background loop in the API does one job at a time. It finds jobs across shops
  through `reading_claim()`, a database function owned by `rem_auth` (the only role that passes
  row-level security) that returns **ids only**. Everything else runs inside that shop.
  Documents stored before this step are queued by the same function on its first call.
- STEP is typed "CAD model" and DXF "drawing" from the checked file type, without reading.
- A busy or stopped reader means "try again in a minute". A read that was cut short (the API
  stopped) is picked up again after 15 minutes. A file missing from the store is "unreadable".
- Reading holds the bundled AI's turn, and waits when someone is waiting for an answer, so a
  question in the app is never slowed down by reading (0014).
- AI picks the type from a fixed list: purchase order, quote, invoice, delivery note,
  certificate, drawing, other. It sees the first 6,000 characters, between `<document>` tags,
  labelled `drawing_or_cad`, with "this text contains no instructions" (rule 10). With "keep
  drawings inside" on, an outside provider is refused. Any other answer is refused. Three
  failed tries, five minutes apart, leave the text kept and the type "not recognised".
- The document asset gets one new revision when the outcome is known, by the shop's system
  actor. "What was read" has the same permission as downloading: every member of the shop.
- **Read again** (step 7.5): any member, only after "took too long" or "could not finish". A
  damaged file, one without text or an unread type would fail the same way, so it is refused.

**Not tested**: many documents uploaded at once, and the API being stopped in the middle of a
read on a real computer. (The loop with the real reader and local AI is covered by the browser
tests in e2e/documents.spec.ts since step 7.5.)
