"use client";

// The quick test question (section 11.4). While AI works the blob speeds up and
// Cancel aborts the request; the server notices the closed connection and stops.
import { useEffect, useRef, useState } from "react";
import { Blob } from "@/components/Blob";
import { ApiError, api, type AiTestAnswer } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

type State =
  | { step: "idle" }
  | { step: "working" }
  | { step: "done"; result: AiTestAnswer }
  | { step: "cancelled" }
  | { step: "failed"; code: string };

export function AiTest({ autoStart = false, label }: { autoStart?: boolean; label?: string }) {
  const t = messages();
  const [state, setState] = useState<State>({ step: autoStart ? "working" : "idle" });
  const abort = useRef<AbortController | null>(null);

  function ask() {
    setState({ step: "working" });
    send();
  }

  function send() {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    api<AiTestAnswer>("/ai/test", { method: "POST", signal: controller.signal }).then(
      (result) => setState({ step: "done", result }),
      (err: unknown) => {
        const code = err instanceof ApiError ? err.code : "unknown";
        if (code === "cancelled") {
          // Unmounting also aborts; only an explicit Cancel shows a message.
          if (abort.current === controller) setState({ step: "cancelled" });
        } else setState({ step: "failed", code });
      },
    );
  }

  function cancel() {
    abort.current?.abort();
  }

  useEffect(() => {
    if (autoStart) send();
    return () => {
      const running = abort.current;
      abort.current = null;
      running?.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- run once on open
  }, []);

  const working = state.step === "working";
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {label && <p style={{ margin: 0 }}>{label}</p>}
      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
        <Blob size={72} cells={17} energy={working ? 1 : 0.4} />
        {working ? (
          <>
            <span role="status">{t.ai.working}</span>
            <button type="button" className="btn btn-outline" onClick={cancel}>{t.ai.cancel}</button>
          </>
        ) : (
          !autoStart && (
            <button type="button" className="btn btn-outline" onClick={ask}>{t.ai.testButton}</button>
          )
        )}
      </div>
      <div aria-live="polite">
        {state.step === "done" && (
          <div className="appear">
            <p style={{ margin: 0, fontSize: 18 }}>{state.result.answer}</p>
            <p className="quiet" style={{ margin: "6px 0 0" }}>{t.ai.answeredIn(state.result.seconds)}</p>
            <p className="quiet" style={{ margin: "2px 0 0" }}>
              {t.ai.answeredBy(state.result.provider === "local" ? t.outside.thisComputer : (t.outside.names[state.result.provider] ?? state.result.provider), state.result.model)}
            </p>
          </div>
        )}
        {state.step === "cancelled" && <p className="quiet" style={{ margin: 0 }}>{t.ai.cancelled}</p>}
        {state.step === "failed" && (
          <div role="alert" style={{ display: "flex", flexDirection: "column", gap: 10, alignItems: "flex-start" }}>
            <p className="error" style={{ margin: 0 }}>{errorText(state.code)}</p>
            {autoStart && <button type="button" className="btn btn-outline" onClick={ask}>{t.common.tryAgain}</button>}
          </div>
        )}
        {autoStart && state.step === "cancelled" && (
          <button type="button" className="btn btn-outline" onClick={ask}>{t.common.tryAgain}</button>
        )}
      </div>
    </div>
  );
}
