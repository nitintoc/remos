"use client";

// The agent form (section 11.4): name, job, tools, what it may see, results, when to ask and
// which AI. Saving creates a version that is off. The server checks everything again and says
// which field is wrong; an agent can never give back a price (rule 6). A new agent can be
// described in words: the AI fills in the fields and nothing is saved until the person saves.
import { useEffect, useRef, useState } from "react";
import { Blob } from "@/components/Blob";
import { ApiError, api, type AgentAsk, type AgentDefinition, type AgentOptions, type FieldError, type SavedAgent } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { KINDS, RowsEditor, emptyRow, rowFrom, toField, type Kind, type Row } from "../tools/ToolEditor";

export type FormStart = { definition: AgentDefinition | null; lineageId?: string; baseVersion?: number };

const ASKS: AgentAsk[] = ["unsure", "always", "never"];
// An agent may give back one of these, if it may see that list (SPEC 6.1 "a3.machine").
const ASSET_RESULTS = ["machine", "consumable_tool", "material", "labour_rate"];

function problemText(e: FieldError, outputs: Row[]): string {
  const p = messages().agents.form.problems;
  const f = messages().agents.form;
  const parts = e.field.split(".");
  let where = f[parts[0] as "name" | "job"] ?? e.field;
  if (parts[0] === "outputs") {
    const row = outputs[Number(parts[1])];
    where = row?.label || row?.name || `${f.output} ${Number(parts[1]) + 1}`;
  }
  switch (e.code) {
    case "prices_come_from_tools":
    case "reserved_name":
    case "number_needs_unit":
    case "required":
    case "name_not_allowed":
      return p[e.code](where);
    case "missing":
    case "string_too_short":
    case "too_short":
      return p.required(where);
    case "string_pattern_mismatch":
      return p.name_not_allowed(where);
    case "provider_not_added":
    case "unknown_tool":
      return p[e.code];
    case "duplicate_name":
      return p.duplicate_name;
    case "asset_kind_not_allowed":
      return p.asset_kind_not_allowed(where);
    default:
      return p.other(where);
  }
}

