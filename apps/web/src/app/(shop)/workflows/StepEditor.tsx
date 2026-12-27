"use client";

// The selected step: who does it, what it gets, "What should happen" and "Ask me" (section 11.4).
// Each input is an earlier result, a fixed value, or a question to a person (SPEC 6.1). The
// server checks formats and order; its problems are shown next to the field they concern.
import { useState } from "react";
import type { StepInput, ToolField, WorkflowCatalog, WorkflowDefinition, WorkflowProblem, WorkflowStep } from "@/lib/api";
import { messages } from "@/lib/i18n";
import { RowsEditor, rowFrom, toField, type Row } from "../tools/ToolEditor";

type Option = { value: string; label: string };
const TYPES: WorkflowStep["type"][] = ["agent", "tool", "person", "action"];

export function problemText(p: WorkflowProblem, where?: string): string {
  const text = messages().workflows.problems[p.code] ?? messages().workflows.problems.invalid;
  return where ? `${where}: ${text}` : text;
}

function describe(f: ToolField): string {
  return f.unit ? `${f.label} (${f.unit})` : f.label;
}

function resultsOf(step: WorkflowStep, catalog: WorkflowCatalog): ToolField[] {
  if (step.type === "tool") return catalog.tools.find((t) => t.lineage_id === step.uses)?.outputs ?? [];
  if (step.type === "agent") return catalog.agents.find((a) => a.lineage_id === step.uses)?.outputs ?? [];
  if (step.type === "person") return step.outputs ?? [];
  return [];
}

// Everything a step may use: the request's fields and the results of earlier steps, including
// the fields of an asset an agent picked ("a3.machine.rate_per_hour").
function refOptions(def: WorkflowDefinition, step: WorkflowStep, catalog: WorkflowCatalog): Option[] {
  const s = messages().workflows.step;
  const options: Option[] = catalog.trigger_fields.map((f) => ({ value: `trigger.${f.name}`, label: `${s.request}: ${describe(f)}` }));
  for (const earlier of def.steps) {
    if (earlier.op >= step.op) continue;
    for (const out of resultsOf(earlier, catalog)) {
      const at = `${earlier.op} ${earlier.name}`;
      options.push({ value: `${earlier.key}.${out.name}`, label: `${at}: ${describe(out)}` });
      if (out.type === "asset") {
        for (const f of catalog.asset_fields[out.kind ?? ""] ?? []) {
          options.push({ value: `${earlier.key}.${out.name}.${f.name}`, label: `${at}: ${out.label} → ${describe(f)}` });
        }
      }
    }
  }
  return options;
}

function modeOf(input: StepInput | undefined): "ref" | "value" | "person" {
  if (input === undefined || typeof input === "string") return "ref";
  return "person" in input ? "person" : "value";
}

function typedValue(raw: string, spec: ToolField | undefined): string | number | boolean {
  if (spec?.type === "number") {
    const n = Number(raw.replace(",", "."));
    return raw.trim() !== "" && Number.isFinite(n) ? n : raw;
  }
  if (spec?.type === "yes_no") return raw === "yes";
  return raw;
}

function InputRow({ name, spec, input, options, problem, onChange, onRemove }: {
  name: string; spec?: ToolField; input: StepInput | undefined; options: Option[];
  problem?: WorkflowProblem; onChange: (v: StepInput) => void; onRemove?: () => void;
}) {
  const s = messages().workflows.step;
  const mode = modeOf(input);
  const label = spec ? describe(spec) : name;
  const errorId = `in-${name}-error`;
  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, padding: "10px 0", borderTop: "1px solid var(--line)" }}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
        <span style={{ flex: "1 1 160px", minWidth: 0 }}>{label}</span>
        <select className="input" aria-label={s.fromLabel(label)} value={mode} style={{ flex: "1 1 150px", minWidth: 0 }}
          onChange={(e) => {
            const m = e.target.value;
            onChange(m === "ref" ? "" : m === "value" ? { value: "" } : { person: label });
          }}>
          {(["ref", "value", "person"] as const).map((m) => <option key={m} value={m}>{s.from[m]}</option>)}
        </select>
        {onRemove && <button type="button" className="btn btn-link" aria-label={s.removeInput(name)} onClick={onRemove}>×</button>}
      </div>
      {mode === "ref" && (
        <select className="input" aria-label={label} aria-invalid={!!problem} aria-describedby={problem ? errorId : undefined}
          value={typeof input === "string" ? input : ""} onChange={(e) => onChange(e.target.value)}>
          <option value="">{s.pick}</option>
          {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          {typeof input === "string" && input && !options.some((o) => o.value === input) && <option value={input}>{input}</option>}
        </select>
      )}
      {mode === "value" && input && typeof input === "object" && "value" in input && (
        spec?.type === "yes_no" ? (
          <select className="input" aria-label={s.valueLabel(label)} value={input.value === true ? "yes" : "no"}
            onChange={(e) => onChange({ value: e.target.value === "yes" })}>
            <option value="yes">Yes</option>
            <option value="no">No</option>
          </select>
        ) : (
          <input className="input" aria-label={s.valueLabel(label)} aria-invalid={!!problem} aria-describedby={problem ? errorId : undefined}
            value={String(input.value)} onChange={(e) => onChange({ value: typedValue(e.target.value, spec) })} />
        )
      )}
      {mode === "person" && input && typeof input === "object" && "person" in input && (
        <input className="input" aria-label={s.questionLabel(label)} value={input.person} maxLength={200}
          onChange={(e) => onChange({ person: e.target.value })} />
      )}
      {problem && <p id={errorId} className="error" style={{ margin: 0 }}>{problemText(problem)}</p>}
    </div>
  );
}

