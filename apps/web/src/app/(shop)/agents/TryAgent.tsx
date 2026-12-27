"use client";

// "Try it" for one agent version: example values in, the agent's answer out, with the checks the
// app made and whether a person would be asked. Nothing is saved and nothing is sent. While the
// AI works the blob speeds up, and Cancel stops the request.
import { useEffect, useRef, useState } from "react";
import { Blob } from "@/components/Blob";
import { ApiError, api, type AgentResult } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

type Value = { key: number; name: string; value: string; unit: string; fromDocument: boolean };
type State =
  | { step: "idle" }
  | { step: "working" }
  | { step: "done"; result: AgentResult }
  | { step: "cancelled" }
  | { step: "failed"; text: string };

let nextKey = 1;
const newValue = (): Value => ({ key: nextKey++, name: "", value: "", unit: "", fromDocument: false });

function shown(value: unknown): string {
  if (value === null || value === undefined || value === "") return messages().agents.trial.missing;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (Array.isArray(value)) return value.map(shown).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function TryAgent({ agentId }: { agentId: string }) {
  const t = messages();
  const tr = t.agents.trial;
  const [values, setValues] = useState<Value[]>([newValue()]);
  const [instruction, setInstruction] = useState("");
  const [state, setState] = useState<State>({ step: "idle" });
  const abort = useRef<AbortController | null>(null);
  const set = (key: number, patch: Partial<Value>) => setValues((vs) => vs.map((v) => (v.key === key ? { ...v, ...patch } : v)));

  useEffect(() => () => {
    const running = abort.current;
    abort.current = null;
    running?.abort();
  }, []);

  function run() {
    abort.current?.abort();
    const controller = new AbortController();
    abort.current = controller;
    setState({ step: "working" });
    const inputs = values
      .filter((v) => v.name.trim())
      .map((v) => ({ name: v.name.trim(), value: v.value, unit: v.unit.trim() || null, from_document: v.fromDocument }));
    api<AgentResult>(`/agents/versions/${agentId}/try`, {
      method: "POST",
      body: { inputs, instruction },
      signal: controller.signal,
    }).then(
      (result) => setState({ step: "done", result }),
      (err: unknown) => {
        const code = err instanceof ApiError ? err.code : "unknown";
        if (code === "cancelled") {
          if (abort.current === controller) setState({ step: "cancelled" });
        } else setState({ step: "failed", text: errorText(code) });
      },
    );
  }

  const working = state.step === "working";
  const aiName = (p: string) => (p === "local" ? t.outside.thisComputer : (t.outside.names[p] ?? p));
  return (
    <section aria-label={tr.title} style={{ display: "flex", flexDirection: "column", gap: 16, borderTop: "1px solid var(--line)", paddingTop: 16 }}>
      <p className="quiet" style={{ margin: 0 }}>{tr.lead}</p>
      <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 8 }}>
        <legend style={{ padding: 0, fontSize: 18 }}>{tr.values}</legend>
        <p className="quiet" style={{ margin: 0 }}>{tr.valuesHint}</p>
        {values.map((v, i) => (
          <div key={v.key} style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <input className="input" aria-label={`${tr.valueName} ${i + 1}`} placeholder={tr.valueName} value={v.name} spellCheck={false}
              autoCapitalize="off" onChange={(e) => set(v.key, { name: e.target.value })}
              style={{ flex: "1 1 120px", minWidth: 0, fontFamily: "ui-monospace, Menlo, Consolas, monospace" }} />
            <textarea className="input" aria-label={`${tr.value} ${i + 1}`} placeholder={tr.value} value={v.value} rows={v.fromDocument ? 4 : 1}
              onChange={(e) => set(v.key, { value: e.target.value })} style={{ flex: "3 1 220px", minWidth: 0, padding: 10, resize: "vertical" }} />
            <input className="input" aria-label={`${tr.unit} ${i + 1}`} placeholder={tr.unit} value={v.unit}
              onChange={(e) => set(v.key, { unit: e.target.value })} style={{ flex: "0 1 90px", minWidth: 0 }} />
            <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input type="checkbox" checked={v.fromDocument} onChange={(e) => set(v.key, { fromDocument: e.target.checked })} style={{ width: 20, height: 20 }} />
              <span>{tr.fromDocument}</span>
            </label>
            <button type="button" className="btn btn-link" aria-label={tr.removeValue(v.name)}
              onClick={() => setValues((vs) => vs.filter((x) => x.key !== v.key))}>×</button>
          </div>
        ))}
        <div><button type="button" className="btn btn-link" onClick={() => setValues((vs) => [...vs, newValue()])}>{tr.addValue}</button></div>
      </fieldset>
      <label className="field">
        <span>{tr.instruction}</span>
        <textarea className="input" value={instruction} rows={2} maxLength={2000} onChange={(e) => setInstruction(e.target.value)}
          style={{ padding: 10, resize: "vertical" }} />
      </label>
      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
        <Blob size={56} cells={17} energy={working ? 1 : 0.4} />
        {working ? (
          <>
            <span role="status">{tr.working}</span>
            <button type="button" className="btn btn-outline" onClick={() => abort.current?.abort()}>{tr.cancel}</button>
          </>
        ) : (
          <button type="button" className="btn btn-main" onClick={run}>{tr.run}</button>
        )}
      </div>
      <div aria-live="polite">
        {state.step === "cancelled" && <p className="quiet" style={{ margin: 0 }}>{tr.cancelled}</p>}
        {state.step === "failed" && <p role="alert" className="error" style={{ margin: 0 }}>{state.text}</p>}
        {state.step === "done" && <Result result={state.result} aiName={aiName} />}
      </div>
    </section>
  );
}

