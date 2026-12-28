"use client";

// A workflow step's question (SPEC 7.3, 7.4): why it asks, the facts behind it, the values to fill
// in or check, and Approve / Change / Say no. The server checks every value against the step's
// formats and saves nothing when one does not fit; this card only shows what it says.
import Link from "next/link";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { ApiError, api, type QuestionField, type QuestionForm } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import styles from "../home/home.module.css";

export type StepQuestion = {
  id: string;
  title: string;
  why: string;
  facts: { label: string; value: string }[];
  run_step_id: string | null;
};

function shown(f: QuestionField, value: unknown): string {
  if (value === null || value === undefined || value === "") return "–";
  if (f.type === "asset") return f.choices?.find((c) => c.value === value)?.label ?? String(value);
  if (f.type === "yes_no") return value ? "✓" : "✗";
  if (typeof value === "object") return JSON.stringify(value);
  return `${String(value)}${f.unit ? ` ${f.unit}` : ""}`;
}

const editable = (f: QuestionField) => ["number", "text", "asset", "yes_no"].includes(f.type);

function startValues(form: QuestionForm): Record<string, string> {
  const v: Record<string, string> = {};
  for (const f of form.fields) {
    const x = f.value;
    v[f.name] = x === null || x === undefined ? "" : typeof x === "object" ? JSON.stringify(x) : String(x);
  }
  return v;
}

/** The values a person has changed so far, as the server reads them in an answer. */
function changedValues(form: QuestionForm, values: Record<string, string>, initial: Record<string, string>, all: boolean) {
  const out: Record<string, unknown> = {};
  for (const f of form.fields) {
    if (!editable(f)) continue;
    if (!all && values[f.name] === initial[f.name]) continue;
    if (f.type === "yes_no") out[f.name] = values[f.name] === "true";
    else if (values[f.name] !== "") out[f.name] = values[f.name];
  }
  return out;
}

