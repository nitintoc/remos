"use client";

// The page both ways end on (section 9.4): name, description, inputs, outputs and the script.
// The server reads the script by parsing it and refuses to save if the lists do not match.
// "Test it" runs the unsaved script in the sandbox; saving creates a version that is off.
import { useState } from "react";
import {
  ApiError,
  api,
  type FieldError,
  type SavedTool,
  type ScriptRead,
  type SuggestedField,
  type ToolField,
  type ToolResult,
} from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

export type Kind = "number" | "text" | "yes_no" | "list_number" | "list_text" | `asset_${string}`;
export type Row = { key: number; label: string; name: string; kind: Kind; unit: string };
export type EditorStart = {
  mode: "python" | "ai" | "edit";
  name: string;
  description: string;
  inputs: Row[];
  outputs: Row[];
  code: string;
  lineageId?: string;
  baseVersion?: number;
};

let nextKey = 1;
export const KINDS: Kind[] = ["number", "text", "yes_no", "list_number", "list_text"];

export function rowFrom(f: ToolField | SuggestedField): Row {
  const items = "items" in f ? f.items : null;
  const kind: Kind =
    f.type === "asset" ? `asset_${"kind" in f ? (f.kind ?? "") : ""}` : f.type === "list" ? (items === "text" ? "list_text" : "list_number") : KINDS.includes(f.type as Kind) ? (f.type as Kind) : "number";
  return { key: nextKey++, label: f.label, name: f.name, kind, unit: f.unit ?? "" };
}

// "Email text" becomes email_text: small letters, digits and _, starting with a letter.
export function nameFrom(label: string): string {
  const plain = label.toLowerCase()
    .replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss")
    .normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
  const named = /^[a-z]/.test(plain) ? plain : plain ? `n_${plain}` : "";
  return named.slice(0, 40).replace(/_+$/, "");
}

export function emptyRow(): Row {
  return { key: nextKey++, label: "", name: "", kind: "number", unit: "" };
}

export function toField(r: Row): Record<string, unknown> {
  const numeric = r.kind === "number" || r.kind === "list_number";
  const base = { name: r.name.trim(), label: r.label.trim() || r.name.trim(), unit: numeric ? r.unit.trim() || null : null };
  if (r.kind === "list_number") return { ...base, type: "list", items: "number" };
  if (r.kind === "list_text") return { ...base, type: "list", items: "text" };
  if (r.kind.startsWith("asset_")) return { ...base, type: "asset", kind: r.kind.slice(6) };
  return { ...base, type: r.kind };
}

export const PYTHON_START = 'def run(length_mm, density):\n    return {"weight_kg": length_mm * density / 1000}\n';

function problemText(e: FieldError, start: { inputs: Row[]; outputs: Row[] }): string {
  const p = messages().tools.problems;
  const cut = e.code.indexOf(":");
  const code = cut < 0 ? e.code : e.code.slice(0, cut);
  const arg = cut < 0 ? "" : e.code.slice(cut + 1);
  const parts = e.field.split(".");
  let where = e.field;
  if (parts[0] === "definition" && (parts[1] === "inputs" || parts[1] === "outputs")) {
    const rows = parts[1] === "inputs" ? start.inputs : start.outputs;
    const row = rows[Number(parts[2])];
    where = row?.label || row?.name || `${parts[1] === "inputs" ? "Input" : "Output"} ${Number(parts[2]) + 1}`;
  } else if (parts[0] === "inputs" || parts[0] === "outputs") {
    where = parts.slice(1).join(".");
  } else if (parts[0] === "code" && parts[1]?.startsWith("line_")) {
    where = `line ${parts[1].slice(5)}`;
  } else if (parts[0] === "definition") {
    const names: Record<string, string> = { name: messages().tools.editor.name, description: messages().tools.editor.description };
    where = names[parts[1] ?? ""] ?? (parts.slice(1).join(" ") || messages().tools.editor.name);
  }
  switch (code) {
    case "not_in_script":
    case "not_listed":
      return p[code](where);
    case "number_needs_unit":
    case "list_needs_item_type":
    case "syntax_error":
    case "required":
      return p[code](where);
    case "missing":
    case "string_too_short":
      return p.required(where);
    case "string_pattern_mismatch":
      return p.name_not_allowed(where);
    case "duplicate_name":
    case "no_run_function":
    case "run_takes_any_arguments":
    case "outputs_unreadable":
    case "returns_differ":
      return p[code]();
    case "import_not_available":
    case "name_not_allowed":
      return p[code](arg);
    default:
      return p.other(where, e.code);
  }
}

