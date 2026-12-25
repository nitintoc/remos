"""The shop's AI settings and the usage record (tables ai_settings and ai_calls)."""

from uuid import UUID

from sqlalchemy import Connection, text

from app.ai.types import AiSettings, CallRecord
from app.core.db import org_transaction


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
