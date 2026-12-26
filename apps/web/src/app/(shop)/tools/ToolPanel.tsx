"use client";

// Testing one tool (section 9.4): run it on an example the person knows, show each result as an
// editable value, and save the test only when the person confirms. The server runs the tool
// again and saves the test as passed only if its result matches what the person confirmed.
import { useEffect, useState } from "react";
import { Blob } from "@/components/Blob";
import {
  ApiError,
  api,
  uploadFile,
  type Asset,
  type FieldError,
  type ToolColumn,
  type ToolField,
  type ToolResult,
  type ToolSummary,
  type ToolVersionDetail,
} from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";

type Cell = string | boolean;
type Row = Record<string, Cell>;
type Value = Cell | string[] | Row[];
type Values = Record<string, Value>;

const STEP_NAME = /\.(step|stp)$/i;

/** Turns a tool's result into values the person can edit: numbers become text fields. */
function editable(field: ToolField | ToolColumn, value: unknown): Value {
  if (field.type === "yes_no") return value === true;
  if ("items" in field && field.type === "list") return Array.isArray(value) ? value.map((v) => String(v)) : [];
  if ("columns" in field && field.type === "table") {
    const rows = Array.isArray(value) ? (value as Record<string, unknown>[]) : [];
    return rows.map((r) => Object.fromEntries((field.columns ?? []).map((c) => [c.name, editable(c, r[c.name]) as Cell])));
  }
  return value === null || value === undefined ? "" : String(value);
}

function emptyRow(columns: ToolColumn[]): Row {
  return Object.fromEntries(columns.map((c) => [c.name, c.type === "yes_no" ? false : ""]));
}

function warningText(code: string): string {
  const t = messages().tools.warnings;
  const [name, count] = code.split(":");
  const n = Number(count ?? "0");
  switch (name) {
    case "unit_unclear":
      return t.unit_unclear;
    case "cylinders_not_recognised":
      return t.cylinders_not_recognised(n);
    case "holes_uncertain":
      return t.holes_uncertain(n);
    case "holes_stepped":
      return t.holes_stepped(n);
    default:
      return code;
  }
}

function withUnit(label: string, unit: string | null): string {
  return unit ? `${label} (${unit})` : label;
}