export function StepEditor({ step, index, definition, catalog, problems, onChange, onOpBlur, onAddAfter, onRemove }: {
  step: WorkflowStep; index: number; definition: WorkflowDefinition; catalog: WorkflowCatalog; problems: WorkflowProblem[];
  onChange: (s: WorkflowStep) => void; onOpBlur: () => void; onAddAfter: () => void; onRemove: () => void;
}) {
  const t = messages().workflows;
  const s = t.step;
  const [newInput, setNewInput] = useState("");
  const [rows, setRows] = useState<Row[]>((step.outputs ?? []).map(rowFrom));
  const at = `steps.${index}`;
  const problemAt = (field: string) => problems.find((p) => p.field === `${at}.${field}`);
  const options = refOptions(definition, step, catalog);
  const set = (patch: Partial<WorkflowStep>) => onChange({ ...step, ...patch });

  const tool = step.type === "tool" ? catalog.tools.find((x) => x.lineage_id === step.uses) : undefined;
  const agent = step.type === "agent" ? catalog.agents.find((x) => x.lineage_id === step.uses) : undefined;
  const declared: ToolField[] | null =
    step.type === "tool" ? (tool?.inputs ?? []) : step.type === "action" ? (catalog.actions[step.uses ?? ""] ?? []) : null;
  const inputNames = declared ? declared.map((f) => f.name) : Object.keys(step.in);
  const stepProblems = problems.filter(
    (p) => (p.field.startsWith(`${at}.`) || p.field === at) && !p.field.startsWith(`${at}.in.`),
  );

  function changeType(type: WorkflowStep["type"]) {
    onChange({
      key: step.key, op: step.op, name: step.name, type, in: {},
      ask: type === "action" ? "always" : step.ask === "always" && step.type === "action" ? "unsure" : step.ask,
      uses: type === "action" ? "send_email" : null,
      ...(type === "agent" || type === "person" ? { instruction: step.instruction ?? "" } : {}),
      ...(type === "person" ? { outputs: [] } : {}),
    });
    setRows([]);
  }

  return (
    <section aria-labelledby="wf-step" className="panel" style={{ padding: 20, display: "flex", flexDirection: "column", gap: 18 }}>
      <h2 id="wf-step" style={{ fontSize: 18, margin: 0 }}>{s.title}</h2>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12 }}>
        <label className="field" style={{ flex: "0 1 110px" }}>
          <span>{s.op}</span>
          <input className="input" type="number" min={1} max={9999} value={step.op} aria-invalid={!!problemAt("op")}
            onChange={(e) => set({ op: Number(e.target.value) || 0 })} onBlur={onOpBlur} />
        </label>
        <label className="field" style={{ flex: "3 1 240px" }}>
          <span>{s.name}</span>
          <input className="input" value={step.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label className="field" style={{ flex: "1 1 160px" }}>
          <span>{s.type}</span>
          <select className="input" value={step.type} onChange={(e) => changeType(e.target.value as WorkflowStep["type"])}>
            {TYPES.map((x) => <option key={x} value={x}>{t.builder.tag[x]}</option>)}
          </select>
        </label>
      </div>

      {step.type !== "person" && (
        <label className="field">
          <span>{s.uses[step.type]}</span>
          <select className="input" value={step.uses ?? ""} aria-invalid={!!problemAt("uses")}
            onChange={(e) => set({ uses: e.target.value || null, in: {}, context: undefined })}>
            <option value="">{s.choose}</option>
            {step.type === "tool" && catalog.tools.map((x) => <option key={x.lineage_id} value={x.lineage_id}>{x.name}{x.on ? "" : ` ${s.off}`}</option>)}
            {step.type === "agent" && catalog.agents.map((x) => <option key={x.lineage_id} value={x.lineage_id}>{x.name}{x.on ? "" : ` ${s.off}`}</option>)}
            {step.type === "action" && Object.keys(catalog.actions).map((x) => <option key={x} value={x}>{s.actions[x] ?? x}</option>)}
          </select>
        </label>
      )}

      {step.type === "person" && (
        <RowsEditor legend={s.outputs} hint={s.outputsHint} rows={rows} addLabel={s.addOutput} idPrefix={`wf-out-${step.key}`}
          rowWord={s.output} onChange={(next) => { setRows(next); set({ outputs: next.map(toField) as unknown as ToolField[] }); }} />
      )}

      <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 4 }}>
        <legend style={{ padding: 0, fontSize: 18 }}>{s.inputs}</legend>
        <p className="quiet" style={{ margin: "0 0 6px" }}>{s.inputsHint}</p>
        {step.type === "agent" && inputNames.length === 0 && <p role="note" style={{ margin: "0 0 6px" }}>{s.agentGetsNothing}</p>}
        {inputNames.map((name) => (
          <InputRow key={name} name={name} spec={declared?.find((f) => f.name === name)} input={step.in[name]} options={options}
            problem={problemAt(`in.${name}`)}
            onChange={(v) => set({ in: { ...step.in, [name]: v } })}
            onRemove={declared ? undefined : () => { const rest = { ...step.in }; delete rest[name]; set({ in: rest }); }} />
        ))}
        {problems.filter((p) => p.field.startsWith(`${at}.in.`) && !inputNames.includes(p.field.split(".")[3] ?? "")).map((p) => (
          <p key={p.field + p.code} className="error" style={{ margin: 0 }}>{problemText(p, p.field.split(".")[3])}</p>
        ))}
        {!declared && (
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", paddingTop: 8 }}>
            <input className="input" aria-label={s.inputName} placeholder={s.inputName} value={newInput} spellCheck={false}
              autoCapitalize="off" onChange={(e) => setNewInput(e.target.value)} style={{ flex: "0 1 220px", minWidth: 0 }} />
            <button type="button" className="btn btn-link" disabled={!/^[a-z][a-z0-9_]{0,39}$/.test(newInput) || newInput in step.in}
              onClick={() => { set({ in: { ...step.in, [newInput]: "" } }); setNewInput(""); }}>{s.addInput}</button>
          </div>
        )}
      </fieldset>

      {agent && (
        <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 8 }}>
          <legend style={{ padding: 0, fontSize: 18 }}>{s.context}</legend>
          {[...agent.asset_kinds, "similar_jobs"].map((k) => {
            const on = (step.context ?? []).includes(k);
            const names = messages().assets.kinds as Record<string, string>;
            return (
              <label key={k} style={{ display: "flex", gap: 10, alignItems: "center" }}>
                <input type="checkbox" checked={on} style={{ width: 20, height: 20 }}
                  onChange={() => set({ context: on ? (step.context ?? []).filter((x) => x !== k) : [...(step.context ?? []), k] })} />
                <span>{k === "similar_jobs" ? s.similarJobs : (names[k] ?? k)}</span>
              </label>
            );
          })}
        </fieldset>
      )}

      {(step.type === "agent" || step.type === "person") && (
        <label className="field">
          <span>{s.instruction}</span>
          <span className="quiet">{s.instructionHint}</span>
          <textarea className="input" rows={3} maxLength={2000} value={step.instruction ?? ""} style={{ padding: 10, resize: "vertical" }}
            onChange={(e) => set({ instruction: e.target.value })} />
        </label>
      )}

      <label className="field" style={{ maxWidth: 280 }}>
        <span>{s.ask}</span>
        <select className="input" value={step.ask} disabled={step.type === "action"} aria-invalid={!!problemAt("ask")}
          onChange={(e) => set({ ask: e.target.value as WorkflowStep["ask"] })}>
          {(["always", "unsure", "never"] as const).map((a) => <option key={a} value={a}>{s.askOptions[a]}</option>)}
        </select>
        {step.type === "action" && <span className="quiet">{s.askAction}</span>}
      </label>

      {stepProblems.length > 0 && (
        <ul className="error" style={{ margin: 0, paddingLeft: 20 }}>
          {stepProblems.map((p) => <li key={p.field + p.code}>{problemText(p)}</li>)}
        </ul>
      )}
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
        <button type="button" className="btn btn-outline" onClick={onAddAfter}>{t.builder.addAfter}</button>
        <button type="button" className="btn btn-link" onClick={onRemove}>{t.builder.remove}</button>
      </div>
    </section>
  );
}
