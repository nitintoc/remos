# 0009 AI adapter, queue and usage record (M2 step 2)

**Decided**
- `app/ai` is the only code that talks to AI. A provider returns raw text; the adapter does everything that must hold for every provider: choose the provider the owner allowed (no fallback, section 8.1), enforce labels (rule 8 fails closed: only `is_inside is True` counts as inside; rule 9 blocks wages for every provider), wait for a slot (one at a time per provider by default), validate against the Pydantic output model, retry once with the field errors (not the rejected answer), then `ai_invalid_output` so a person takes over.
- The output schema is a Pydantic model; its JSON schema goes to llama-server as `response_format: json_schema`. No jsonschema dependency.
- Errors are codes only. Provider exceptions are logged by type, never by message, since they may quote content.
- `ai_calls` records purpose, provider, model, tokens, duration, retry and outcome, including blocked and cancelled calls. It has no column for prompts or answers. Append-only, forced RLS.
- Images travel as base64 only; `ContentPart` has no URL field. `purpose` is a short code so content cannot slip into the record.
- Cancel: the browser aborts the request, the route sees the disconnect and cancels the call. This needs plain ASGI middleware: Starlette's `BaseHTTPMiddleware` hides disconnects, so `SameOriginMiddleware` was rewritten (same check). Next's proxy timeout is raised to 10 minutes (default 30 s cut slow answers).
- A shop without an `ai_settings` row gets the defaults: local only, keep drawings inside. Only owners change the switch.
- httpx moves to runtime dependencies (BSD-3-Clause) instead of provider SDKs, as approved.

**Not yet**: outside providers (step 8), purpose-specific prompts (agents, M3), packaging the model (step 10).