function PartPicker({ id, value, onChange }: { id: string; value: string; onChange: (fileId: string) => void }) {
  const t = messages();
  const [docs, setDocs] = useState<Asset[] | null>(null);
  const [note, setNote] = useState<{ text: string; bad: boolean } | null>(null);

  useEffect(() => {
    api<{ items: Asset[] }>("/assets?kind=document").then(
      (r) => setDocs(r.items.filter((d) => d.file_id && STEP_NAME.test(d.name))),
      () => setDocs([]),
    );
  }, []);

  async function upload(file: File) {
    setNote(null);
    try {
      const doc = await uploadFile<Asset>(file);
      setDocs((d) => [doc, ...(d ?? [])]);
      if (doc.file_id) onChange(doc.file_id);
      setNote({ text: t.tools.partUploaded(doc.name), bad: false });
    } catch (err) {
      setNote({ text: errorText(err instanceof ApiError ? err.code : "unknown"), bad: true });
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      {docs && docs.length > 0 ? (
        <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
          <option value="">{t.tools.partChoose}</option>
          {docs.map((d) => (
            <option key={d.id} value={d.file_id ?? ""}>{d.name}</option>
          ))}
        </select>
      ) : (
        docs && <p id={id} className="quiet" style={{ margin: 0 }}>{t.tools.partNone}</p>
      )}
      <div>
        <input id={`${id}-upload`} type="file" accept=".step,.stp" className="sr-only"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
        <label htmlFor={`${id}-upload`} className="btn btn-outline">{t.tools.partUpload}</label>
      </div>
      <p role="status" className={note?.bad ? "error" : "quiet"} style={{ margin: 0, minHeight: "1.5em" }}>{note?.text}</p>
    </div>
  );
}

function CellInput({ column, value, label, onChange }: { column: ToolColumn; value: Cell; label: string; onChange: (v: Cell) => void }) {
  const t = messages();
  if (column.type === "yes_no") {
    return (
      <select className="input" aria-label={label} value={value ? "yes" : "no"} onChange={(e) => onChange(e.target.value === "yes")}>
        <option value="yes">{t.tools.yes}</option>
        <option value="no">{t.tools.no}</option>
      </select>
    );
  }
  return <input className="input" aria-label={label} inputMode={column.type === "number" ? "decimal" : undefined}
    value={String(value)} onChange={(e) => onChange(e.target.value)} style={{ minWidth: 0, width: "100%" }} />;
}

function ExpectedField({ field, value, onChange, flagged }: { field: ToolField; value: Value; onChange: (v: Value) => void; flagged: boolean }) {
  const t = messages();
  const label = withUnit(field.label, field.unit);
  const border = flagged ? { outline: "2px solid var(--error)", outlineOffset: 4, borderRadius: 4 } : {};
  if (field.type === "table") {
    const columns = field.columns ?? [];
    const rows = value as Row[];
    return (
      <fieldset style={{ border: 0, padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 8, ...border }}>
        <legend style={{ fontSize: 18, marginBottom: 8 }}>{field.label}</legend>
        {rows.length === 0 && <p className="quiet" style={{ margin: 0 }}>{t.tools.noRows}</p>}
        {rows.length > 0 && (
          <table style={{ borderCollapse: "collapse", width: "100%" }}>
            <thead>
              <tr>
                {columns.map((c) => <th key={c.name} scope="col" className="quiet" style={{ textAlign: "left", fontWeight: 400, padding: "0 8px 6px 0" }}>{withUnit(c.label, c.unit)}</th>)}
                <th scope="col"><span className="sr-only">{t.tools.removeRow}</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c.name} style={{ padding: "0 8px 8px 0" }}>
                      <CellInput column={c} value={row[c.name] ?? ""} label={t.tools.cellLabel(field.label, i + 1, c.label)}
                        onChange={(v) => onChange(rows.map((r, j) => (j === i ? { ...r, [c.name]: v } : r)))} />
                    </td>
                  ))}
                  <td style={{ paddingBottom: 8 }}>
                    <button type="button" className="btn btn-link" onClick={() => onChange(rows.filter((_, j) => j !== i))}>
                      {t.tools.removeRow}<span className="sr-only"> {i + 1}</span>
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div><button type="button" className="btn btn-outline" onClick={() => onChange([...rows, emptyRow(columns)])}>{t.tools.addRow}</button></div>
      </fieldset>
    );
  }
  if (field.type === "list") {
    const items = value as string[];
    return (
      <fieldset style={{ border: 0, padding: 0, margin: 0, ...border }}>
        <legend style={{ fontSize: 18, marginBottom: 8 }}>{label}</legend>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          {items.map((item, i) => (
            <input key={i} className="input" aria-label={t.tools.itemLabel(field.label, i + 1)} inputMode="decimal" value={item}
              onChange={(e) => onChange(items.map((v, j) => (j === i ? e.target.value : v)))} style={{ width: 120 }} />
          ))}
        </div>
      </fieldset>
    );
  }
  if (field.type === "yes_no") {
    return (
      <label className="field" style={border}>
        <span style={{ fontSize: 18 }}>{field.label}</span>
        <select className="input" value={value ? "yes" : "no"} onChange={(e) => onChange(e.target.value === "yes")} style={{ maxWidth: 160 }}>
          <option value="yes">{t.tools.yes}</option>
          <option value="no">{t.tools.no}</option>
        </select>
      </label>
    );
  }
  return (
    <label className="field" style={border}>
      <span style={{ fontSize: 18 }}>{label}</span>
      <input className="input" inputMode={field.type === "number" ? "decimal" : undefined} value={String(value)}
        onChange={(e) => onChange(e.target.value)} style={{ maxWidth: 220 }} />
    </label>
  );
}

