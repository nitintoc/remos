"use client";

// The builder (section 11.4) looks like a routing sheet: op number, name, who does it, and a tag
// Tool, Agent, Person or Action. The selected step is edited below the sheet. Every change is
// checked by the server; the main button says what to do first. Saving creates a version that is
// off; switching on needs everything the workflow uses to be on.
import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  api,
  type SavedWorkflow,
  type WorkflowCatalog,
  type WorkflowDefinition,
  type WorkflowProblem,
  type WorkflowStep,
} from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { StartRun } from "./StartRun";
import { StepEditor, problemText } from "./StepEditor";

export type BuilderStart = {
  name: string;
  definition: WorkflowDefinition;
  saved: { id: string; lineageId: string; version: number; activeVersion: number | null } | null;
  // Shown under the title, for example when the AI could not draft the workflow.
  notice?: string;
};

function who(step: WorkflowStep, catalog: WorkflowCatalog): string {
  const s = messages().workflows.step;
  if (step.type === "tool") return catalog.tools.find((x) => x.lineage_id === step.uses)?.name ?? "–";
  if (step.type === "agent") return catalog.agents.find((x) => x.lineage_id === step.uses)?.name ?? "–";
  if (step.type === "action") return s.actions[step.uses ?? ""] ?? "–";
  return s.person;
}

