"use client";

// AI (section 11.4): status of the local AI, a test button and the switch for drawings.
import { useCallback, useEffect, useState } from "react";
import { AiTest } from "@/components/AiTest";
import { useSession } from "@/components/session";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type AiStatus } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { OutsideProviders } from "./Outside";

export default function AiPage() {
  const t = messages();
  const me = useSession();
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState("");

  const load = useCallback(() => {
    api<AiStatus>("/ai/status").then(setStatus, (err: unknown) =>
      setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
  }, []);
  useEffect(load, [load]);

  function retry() {
    setError("");
    load();
  }

  async function toggle(value: boolean) {
    // The switch moves at once; if saving fails it moves back and says why.
    setSaving(true);
    setNote("");
    setStatus((s) => (s ? { ...s, keep_files_inside: value } : s));
    try {
      await api("/ai/settings", { method: "PUT", body: { keep_files_inside: value } });
      setNote(t.ai.saved);
    } catch (err) {
      setStatus((s) => (s ? { ...s, keep_files_inside: !value } : s));
      setNote(errorText(err instanceof ApiError ? err.code : "unknown"));
    } finally {
      setSaving(false);
    }
  }

  if (error) return <LoadError message={error} onRetry={retry} />;
  if (!status) return <Loading />;
  const owner = me.user.role === "owner";
  const local = status.local;

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 40, maxWidth: 760 }}>
      <h1>{t.ai.title}</h1>

      <section aria-labelledby="ai-local" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <h2 id="ai-local">{t.ai.localTitle}</h2>
        <p style={{ margin: 0 }} data-state={local.state}>{t.ai.state[local.state]}</p>
        <p className="quiet" style={{ margin: 0 }}>{t.ai.model}: {local.model}</p>
        {t.ai.runsOn[local.runs_on] && <p className="quiet" style={{ margin: 0 }}>{t.ai.runsOn[local.runs_on]}</p>}
        {status.waiting > 0 && <p className="quiet" style={{ margin: 0 }}>{t.ai.waiting(status.waiting)}</p>}
      </section>

      <section aria-labelledby="ai-test" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
        <h2 id="ai-test">{t.ai.testTitle}</h2>
        <AiTest />
      </section>

      <section aria-labelledby="ai-drawings" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="ai-drawings">{t.ai.drawingsTitle}</h2>
        <label style={{ display: "flex", gap: 12, alignItems: "center", fontSize: 18 }}>
          <input type="checkbox" role="switch" checked={status.keep_files_inside} disabled={!owner || saving}
            onChange={(e) => void toggle(e.target.checked)} aria-describedby="ai-drawings-note"
            style={{ width: 22, height: 22 }} />
          {t.ai.keepInside}
        </label>
        <p id="ai-drawings-note" className="quiet" style={{ margin: 0 }}>
          {status.keep_files_inside ? t.ai.keepInsideOn : t.ai.keepInsideOff}
          {!owner && ` ${t.ai.ownerOnly}`}
        </p>
        <p role="status" className="quiet" style={{ margin: 0, minHeight: "1.5em" }}>{note}</p>
      </section>

      <section aria-labelledby="ai-outside" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="ai-outside">{t.outside.title}</h2>
        <p style={{ margin: 0 }}>
          {status.default_provider === "local" ? t.outside.usingLocal : t.outside.usingOutside(t.outside.names[status.default_provider] ?? status.default_provider)}
        </p>
        <OutsideProviders owner={owner} onChanged={load} />
      </section>
    </div>
  );
}