export function AgentForm({ start, options, onSaved, onCancel }: {
  start: FormStart; options: AgentOptions; onSaved: (agent: SavedAgent) => void; onCancel: () => void;
}) {
  const t = messages();
  const f = t.agents.form;
  const d = start.definition;
  const [name, setName] = useState(d?.name ?? "");
  const [job, setJob] = useState(d?.job ?? "");
  const [toolIds, setToolIds] = useState<string[]>(d?.tools ?? []);
  const [kinds, setKinds] = useState<string[]>(d?.asset_kinds ?? []);
  const [outputs, setOutputs] = useState<Row[]>(d ? d.outputs.map(rowFrom) : [{ ...emptyRow(), kind: "text" }]);
  const [ask, setAsk] = useState<AgentAsk>(d?.ask ?? "unsure");
  const [provider, setProvider] = useState(d?.provider ?? "");
  const [saving, setSaving] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const [describe, setDescribe] = useState("");
  const [filling, setFilling] = useState(false);
  const [fillNote, setFillNote] = useState<{ text: string; bad: boolean } | null>(null);
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);
  const aiName = (p: string) => (p === "local" ? t.outside.thisComputer : (t.outside.names[p] ?? p));
  const toggle = (list: string[], value: string, set: (v: string[]) => void) =>
    set(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

  async function fill() {
    const text = describe.trim();
    if (!text) { setFillNote({ text: f.describeFirst, bad: true }); return; }
    setFillNote(null);
    setFilling(true);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const r = await api<{ definition: AgentDefinition }>("/agents/draft/ai", { method: "POST", body: { description: text }, signal: controller.signal });
      const x = r.definition;
      setName(x.name);
      setJob(x.job);
      setToolIds(x.tools);
      setKinds(x.asset_kinds);
      setOutputs(x.outputs.map(rowFrom));
      setAsk(x.ask);
      setProvider(x.provider ?? "");
      setProblems([]);
      setFillNote({ text: f.filled, bad: false });
    } catch (err) {
      const code = err instanceof ApiError ? err.code : "unknown";
      if (abort.current === controller) setFillNote({ text: code === "cancelled" ? messages().tools.cancelled : errorText(code), bad: true });
    } finally {
      if (abort.current === controller) setFilling(false);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setProblems([]);
    const definition = {
      name: name.trim(),
      job: job.trim(),
      tools: toolIds,
      asset_kinds: options.asset_kinds.filter((k) => kinds.includes(k)),
      outputs: outputs.map(toField),
      ask,
      provider: provider || null,
    };
    try {
      const saved = start.lineageId
        ? await api<SavedAgent>(`/agents/${start.lineageId}/versions`, { method: "POST", body: { base_version: start.baseVersion, definition } })
        : await api<SavedAgent>("/agents", { method: "POST", body: { definition } });
      onSaved(saved);
    } catch (err) {
      if (err instanceof ApiError && err.fields.length) {
        setProblems(err.fields.map((x) => problemText(x, outputs)));
      } else {
        setProblems([errorText(err instanceof ApiError ? err.code : "unknown")]);
      }
      setSaving(false);
    }
  }

  return (
    <form onSubmit={(e) => void save(e)} className="appear" style={{ display: "flex", flexDirection: "column", gap: 28, maxWidth: 760 }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        <h1>{start.lineageId ? f.editTitle(d?.name ?? "", (start.baseVersion ?? 0) + 1) : f.newTitle}</h1>
        {start.lineageId && <p className="quiet" style={{ margin: 0 }}>{f.editLead}</p>}
      </div>

      {!start.lineageId && (
        <div className="panel" style={{ padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
          <label htmlFor="agent-describe" style={{ fontSize: 20 }}>{f.describe}</label>
          <textarea id="agent-describe" className="input" rows={3} value={describe} maxLength={2000} disabled={filling}
            placeholder={f.describePlaceholder} onChange={(e) => setDescribe(e.target.value)} style={{ resize: "vertical", paddingTop: 10 }} />
          {filling ? (
            <div role="status" style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
              <Blob size={56} cells={13} energy={1} />
              <span className="quiet" style={{ flex: "1 1 220px" }}>{f.filling}</span>
              <button type="button" className="btn btn-outline" onClick={() => abort.current?.abort()}>{f.stop}</button>
            </div>
          ) : (
            <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
              <button type="button" className="btn btn-outline" onClick={() => void fill()}>{f.fill}</button>
              {fillNote && <span role={fillNote.bad ? "alert" : "status"} className={fillNote.bad ? "error" : "quiet"}>{fillNote.text}</span>}
            </div>
          )}
        </div>
      )}

      <label className="field">
        <span>{f.name}</span>
        <input className="input" value={name} placeholder={f.namePlaceholder} onChange={(e) => setName(e.target.value)} maxLength={80} />
      </label>

      <label className="field">
        <span>{f.job}</span>
        <span className="quiet">{f.jobHint}</span>
        <textarea className="input" value={job} placeholder={f.jobPlaceholder} rows={5} maxLength={4000}
          onChange={(e) => setJob(e.target.value)} style={{ padding: 12, minHeight: 120, resize: "vertical" }} />
      </label>

      <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 8 }}>
        <legend style={{ padding: 0, fontSize: 18 }}>{f.tools}</legend>
        <p className="quiet" style={{ margin: 0 }}>{f.toolsHint}</p>
        {options.tools.length === 0 && <p style={{ margin: 0 }}>{f.toolsEmpty}</p>}
        {options.tools.map((tool) => (
          <label key={tool.lineage_id} style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input type="checkbox" checked={toolIds.includes(tool.lineage_id)} onChange={() => toggle(toolIds, tool.lineage_id, setToolIds)}
              style={{ width: 20, height: 20 }} />
            <span>{tool.name} {tool.status !== "on" && tool.status !== "changed" && <span className="quiet">{f.toolOff}</span>}</span>
          </label>
        ))}
        {options.tools.filter((tool) => tool.reads_files && toolIds.includes(tool.lineage_id)).map((tool) => (
          <p key={`files-${tool.lineage_id}`} role="note" style={{ margin: 0 }}>{tool.name}: {f.readsFiles}</p>
        ))}
      </fieldset>

      <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 8 }}>
        <legend style={{ padding: 0, fontSize: 18 }}>{f.assets}</legend>
        <p className="quiet" style={{ margin: 0 }}>{f.assetsHint}</p>
        {options.asset_kinds.map((kind) => (
          <label key={kind} style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input type="checkbox" checked={kinds.includes(kind)} onChange={() => toggle(kinds, kind, setKinds)} style={{ width: 20, height: 20 }} />
            <span>{t.assets.kinds[kind as keyof typeof t.assets.kinds] ?? kind}</span>
          </label>
        ))}
      </fieldset>

      <RowsEditor legend={f.outputs} hint={f.outputsHint} rows={outputs} onChange={setOutputs} addLabel={f.addOutput}
        idPrefix="agent-output" rowWord={f.output} nameLabel={f.outputName}
        kinds={[...KINDS, ...ASSET_RESULTS.filter((k) => kinds.includes(k)).map((k): Kind => `asset_${k}`)]} />

      <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 8 }}>
        <legend style={{ padding: 0, fontSize: 18 }}>{f.ask}</legend>
        {ASKS.map((a) => (
          <label key={a} style={{ display: "flex", gap: 10, alignItems: "center" }}>
            <input type="radio" name="ask" value={a} checked={ask === a} onChange={() => setAsk(a)} style={{ width: 20, height: 20 }} />
            <span>{f.askOptions[a]}</span>
          </label>
        ))}
      </fieldset>

      <label className="field">
        <span>{f.provider}</span>
        <span className="quiet">{f.providerHint}</span>
        <select className="input" value={provider} onChange={(e) => setProvider(e.target.value)}>
          <option value="">{f.providerDefault(aiName(options.default_provider))}</option>
          {options.providers.map((p) => <option key={p} value={p}>{aiName(p)}</option>)}
        </select>
      </label>

      {problems.length > 0 && (
        <div role="alert" style={{ display: "flex", flexDirection: "column", gap: 4 }}>
          {problems.map((p) => <p key={p} className="error" style={{ margin: 0 }}>{p}</p>)}
        </div>
      )}
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
        <button type="submit" className="btn btn-main" disabled={saving}>{saving ? f.saving : f.save}</button>
        <button type="button" className="btn btn-outline" onClick={onCancel}>{f.cancel}</button>
      </div>
    </form>
  );
}