function Result({ result, aiName }: { result: AgentResult; aiName: (p: string) => string }) {
  const tr = messages().agents.trial;
  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
      {result.asks_person ? (
        <div>
          <p style={{ margin: 0, fontWeight: 600 }}>{tr.asks}</p>
          <ul style={{ margin: "4px 0 0", paddingLeft: 20 }}>
            {(result.problems.length ? result.problems : ["always"]).map((p) => (
              <li key={p}>{tr.problems[p] ?? messages().agents.form.askOptions.always}</li>
            ))}
          </ul>
        </div>
      ) : (
        <p style={{ margin: 0, fontWeight: 600 }}>{tr.fine}</p>
      )}
      {result.outputs && (
        <dl style={{ margin: 0, display: "grid", gap: 10 }}>
          {Object.entries(result.outputs).map(([name, value]) => (
            <div key={name}>
              <dt className="quiet" style={{ fontFamily: "ui-monospace, Menlo, Consolas, monospace" }}>{name}</dt>
              <dd style={{ margin: 0, whiteSpace: "pre-wrap" }}>{shown(value)}</dd>
            </div>
          ))}
        </dl>
      )}
      {result.question && <p style={{ margin: 0 }}><span className="quiet">{tr.question}: </span>{result.question}</p>}
      {result.reason && <p style={{ margin: 0 }}><span className="quiet">{tr.reason}: </span>{result.reason}</p>}
      {result.based_on.length > 0 && (
        <p className="quiet" style={{ margin: 0, overflowWrap: "anywhere" }}>{tr.basedOn}: {result.based_on.join(", ")}</p>
      )}
      {result.tool_calls.length > 0 && (
        <div>
          <p className="quiet" style={{ margin: 0 }}>{tr.toolCalls}</p>
          <ul style={{ margin: "4px 0 0", paddingLeft: 20 }}>
            {result.tool_calls.map((c, i) => (
              <li key={i}>
                {c.tool}: {c.outputs ? Object.entries(c.outputs).map(([k, v]) => `${k} = ${shown(v)}`).join("; ") : tr.toolFailed}
              </li>
            ))}
          </ul>
        </div>
      )}
      {result.provider && <p className="quiet" style={{ margin: 0 }}>{tr.answeredBy(aiName(result.provider))}</p>}
    </div>
  );
}
