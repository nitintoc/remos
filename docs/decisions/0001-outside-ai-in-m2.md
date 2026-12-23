# 0001 Optional outside AI providers move from M6 to M2

Date: 2026-12-22. Decided by: product owner.

**Context.** Most pilot shops have integrated graphics only. The bundled local AI then runs only a small model: fine for short structured tasks, slow and less reliable for writing quotes, drafting workflows or writing tools.

**Decision.** Anthropic, OpenAI and Mistral providers are built in M2, not M6. An owner can add one and choose it as the default or for single agents (`agents.provider`).

**Unchanged.** Local AI stays the default. Outside providers are off until an owner adds one. "Keep drawings inside" (rule 8) still blocks drawing and CAD content from them, and wages are blocked for every provider. Mail content is not sent to an outside provider until Google's rules are clarified (section 10.2). The owner sees which steps would send which data before switching one on.
