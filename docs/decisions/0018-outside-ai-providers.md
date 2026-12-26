# 0018 Outside AI providers and the secret store (M2 step 8)

**Decided** (product owner accepted the defaults, 2026-12-26)
- **Typing a key** is an exception to SPEC 4 ("the user never types an API key"): an owner
  pastes it once into a guided form on the AI page. Without it, decision 0001 cannot work.
- **Secret store:** one file per secret in a folder only the API can open (`secrets` volume,
  mode 0600), under the shop's id. The database keeps a random reference. Not encrypted on
  its own: someone with administrator rights on the computer could read it, as they can read
  the database. The M5 backup must include this volume and is encrypted as a whole.
- A key is checked with the fixed test question before it is kept. It never goes back to the
  browser, not even in part, and never into logs or error messages.
- Anthropic, OpenAI (chat completions) and Mistral over plain httpx, no SDKs. Read from their
  documentation on 2026-12-26: Anthropic `output_config.format` (no number or array limits in
  the schema); OpenAI and Mistral `response_format` json_schema with `strict` (all fields
  required, nullable when optional). The adapter checks every answer against the full schema.
- Models live in configuration (`REM_ANTHROPIC_MODEL` and so on); step 9 compares them.
- Errors become plain codes: key rejected, no credit, too many requests, refused, unavailable.
  A provider's own message may quote the request, so it is never logged or shown.
- The app never switches provider by itself. While drawings stay inside, document reading
  always uses the AI on this computer (the AI page says so); otherwise it follows the default.
- The AI page lists every use of AI with what it would send; a test fails if a use in the code
  is missing from that list. Only owners add, choose or remove providers.

**Not tested**: real calls to the three providers (stand-in servers built from their
documentation are used; a live check needs a key from the owner), Mistral's 429 and quota
bodies (not documented; treated as "too many requests"), and a shop network with a proxy.