export function Builder({ start, catalog, onBack }: { start: BuilderStart; catalog: WorkflowCatalog; onBack: () => void }) {
  const t = messages().workflows;
  const b = t.builder;
  const [name, setName] = useState(start.name);
  const [def, setDef] = useState<WorkflowDefinition>(start.definition);
  const [selected, setSelected] = useState<string | null>(start.definition.steps[0]?.key ?? null);
  const [problems, setProblems] = useState<WorkflowProblem[]>([]);
  const [saved, setSaved] = useState(start.saved);
  const [dirty, setDirty] = useState(start.saved === null);
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);
  const checkRun = useRef(0);

  // The server checks every change (debounced); only the newest answer is shown.
  useEffect(() => {
    const n = ++checkRun.current;
    const timer = setTimeout(() => {
      api<{ problems: WorkflowProblem[] }>("/workflows/check", { method: "POST", body: { definition: def } }).then(
        (r) => n === checkRun.current && setProblems(r.problems),
        () => undefined,
      );
    }, 350);
    return () => clearTimeout(timer);
  }, [def]);

  function change(next: WorkflowDefinition) {
    setDef(next);
    setDirty(true);
    setNote(null);
  }

  function setStep(index: number, step: WorkflowStep) {
    change({ ...def, steps: def.steps.map((s, i) => (i === index ? step : s)) });
  }

  function sortSteps() {
    const sorted = [...def.steps].sort((x, y) => x.op - y.op);
    if (sorted.some((s, i) => s !== def.steps[i])) setDef({ ...def, steps: sorted });
  }

  async function addAfter(key: string | null) {
    try {
      const r = await api<{ definition: WorkflowDefinition }>("/workflows/add-step", { method: "POST", body: { definition: def, after: key } });
      const known = new Set(def.steps.map((s) => s.key));
      change(r.definition);
      setSelected(r.definition.steps.find((s) => !known.has(s.key))?.key ?? null);
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    }
  }

  function remove(key: string) {
    const index = def.steps.findIndex((s) => s.key === key);
    const steps = def.steps.filter((s) => s.key !== key);
    change({ ...def, steps });
    setSelected(steps[Math.max(0, index - 1)]?.key ?? null);
  }

  async function save() {
    setBusy(true);
    setNote(null);
    try {
      const body = { name, definition: def };
      const r = saved
        ? await api<SavedWorkflow>(`/workflows/${saved.lineageId}/versions`, { method: "POST", body: { ...body, base_version: saved.version } })
        : await api<SavedWorkflow>("/workflows", { method: "POST", body });
      setSaved({ id: r.id, lineageId: r.lineage_id, version: r.version, activeVersion: saved?.activeVersion ?? null });
      setDirty(false);
      setNote({ text: b.saved(r.version), bad: false });
    } catch (err) {
      if (err instanceof ApiError && err.fields.length) {
        setProblems(err.fields.map((f) => ({ field: f.field, code: f.code, blocks: "save" as const })));
      }
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    } finally {
      setBusy(false);
    }
  }

  async function switchOn() {
    if (!saved) return;
    setBusy(true);
    setNote(null);
    try {
      await api(`/workflows/${saved.lineageId}/active`, { method: "PUT", body: { version: saved.version } });
      setSaved({ ...saved, activeVersion: saved.version });
      setNote({ text: t.switchedOn(name), bad: false });
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    } finally {
      setBusy(false);
    }
  }

  async function switchOff() {
    if (!saved) return;
    setBusy(true);
    try {
      await api(`/workflows/${saved.lineageId}/active`, { method: "DELETE" });
      setSaved({ ...saved, activeVersion: null });
      setNote({ text: t.switchedOff(name), bad: false });
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    } finally {
      setBusy(false);
    }
  }

  // The main button: what to do next, in words.
  const saveBlocked = problems.some((p) => p.blocks === "save") || !name.trim();
  const firstSwitchProblem = problems.find((p) => p.blocks === "switch_on");
  function nextStepText(p: WorkflowProblem): string {
    if (p.code === "connect_email_first") return b.connectEmailFirst;
    if (p.code === "required" && p.field === "steps") return b.addStepFirst;
    const index = Number(p.field.split(".")[1]);
    const step = def.steps[index];
    return step ? b.switchFirst(who(step, catalog)) : b.fixFirst;
  }
  let main: { label: string; action: (() => void) | null };
  if (dirty) main = saveBlocked ? { label: name.trim() ? b.fixFirst : b.nameFirst, action: null } : { label: busy ? b.saving : b.save, action: () => void save() };
  else if (firstSwitchProblem) main = { label: nextStepText(firstSwitchProblem), action: null };
  else if (saved && saved.activeVersion === saved.version) main = { label: b.isOn, action: null };
  else main = { label: b.switchOn, action: () => void switchOn() };

  const index = def.steps.findIndex((s) => s.key === selected);
  const step = index >= 0 ? def.steps[index] : null;
  const general = problems.filter((p) => !p.field.startsWith("steps.") || p.field === "steps");
  const stepHas = (i: number) => problems.some((p) => p.field.startsWith(`steps.${i}.`) || p.field === `steps.${i}`);

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 24, maxWidth: 960 }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", justifyContent: "space-between" }}>
        <h1 style={{ margin: 0 }}>{start.saved ? name || start.name : b.newTitle}</h1>
        <button type="button" className="btn btn-link" onClick={onBack}>{b.cancel}</button>
      </div>
      {start.notice && <p role="status" style={{ margin: 0, maxWidth: 640 }}>{start.notice}</p>}

      <div style={{ display: "flex", flexWrap: "wrap", gap: 16 }}>
        <label className="field" style={{ flex: "2 1 260px" }}>
          <span>{b.name}</span>
          <input className="input" value={name} placeholder={b.namePlaceholder} maxLength={120}
            onChange={(e) => { setName(e.target.value); setDirty(true); }} />
        </label>
        <label className="field" style={{ flex: "2 1 260px" }}>
          <span>{b.trigger}</span>
          <select className="input" value={def.trigger.type}
            onChange={(e) => change({ ...def, trigger: { type: e.target.value as WorkflowDefinition["trigger"]["type"] } })}>
            <option value="request">{t.triggers.request}</option>
            <option value="email_received">{t.triggers.email_received}</option>
          </select>
        </label>
      </div>

      <section aria-labelledby="wf-sheet" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        <h2 id="wf-sheet" style={{ fontSize: 18, margin: 0 }}>{b.sheet}</h2>
        {def.steps.length === 0 ? (
          <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
            <p className="quiet" style={{ margin: 0 }}>{b.noSteps}</p>
            <button type="button" className="btn btn-outline" onClick={() => void addAfter(null)}>{b.addFirst}</button>
          </div>
        ) : (
          <div style={{ overflowX: "auto", border: "1px solid var(--line)", borderRadius: "var(--r-panel)" }}>
            <table style={{ width: "100%", borderCollapse: "collapse", minWidth: 520 }}>
              <thead>
                <tr className="quiet" style={{ textAlign: "left" }}>
                  <th style={{ padding: "10px 12px", width: 70 }}>{b.op}</th>
                  <th style={{ padding: "10px 12px" }}>{b.stepName}</th>
                  <th style={{ padding: "10px 12px" }}>{b.who}</th>
                  <th style={{ padding: "10px 12px", width: 90 }}></th>
                </tr>
              </thead>
              <tbody>
                {def.steps.map((s, i) => {
                  const isSelected = s.key === selected;
                  return (
                    <tr key={s.key} style={{ borderTop: "1px solid var(--line)", background: isSelected ? "var(--panel)" : undefined }}>
                      <td style={{ padding: "10px 12px", fontVariantNumeric: "tabular-nums" }}>{s.op}</td>
                      <td style={{ padding: "10px 12px" }}>
                        <button type="button" className="btn btn-link" aria-pressed={isSelected} aria-label={b.select(s.op, s.name)}
                          onClick={() => setSelected(s.key)} style={{ padding: 0, minHeight: 0, textAlign: "left" }}>
                          {s.name}
                        </button>
                        {stepHas(i) && <span className="error" aria-hidden="true"> ●</span>}
                      </td>
                      <td style={{ padding: "10px 12px" }}>{who(s, catalog)}</td>
                      <td style={{ padding: "10px 12px" }}><span className="chip">{b.tag[s.type]}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {step && (
        <StepEditor key={step.key} step={step} index={index} definition={def} catalog={catalog} problems={problems}
          onChange={(s) => setStep(index, s)} onOpBlur={sortSteps}
          onAddAfter={() => void addAfter(step.key)} onRemove={() => remove(step.key)} />
      )}

      {general.length > 0 && (
        <ul className="error" style={{ margin: 0, paddingLeft: 20 }}>
          {general.map((p) => <li key={p.field + p.code}>{problemText(p)}</li>)}
        </ul>
      )}
      {testing && saved && !dirty && (
        <StartRun name={name || start.name} lineageId={saved.lineageId} mode="test" versionId={saved.id} onCancel={() => setTesting(false)} />
      )}
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <button type="button" className="btn btn-main" disabled={!main.action || busy} onClick={() => main.action?.()}>{main.label}</button>
        {!dirty && saved?.activeVersion === saved?.version && saved && (
          <button type="button" className="btn btn-outline" disabled={busy} onClick={() => void switchOff()}>{b.switchOff}</button>
        )}
        {!dirty && saved && !testing && !saveBlocked && (
          <button type="button" className="btn btn-outline" disabled={busy} aria-describedby="wf-test-hint" onClick={() => setTesting(true)}>{b.test}</button>
        )}
        {dirty && saved && <span className="quiet">{b.unsaved}</span>}
      </div>
      <p id="wf-test-hint" className="quiet" style={{ margin: 0 }}>{dirty ? b.saveBeforeTest : b.testHint}</p>
      <p role="status" className={note?.bad ? "error" : "quiet"} style={{ margin: 0 }}>{note?.text}</p>
    </div>
  );
}
