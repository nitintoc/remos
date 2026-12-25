"use client";

// "Your AI is ready" (section 11.4): opens over Home the first time only. It shows a quick
// test answer and "Continue". It never asks where AI should run.
import { useEffect, useRef, useState } from "react";
import { AiTest } from "@/components/AiTest";
import { api, type AiStatus } from "@/lib/api";
import { messages } from "@/lib/i18n";

export function AiIntro() {
  const t = messages();
  const [status, setStatus] = useState<AiStatus | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    api<AiStatus>("/ai/status").then(setStatus, () => undefined); // no status: no page; Home still works
  }, []);

  const show = status !== null && !status.intro_seen;
  useEffect(() => {
    if (show && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [show]);

  function done() {
    void api("/ai/intro-seen", { method: "POST" }).catch(() => undefined);
    setStatus((s) => (s ? { ...s, intro_seen: true } : s));
  }

  if (!show) return null;
  const ready = status.local.state === "ready";
  const runsOn = t.ai.runsOn[status.local.runs_on];
  return (
    <dialog ref={dialog} aria-labelledby="ai-intro-title" onClose={done} className="panel"
      style={{ maxWidth: 620, width: "calc(100% - 32px)", padding: 32, color: "var(--text)" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
        <p className="quiet" style={{ margin: 0 }}>{t.ai.introLabel}</p>
        <h1 id="ai-intro-title" style={{ margin: 0 }}>{ready ? t.ai.introReady : t.ai.introNotReady}</h1>
        {runsOn && <p className="quiet" style={{ margin: 0 }}>{runsOn}</p>}
        {ready ? <AiTest autoStart label={t.ai.introTest} /> : <p style={{ margin: 0 }}>{t.ai.state[status.local.state]}</p>}
        <form method="dialog">
          <button type="submit" className="btn btn-main">{t.common.continue}</button>
        </form>
      </div>
    </dialog>
  );
}