export function RowsEditor({ legend, hint, rows, onChange, addLabel, idPrefix, rowWord, nameLabel, kinds = KINDS }: {
  legend: string; hint: string; rows: Row[]; onChange: (rows: Row[]) => void; addLabel: string; idPrefix: string; rowWord: string;
  nameLabel?: string; kinds?: Kind[];
}) {
  const t = messages().tools.editor;
  const set = (key: number, patch: Partial<Row>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  return (
    <fieldset style={{ margin: 0, padding: 0, border: 0, display: "flex", flexDirection: "column", gap: 10 }}>
      <legend style={{ padding: 0, fontSize: 18 }}>{legend}</legend>
      <p className="quiet" style={{ margin: 0 }}>{hint}</p>
      {rows.map((r, i) => {
        const numeric = r.kind === "number" || r.kind === "list_number";
        return (
          <div key={r.key} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
            <input className="input" aria-label={t.cell(rowWord, i + 1, t.label)} placeholder={t.label} value={r.label}
              onChange={(e) => {
                const label = e.target.value;
                // The name follows the label until someone types a name of their own.
                const follows = r.name === "" || r.name === nameFrom(r.label);
                set(r.key, follows ? { label, name: nameFrom(label) } : { label });
              }} style={{ flex: "3 1 150px", minWidth: 0 }} />
            <input className="input" aria-label={t.cell(rowWord, i + 1, nameLabel ?? t.scriptName)} placeholder={nameLabel ?? t.scriptName} value={r.name}
              spellCheck={false} autoCapitalize="off" id={`${idPrefix}-${i}`}
              onChange={(e) => set(r.key, { name: e.target.value })}
              style={{ flex: "3 1 150px", minWidth: 0, fontFamily: "ui-monospace, Menlo, Consolas, monospace" }} />
            <select className="input" aria-label={t.cell(rowWord, i + 1, t.format)} value={r.kind}
              onChange={(e) => set(r.key, { kind: e.target.value as Kind })} style={{ flex: "2 1 130px", minWidth: 0 }}>
              {[...kinds, ...(kinds.includes(r.kind) ? [] : [r.kind])].map((k) => <option key={k} value={k}>{t.formats[k] ?? k}</option>)}
            </select>
            <input className="input" aria-label={t.cell(rowWord, i + 1, t.unit)} placeholder={numeric ? t.unit : "–"} value={numeric ? r.unit : ""}
              disabled={!numeric} onChange={(e) => set(r.key, { unit: e.target.value })} style={{ flex: "1 1 80px", minWidth: 0 }} />
            <button type="button" className="btn btn-link" aria-label={t.remove(r.label || r.name)}
              onClick={() => onChange(rows.filter((x) => x.key !== r.key))}>×</button>
          </div>
        );
      })}
      <div><button type="button" className="btn btn-link" onClick={() => onChange([...rows, emptyRow()])}>{addLabel}</button></div>
    </fieldset>
  );
}

function testValue(r: Row, raw: string | boolean): unknown {
  if (r.kind === "yes_no") return raw === true;
  if (r.kind === "list_number" || r.kind === "list_text") {
    const text = String(raw);
    return text.split(text.includes(";") ? ";" : ",").map((v) => v.trim()).filter(Boolean);
  }
  return raw;
}

export function ToolEditor({ start, onSaved, onCancel }: {
  start: EditorStart; onSaved: (saved: SavedTool) => void; onCancel: () => void;
}) {
  const t = messages().tools;
  const e = t.editor;
  const [name, setName] = useState(start.name);
  const [description, setDescription] = useState(start.description);
  const [inputs, setInputs] = useState<Row[]>(start.inputs);
  const [outputs, setOutputs] = useState<Row[]>(start.outputs);
  const [code, setCode] = useState(start.code);
  const [problems, setProblems] = useState<FieldError[]>([]);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [values, setValues] = useState<Record<string, string | boolean>>({});
  const [result, setResult] = useState<ToolResult["outputs"] | null>(null);
  const [testError, setTestError] = useState("");
  const [busy, setBusy] = useState<"" | "read" | "test" | "save">("");

  const definition = () => ({ name: name.trim(), description: description.trim(), inputs: inputs.map(toField), outputs: outputs.map(toField) });
  const rowsNow = { inputs, outputs };

  function fail(err: unknown, setMessage: (m: string) => void) {
    if (err instanceof ApiError) {
      setMessage(errorText(err.code));
      setProblems(err.fields);
    } else setMessage(errorText("unknown"));
  }

  async function readScript() {
    setBusy("read"); setError(""); setNote(""); setProblems([]);
    try {
      const r = await api<ScriptRead>("/tools/script/read", { method: "POST", body: { code } });
      if (r.problems.length) {
        setProblems(r.problems);
        setError(errorText("script_unreadable"));
      } else {
        // Keep what the person already wrote for rows that stay; add the new ones.
        const keep = (old: Row[], found: SuggestedField[]) =>
          found.map((f) => { const was = old.find((o) => o.name === f.name); return was ?? rowFrom(f); });
        setInputs(keep(inputs, r.inputs));
        setOutputs(keep(outputs, r.outputs));
        setNote(e.readDone);
      }
    } catch (err) { fail(err, setError); } finally { setBusy(""); }
  }

  async function runTest() {
    setBusy("test"); setError(""); setNote(""); setTestError(""); setResult(null); setProblems([]);
    const given = Object.fromEntries(inputs.map((r) => [r.name.trim(), testValue(r, values[r.name] ?? (r.kind === "yes_no" ? false : ""))]));
    try {
      const r = await api<{ outputs: ToolResult["outputs"] }>("/tools/draft/try", { method: "POST", body: { definition: definition(), code, inputs: given } });
      setResult(r.outputs);
    } catch (err) { fail(err, setTestError); } finally { setBusy(""); }
  }

  async function save() {
    setBusy("save"); setError(""); setNote(""); setProblems([]);
    try {
      const saved = start.mode === "edit"
        ? await api<SavedTool>(`/tools/${start.lineageId}/versions`, { method: "POST", body: { base_version: start.baseVersion, definition: definition(), code } })
        : await api<SavedTool>("/tools", { method: "POST", body: { definition: definition(), code, origin: start.mode } });
      onSaved(saved);
    } catch (err) { fail(err, setError); } finally { setBusy(""); }
  }

  const title = start.mode === "edit" ? e.editTitle(start.name, (start.baseVersion ?? 0) + 1) : name.trim() || e.newTitle;
  const lead = start.mode === "edit" ? e.editLead : start.mode === "ai" ? e.aiLead : e.pyLead;
  const show = (v: unknown) => (typeof v === "boolean" ? (v ? t.yes : t.no) : Array.isArray(v) ? v.join(", ") : String(v));

  return (
    <form className="appear" onSubmit={(ev) => { ev.preventDefault(); void save(); }} style={{ display: "flex", flexDirection: "column", gap: 32 }}>
      <header style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-end", justifyContent: "space-between", gap: 16 }}>
        <div style={{ minWidth: 0, flex: "1 1 400px" }}>
          <h1 style={{ overflowWrap: "anywhere" }}>{title}</h1>
          <p className={start.mode === "ai" ? "" : "quiet"} style={{ margin: "8px 0 0", maxWidth: 640 }}>{lead}</p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          <button type="button" className="btn btn-link" onClick={onCancel}>{e.cancel}</button>
          <button type="submit" className="btn btn-main" disabled={busy !== ""}>{busy === "save" ? e.saving : e.save}</button>
        </div>
      </header>

      <div aria-live="polite">
        {note && <p role="status" style={{ margin: 0 }}>{note}</p>}
        {error && (
          <div role="alert" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            <p className="error" style={{ margin: 0 }}>{error}</p>
            {problems.length > 0 && (
              <ul className="error" style={{ margin: 0, paddingLeft: 20 }}>
                {problems.map((p, i) => <li key={i}>{problemText(p, rowsNow)}</li>)}
              </ul>
            )}
          </div>
        )}
      </div>

      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "flex-start", gap: 40 }}>
        <div style={{ flex: "1 1 420px", minWidth: 0, display: "flex", flexDirection: "column", gap: 28 }}>
          <label className="field">
            <span style={{ fontSize: 18 }}>{e.name}</span>
            <input className="input" value={name} placeholder={e.namePlaceholder} onChange={(ev) => setName(ev.target.value)} maxLength={80} />
          </label>
          <label className="field">
            <span style={{ fontSize: 18 }}>{e.description}</span>
            <textarea className="input" rows={2} value={description} placeholder={e.descriptionHint} maxLength={1000}
              onChange={(ev) => setDescription(ev.target.value)} style={{ resize: "vertical", paddingTop: 10 }} />
          </label>
          <RowsEditor legend={e.inputs} hint={e.inputsHint} rows={inputs} onChange={setInputs} addLabel={e.addInput} idPrefix="in" rowWord={e.input} />
          <RowsEditor legend={e.outputs} hint={e.outputsHint} rows={outputs} onChange={setOutputs} addLabel={e.addOutput} idPrefix="out" rowWord={e.output} />
        </div>

        <div style={{ flex: "1 1 440px", minWidth: 0, display: "flex", flexDirection: "column", gap: 28 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
              <label htmlFor="tool-code" style={{ fontSize: 18 }}>{e.script}</label>
              <button type="button" className="btn btn-link" disabled={busy !== ""} onClick={() => void readScript()}>{e.readScript}</button>
            </div>
            <textarea id="tool-code" className="input" rows={14} spellCheck={false} wrap="off" value={code}
              onChange={(ev) => setCode(ev.target.value)}
              style={{ fontFamily: "ui-monospace, Menlo, Consolas, monospace", fontSize: 15, lineHeight: 1.6, tabSize: 4, resize: "vertical", paddingTop: 12 }} />
            <p className="quiet" style={{ margin: 0, fontSize: 15 }}>{e.scriptNote}</p>
          </div>

          <section aria-labelledby="tool-test" className="panel" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 16 }}>
            <div>
              <h2 id="tool-test" style={{ margin: 0, fontSize: 20 }}>{e.testTitle}</h2>
              <p className="quiet" style={{ margin: "4px 0 0" }}>{e.testLead}</p>
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 12 }}>
              {inputs.filter((r) => r.name.trim()).map((r) => {
                const label = `${r.label || r.name}${r.unit && (r.kind === "number" || r.kind === "list_number") ? ` (${r.unit})` : ""}`;
                return r.kind === "yes_no" ? (
                  <label key={r.key} className="field" style={{ fontSize: 15 }}>
                    <span>{label}</span>
                    <select className="input" value={values[r.name] === true ? "yes" : "no"} onChange={(ev) => setValues((v) => ({ ...v, [r.name]: ev.target.value === "yes" }))}>
                      <option value="yes">{t.yes}</option>
                      <option value="no">{t.no}</option>
                    </select>
                  </label>
                ) : (
                  <label key={r.key} className="field" style={{ fontSize: 15 }}>
                    <span style={{ overflowWrap: "anywhere" }}>{label}</span>
                    <input className="input" inputMode={r.kind === "number" ? "decimal" : undefined} value={String(values[r.name] ?? "")}
                      placeholder={r.kind.startsWith("list") ? e.listHint : undefined}
                      onChange={(ev) => setValues((v) => ({ ...v, [r.name]: ev.target.value }))} />
                  </label>
                );
              })}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
              <button type="button" className="btn btn-outline" disabled={busy !== ""} onClick={() => void runTest()}>{e.runTest}</button>
              {busy === "test" && <span role="status" className="quiet">{e.running}</span>}
            </div>
            <div aria-live="polite">
              {result && (
                <dl aria-label={e.testTitle} style={{ margin: 0, paddingTop: 12, borderTop: "1px solid var(--line)", display: "flex", flexDirection: "column", gap: 6 }}>
                  {outputs.filter((o) => o.name.trim() in result).map((o) => (
                    <div key={o.key} style={{ display: "flex", justifyContent: "space-between", gap: 16, flexWrap: "wrap" }}>
                      <dt className="quiet">{o.label || o.name}</dt>
                      <dd style={{ margin: 0, fontSize: 22, fontVariantNumeric: "tabular-nums" }}>{show(result[o.name.trim()])}{o.unit && (o.kind === "number" || o.kind === "list_number") ? ` ${o.unit}` : ""}</dd>
                    </div>
                  ))}
                </dl>
              )}
              {testError && (
                <div role="alert">
                  <p className="error" style={{ margin: 0 }}>{testError}</p>
                  {problems.length > 0 && !error && (
                    <ul className="error" style={{ margin: "6px 0 0", paddingLeft: 20 }}>
                      {problems.map((p, i) => <li key={i}>{problemText(p, rowsNow)}</li>)}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </section>
        </div>
      </div>
    </form>
  );
}
