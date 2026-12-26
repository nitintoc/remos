-- M2 step 8: outside AI providers (decisions 0001 and 0018).

-- Which outside providers a shop has added: references into the secret store, never keys.
alter table ai_settings
  add column secret_refs jsonb not null default '{}'
    check (jsonb_typeof(secret_refs) = 'object'),
  add constraint ai_settings_known_providers
    check (providers <@ array['local', 'anthropic', 'openai', 'mistral']);
