"""The shop's AI settings and the usage record (tables ai_settings and ai_calls)."""

import json
from uuid import UUID

from sqlalchemy import Connection, text

from app.ai.types import AiError, AiSettings, CallRecord
from app.core.db import org_transaction
from app.core.secrets import secret_store


def load(conn: Connection) -> AiSettings:
    """A shop without a row has the defaults: the bundled AI only, drawings stay inside."""
    row = conn.execute(
        text("select providers, default_provider, keep_files_inside, intro_seen from ai_settings")
    ).one_or_none()
    if row is None:
        return AiSettings.defaults()
    return AiSettings(
        providers=tuple(row.providers),
        default_provider=row.default_provider,
        keep_files_inside=row.keep_files_inside,
        intro_seen=row.intro_seen,
    )


_UPSERT = """
insert into ai_settings (org_id, providers, default_provider, {col})
values (app_org_id(), array['local'], 'local', :value)
on conflict (org_id) do update set {col} = excluded.{col}
"""


def set_keep_files_inside(conn: Connection, value: bool) -> None:
    conn.execute(text(_UPSERT.format(col="keep_files_inside")), {"value": value})


def set_intro_seen(conn: Connection) -> None:
    conn.execute(text(_UPSERT.format(col="intro_seen")), {"value": True})


def record_call(org_id: UUID, call: CallRecord) -> None:
    """Adds one ai_calls row. Provider, model, tokens, time and outcome: no content."""
    with org_transaction(org_id) as conn:
        conn.execute(
            text(
                "insert into ai_calls (org_id, purpose, provider, model, status, prompt_tokens,"
                " output_tokens, duration_ms, retried) values (app_org_id(), :purpose, :provider,"
                " :model, :status, :prompt_tokens, :output_tokens, :duration_ms, :retried)"
            ),
            {
                "purpose": call.purpose,
                "provider": call.provider,
                "model": call.model,
                "status": call.status,
                "prompt_tokens": call.prompt_tokens,
                "output_tokens": call.output_tokens,
                "duration_ms": call.duration_ms,
                "retried": call.retried,
            },
        )


# --- outside providers (step 8) ---------------------------------------------------------------

OUTSIDE = ("anthropic", "openai", "mistral")


def _row(conn: Connection) -> tuple[list[str], str, dict[str, str]]:
    row = conn.execute(
        text("select providers, default_provider, secret_refs from ai_settings for update")
    ).one_or_none()
    if row is None:
        return ["local"], "local", {}
    return list(row.providers), row.default_provider, dict(row.secret_refs)


def _save(conn: Connection, providers: list[str], default: str, refs: dict[str, str]) -> None:
    conn.execute(
        text(
            "insert into ai_settings (org_id, providers, default_provider, secret_refs) "
            "values (app_org_id(), :p, :d, cast(:r as jsonb)) on conflict (org_id) do update "
            "set providers = excluded.providers, default_provider = excluded.default_provider, "
            "secret_refs = excluded.secret_refs"
        ),
        {"p": providers, "d": default, "r": json.dumps(refs)},
    )


def add_provider(conn: Connection, org_id: UUID, name: str, key: str) -> None:
    """Keeps a checked key in the secret store; the database gets only its reference."""
    providers, default, refs = _row(conn)
    store = secret_store()
    old = refs.get(name)
    refs[name] = store.put(org_id, key)
    if name not in providers:
        providers.append(name)
    _save(conn, providers, default, refs)
    store.delete(org_id, old)  # a replaced key


def remove_provider(conn: Connection, org_id: UUID, name: str) -> None:
    """Removes a provider and its key. If it was the default, the AI on this computer is."""
    providers, default, refs = _row(conn)
    ref = refs.pop(name, None)
    providers = [p for p in providers if p != name]
    _save(conn, providers, "local" if default == name else default, refs)
    secret_store().delete(org_id, ref)


def set_default_provider(conn: Connection, name: str) -> None:
    providers, _, refs = _row(conn)
    if name not in providers:
        raise AiError("provider_not_allowed")
    _save(conn, providers, name, refs)


def provider_key(org_id: UUID, name: str) -> str | None:
    """The shop's key for an outside provider, read from the secret store for one call."""
    with org_transaction(org_id) as conn:
        ref = conn.execute(
            text("select secret_refs ->> :n from ai_settings"), {"n": name}
        ).scalar_one_or_none()
    return secret_store().read(org_id, ref)