export function ToolPanel({ tool, onChanged }: { tool: ToolSummary; onChanged: () => void }) {
  const t = messages();
  const [detail, setDetail] = useState<ToolVersionDetail | null>(null);
  const [inputs, setInputs] = useState<Values>({});
  const [result, setResult] = useState<ToolResult | null>(null);
  const [expected, setExpected] = useState<Values>({});
  const [working, setWorking] = useState<"" | "run" | "confirm">("");
  const [error, setError] = useState("");
  const [different, setDifferent] = useState<string[]>([]);
  const [confirmed, setConfirmed] = useState(false);
  // Lists are typed as text ("2, 4, 6") and sent as separate values.
  const [listText, setListText] = useState<Record<string, string>>({});

  useEffect(() => {
    api<ToolVersionDetail>(`/tools/versions/${tool.latest_id}`).then(setDetail, (err: unknown) =>
      setError(errorText(err instanceof ApiError ? err.code : "unknown")),
    );
  }, [tool.latest_id]);

  if (!detail) {
    return error ? <p role="alert" className="error" style={{ margin: 0 }}>{error}</p> : <p className="quiet" style={{ margin: 0 }}>{t.common.loading}</p>;
  }
  const def = detail.definition;
  const ready = def.inputs.every((f) => f.type === "yes_no" || (inputs[f.name] !== undefined && inputs[f.name] !== ""));
  const sent = () => Object.fromEntries(def.inputs.map((f) => [f.name, f.type === "yes_no" ? inputs[f.name] === true : inputs[f.name]]));
  const splitList = (text: string) => text.split(text.includes(";") ? ";" : ",").map((v) => v.trim()).filter(Boolean);

  async function run() {
    setWorking("run");
    setError("");
    setDifferent([]);
    setConfirmed(false);
    try {
      const r = await api<ToolResult>(`/tools/versions/${detail!.id}/try`, { method: "POST", body: { inputs: sent() } });
      setResult(r);
      setExpected(Object.fromEntries(def.outputs.map((f) => [f.name, editable(f, r.outputs[f.name])])));
    } catch (err) {
      setResult(null);
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    } finally {
      setWorking("");
    }
  }

  async function confirm() {
    setWorking("confirm");
    setError("");
    setDifferent([]);
    try {
      await api(`/tools/versions/${detail!.id}/tests`, { method: "POST", body: { inputs: sent(), expected } });
      setConfirmed(true);
      onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.code === "test_failed") {
        setDifferent(err.fields.map((f: FieldError) => f.field));
        onChanged();
      }
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    } finally {
      setWorking("");
    }
  }

  const labelOf = (name: string) => def.outputs.find((f) => f.name === name)?.label ?? name;

  return (
    <section aria-label={t.tools.testTitle} className="panel" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 18 }}>
      <div>
        <h3 style={{ margin: 0 }}>{t.tools.testTitle}</h3>
        <p className="quiet" style={{ margin: "6px 0 0" }}>{t.tools.testIntro}</p>
      </div>

      {def.inputs.map((f) => {
        const id = `tool-${detail.id}-${f.name}`;
        if (f.type === "cad_file") {
          return (
            <div key={f.name} className="field">
              <label htmlFor={id} style={{ fontSize: 18 }}>{f.label}</label>
              <PartPicker id={id} value={String(inputs[f.name] ?? "")} onChange={(v) => setInputs((s) => ({ ...s, [f.name]: v }))} />
            </div>
          );
        }
        if (f.type === "number" || f.type === "text") {
          return (
            <label key={f.name} className="field">
              <span style={{ fontSize: 18 }}>{withUnit(f.label, f.unit)}</span>
              <input className="input" inputMode={f.type === "number" ? "decimal" : undefined} value={String(inputs[f.name] ?? "")}
                onChange={(e) => setInputs((s) => ({ ...s, [f.name]: e.target.value }))} style={{ maxWidth: 220 }} />
            </label>
          );
        }
        if (f.type === "yes_no") {
          return (
            <label key={f.name} className="field">
              <span style={{ fontSize: 18 }}>{f.label}</span>
              <select className="input" value={inputs[f.name] === true ? "yes" : "no"} style={{ maxWidth: 220 }}
                onChange={(e) => setInputs((s) => ({ ...s, [f.name]: e.target.value === "yes" }))}>
                <option value="yes">{t.tools.yes}</option>
                <option value="no">{t.tools.no}</option>
              </select>
            </label>
          );
        }
        if (f.type === "list") {
          return (
            <label key={f.name} className="field">
              <span style={{ fontSize: 18 }}>{withUnit(f.label, f.unit)}</span>
              <input className="input" value={listText[f.name] ?? ""} placeholder={t.tools.editor.listHint} style={{ maxWidth: 420 }}
                onChange={(e) => {
                  const text = e.target.value;
                  setListText((s) => ({ ...s, [f.name]: text }));
                  const items = splitList(text);
                  setInputs((s) => ({ ...s, [f.name]: items.length ? items : "" }));
                }} />
            </label>
          );
        }
        return <p key={f.name} className="quiet" style={{ margin: 0 }}>{f.label}: {t.tools.unsupportedInput}</p>;
      })}

      <div style={{ display: "flex", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
        <button type="button" className="btn btn-main" disabled={!ready || working !== ""} onClick={() => void run()}>{t.tools.run}</button>
        {working === "run" && (
          <>
            <Blob size={40} cells={11} energy={1} />
            <span role="status">{t.tools.running}</span>
          </>
        )}
      </div>

      {result && (
        <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          <div>
            <h3 style={{ margin: 0 }}>{t.tools.resultTitle}</h3>
            <p className="quiet" style={{ margin: "6px 0 0" }}>{t.tools.resultNote}</p>
          </div>
          {result.warnings.length > 0 && (
            <ul aria-label={t.tools.warningsLabel} style={{ margin: 0, paddingLeft: 20, display: "flex", flexDirection: "column", gap: 6 }}>
              {result.warnings.map((w) => <li key={w}>{warningText(w)}</li>)}
            </ul>
          )}
          {def.outputs.map((f) => (
            <ExpectedField key={f.name} field={f} value={expected[f.name] ?? editable(f, undefined)} flagged={different.includes(f.name)}
              onChange={(v) => setExpected((s) => ({ ...s, [f.name]: v }))} />
          ))}
          <div><button type="button" className="btn btn-main" disabled={working !== ""} onClick={() => void confirm()}>{t.tools.confirm}</button></div>
        </div>
      )}

      <div aria-live="polite">
        {confirmed && <p role="status" style={{ margin: 0 }}>{t.tools.confirmed}</p>}
        {error && (
          <div role="alert">
            <p className="error" style={{ margin: 0 }}>{error}</p>
            {different.length > 0 && <p className="error" style={{ margin: "6px 0 0" }}>{t.tools.different(different.map(labelOf).join(", "))}</p>}
          </div>
        )}
      </div>
    </section>
  );
}