export function QuestionCard({ item, onDone, onStale, onLater, showRunLink = true, reviewHref, onValues, onForm, children, headingLevel = 3 }: {
  item: StepQuestion;
  onDone: (text: string) => void;
  onStale: (text: string) => void;
  onLater?: () => void;
  showRunLink?: boolean;
  /** Home: a link to the full review screen, for results to check. */
  reviewHref?: string;
  /** The review screen: told about every change of a value, for the live price. */
  onValues?: (changed: Record<string, unknown>) => void;
  onForm?: (form: QuestionForm) => void;
  /** Shown under the values, above the reason: the review screen's live price. */
  children?: ReactNode;
  headingLevel?: 1 | 3;
}) {
  const t = messages().runs.question;
  const [form, setForm] = useState<QuestionForm | null>(null);
  const [loadError, setLoadError] = useState("");
  const [values, setValues] = useState<Record<string, string>>({});
  const [initial, setInitial] = useState<Record<string, string>>({});
  const [editing, setEditing] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [fieldProblems, setFieldProblems] = useState<Record<string, string>>({});
  const reasonId = `q-reason-${item.id}`;

  const load = useCallback(() => {
    if (!item.run_step_id) return;
    api<QuestionForm>(`/runs/steps/${item.run_step_id}/question`).then(
      (f) => { setForm(f); onForm?.(f); const v = startValues(f); setValues(v); setInitial(v); setLoadError(""); },
      (e: unknown) => setLoadError(errorText(e instanceof ApiError ? e.code : "unknown")),
    );
  }, [item.run_step_id, onForm]);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (form && onValues) onValues(changedValues(form, values, initial, form.phase !== "review"));
  }, [form, values, initial, onValues]);

  const filling = form?.phase === "inputs" || form?.phase === "person";
  const open = filling || editing;

  async function answer(kind: "approve" | "change" | "reject") {
    if (kind !== "approve" && !reason.trim()) {
      setProblem(t.reasonNeeded);
      document.getElementById(reasonId)?.focus();
      return;
    }
    if (!form) return;
    let changes: { values: Record<string, unknown> } | undefined;
    if (kind !== "reject" && (filling || kind === "change")) {
      changes = { values: changedValues(form, values, initial, filling) };
    }
    setBusy(true);
    setProblem("");
    setFieldProblems({});
    try {
      await api(`/approvals/${item.id}/answer`, { method: "POST", body: { answer: kind, reason, changes } });
      onDone(t.done[kind] ?? "");
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.code === "already_answered") return onStale(messages().approvals.answeredBy(e.details.answered_by ?? ""));
      if (e instanceof ApiError && e.code === "not_found") return onStale(errorText("not_found"));
      const fields: Record<string, string> = {};
      for (const f of e instanceof ApiError ? e.fields : []) {
        if (f.field === "reason") setProblem(t.reasonNeeded);
        else if (f.field.startsWith("values.")) fields[f.field.slice(7)] = t.fields[f.code] ?? errorText(f.code);
      }
      setFieldProblems(fields);
      if (!Object.keys(fields).length && !(e instanceof ApiError && e.fields.some((f) => f.field === "reason"))) {
        setProblem(errorText(e instanceof ApiError ? e.fields[0]?.code ?? e.code : "unknown"));
      }
    }
  }

  const whys = item.why.split(",").filter(Boolean);
  const title = form ? (form.phase === "inputs" ? t.inputs : form.phase === "person" ? t.person : t.review) : "";

  return (
    <article className={`panel ${styles.card}`} aria-labelledby={`q-title-${item.id}`}>
      <p className="quiet" style={{ margin: 0 }}>
        {title}{form?.mode === "test" ? ` · ${t.test}` : ""}
      </p>
      {headingLevel === 1
        ? <h1 id={`q-title-${item.id}`} style={{ margin: 0 }}>{item.title}</h1>
        : <h3 id={`q-title-${item.id}`} style={{ margin: 0 }}>{item.title}</h3>}
      <ul style={{ margin: 0, paddingLeft: 20 }}>
        {whys.map((w) => <li key={w}>{t.why[w] ?? w}</li>)}
      </ul>
      {form?.question && <p style={{ margin: 0 }}><span className="quiet">{t.agentQuestion}: </span>{form.question}</p>}
      {item.facts.filter((f) => f.label !== "question").length > 0 && (
        <dl className={styles.facts}>
          {item.facts.filter((f) => f.label !== "question").map((f, i) => (
            <div key={i}><dt className="quiet">{f.label}</dt><dd>{f.value}</dd></div>
          ))}
        </dl>
      )}

      {loadError && <p className="error" role="alert" style={{ margin: 0 }}>{loadError}</p>}
      {form && (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {form.fields.map((f) => {
            const id = `q-${item.id}-${f.name}`;
            const bad = fieldProblems[f.name];
            if (!open || !editable(f)) {
              return (
                <p key={f.name} style={{ margin: 0 }}>
                  <span className="quiet">{f.label}: </span>{shown(f, f.value)}
                </p>
              );
            }
            const set = (v: string) => setValues((all) => ({ ...all, [f.name]: v }));
            return (
              <div key={f.name} className="field">
                <label htmlFor={id}>{f.label}{f.unit ? ` (${f.unit})` : ""}</label>
                {f.type === "asset" ? (
                  <select id={id} className="input" value={values[f.name] ?? ""} aria-invalid={!!bad || undefined} onChange={(e) => set(e.target.value)}>
                    <option value="">{t.choose}</option>
                    {(f.choices ?? []).map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                  </select>
                ) : f.type === "yes_no" ? (
                  <input id={id} type="checkbox" checked={values[f.name] === "true"} onChange={(e) => set(e.target.checked ? "true" : "false")} />
                ) : f.type === "text" && (values[f.name]?.length ?? 0) > 60 ? (
                  <textarea id={id} className="input" rows={6} value={values[f.name] ?? ""} aria-invalid={!!bad || undefined} onChange={(e) => set(e.target.value)} />
                ) : (
                  <input id={id} className="input" inputMode={f.type === "number" ? "decimal" : undefined} value={values[f.name] ?? ""}
                    aria-invalid={!!bad || undefined} onChange={(e) => set(e.target.value)} />
                )}
                {bad && <span className="error">{bad}</span>}
              </div>
            );
          })}
          {form.reason && <p style={{ margin: 0 }}><span className="quiet">{messages().runs.reasonOfAi}: </span>{form.reason}</p>}
          {form.model && <p className="quiet" style={{ margin: 0 }}>{messages().runs.model(form.model)}</p>}
        </div>
      )}
      {children}

      <label className="field" htmlFor={reasonId}>
        {editing ? t.reason : t.reasonOptional}
        <textarea id={reasonId} className="input" rows={2} maxLength={2000} value={reason}
          aria-invalid={problem === t.reasonNeeded || undefined} onChange={(e) => setReason(e.target.value)} />
      </label>
      {problem && <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>}

      <div className={styles.buttons}>
        {filling ? (
          <>
            <button type="button" className="btn btn-main" disabled={busy || !form} onClick={() => void answer("approve")}>{t.fill}</button>
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => void answer("reject")}>{t.sayNo}</button>
          </>
        ) : editing ? (
          <>
            <button type="button" className="btn btn-main" disabled={busy} onClick={() => void answer("change")}>{t.saveChange}</button>
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => { setEditing(false); setValues(initial); }}>{t.cancel}</button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-main" disabled={busy || !form} onClick={() => void answer("approve")}>{t.approve}</button>
            <button type="button" className="btn btn-outline" disabled={busy || !form} onClick={() => setEditing(true)}>{t.change}</button>
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => void answer("reject")}>{t.sayNo}</button>
          </>
        )}
        {onLater && <button type="button" className="btn-link" disabled={busy} onClick={onLater}>{t.later}</button>}
        {reviewHref && form?.phase === "review" && (
          <Link href={reviewHref} className="btn-link" aria-label={messages().review.openLabel(item.title)}>{messages().review.open}</Link>
        )}
        {showRunLink && form && <Link href={`/runs/${form.run_id}`} className="btn-link">{t.open}</Link>}
      </div>
    </article>
  );
}
