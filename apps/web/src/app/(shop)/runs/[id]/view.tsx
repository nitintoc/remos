"use client";

// One run (SPEC 6.3, 6.5, 7.4): every step with its status and results, why it stopped, and the
// question a step waits for. The background worker does the work; this page refreshes while the
// run is not finished. A result to check also opens on the full review screen (review/[id]).
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type RunDetail, type RunStep, type ToolField } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { QuestionCard, type StepQuestion } from "../QuestionCard";

const REFRESH_MS = 3000;

function value(spec: ToolField | undefined, v: unknown): string {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v === "object") return JSON.stringify(v);
  return `${String(v)}${spec?.unit ? ` ${spec.unit}` : ""}`;
}

function Email({ email, title }: { email: { to?: string[]; subject?: string; body?: string }; title: string }) {
  const t = messages().approvals;
  return (
    <div className="panel" style={{ padding: 14, display: "flex", flexDirection: "column", gap: 6 }}>
      <p className="quiet" style={{ margin: 0 }}>{title}</p>
      <p style={{ margin: 0 }}><span className="quiet">{t.to}: </span>{(email.to ?? []).join(", ")}</p>
      <p style={{ margin: 0 }}><span className="quiet">{t.subject}: </span>{email.subject}</p>
      <p style={{ margin: 0, whiteSpace: "pre-wrap" }}>{email.body}</p>
    </div>
  );
}

function Question({ id, onAnswered }: { id: string; onAnswered: () => void }) {
  const [item, setItem] = useState<StepQuestion | null>(null);
  const [note, setNote] = useState("");
  useEffect(() => {
    api<StepQuestion>(`/approvals/${id}`).then(setItem, () => setItem(null));
  }, [id]);
  if (note) return <p role="status" style={{ margin: 0 }}>{note}</p>;
  if (!item) return null;
  return (
    <QuestionCard item={item} showRunLink={false} reviewHref={`/review/${id}`}
      onDone={(text) => { setNote(text); onAnswered(); }}
      onStale={(text) => { setNote(text); onAnswered(); }} />
  );
}

function Step({ step, onAnswered }: { step: RunStep; onAnswered: () => void }) {
  const t = messages().runs;
  const specs = Object.fromEntries(step.outputs.map((o) => [o.name, o]));
  const results = step.results ?? {};
  const wouldSend = results.would_send as { to?: string[]; subject?: string; body?: string } | undefined;
  const shownResults = Object.entries(results).filter(([k]) => !["would_send", "action_id", "sent"].includes(k));
  return (
    <li className="panel" style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}
      aria-labelledby={`step-${step.key}`}>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between" }}>
        <h2 id={`step-${step.key}`} style={{ fontSize: 18, margin: 0 }}>
          <span className="quiet" style={{ fontVariantNumeric: "tabular-nums" }}>{step.op} </span>{step.name}
        </h2>
        <span className={step.status === "failed" ? "error" : "quiet"}>{step.status ? t.stepStatus[step.status] : t.notYet}</span>
      </div>
      {shownResults.length > 0 && (
        <dl style={{ margin: 0, display: "grid", gridTemplateColumns: "max-content 1fr", gap: "4px 16px" }}>
          {shownResults.map(([k, v]) => (
            <div key={k} style={{ display: "contents" }}>
              <dt className="quiet">{specs[k]?.label ?? k}</dt>
              <dd style={{ margin: 0 }}>
                {value(specs[k], v)}
                {step.changed_by_person.includes(k) && <span className="quiet"> · {t.changedByPerson}</span>}
              </dd>
            </div>
          ))}
        </dl>
      )}
      {step.reason && <p style={{ margin: 0 }}><span className="quiet">{t.reasonOfAi}: </span>{step.reason}</p>}
      {step.warnings.length > 0 && <ul style={{ margin: 0, paddingLeft: 20 }}>{step.warnings.map((w) => <li key={w}>{w}</li>)}</ul>}
      {step.model && <p className="quiet" style={{ margin: 0 }}>{t.model(step.model)}</p>}
      {wouldSend && <Email email={wouldSend} title={t.wouldSend} />}
      {Boolean(results.sent) && <p style={{ margin: 0 }}>{t.sent}</p>}
      {step.status === "waiting" && step.phase === "action" && (
        <p style={{ margin: 0 }}>{t.waitsForApproval} <Link href="/home">{messages().nav.home ?? "Home"}</Link></p>
      )}
      {step.status === "waiting" && step.question_id && <Question id={step.question_id} onAnswered={onAnswered} />}
      {step.status === "failed" && step.error && (
        <p className="error" style={{ margin: 0 }}>
          {t.stopReasons[step.error] ?? errorText(step.error)}{step.error_detail ? ` ${step.error_detail}` : ""}
        </p>
      )}
    </li>
  );
}

export default function RunPage() {
  const t = messages().runs;
  const router = useRouter();
  const { id } = useParams<{ id: string }>();
  const [run, setRun] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api<RunDetail>(`/runs/${id}`).then(
      (r) => { setRun(r); setError(""); },
      (e: unknown) => setError(errorText(e instanceof ApiError ? e.code : "unknown")),
    );
  }, [id]);

  useEffect(() => { load(); }, [load]);
  const finished = run && ["done", "failed", "cancelled"].includes(run.status);
  useEffect(() => {
    if (finished) return;
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [finished, load]);

  async function again() {
    setBusy(true);
    const next = crypto.randomUUID();
    try {
      await api(`/runs/${id}/again`, { method: "POST", body: { run_id: next } });
      router.push(`/runs/${next}`);
    } catch (e) {
      setBusy(false);
      setError(errorText(e instanceof ApiError ? e.code : "unknown"));
    }
  }

  if (error) return <LoadError message={error} onRetry={load} />;
  if (!run) return <Loading />;
  const stopped = run.status === "failed";

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 24, maxWidth: 900 }}>
      <Link href="/workflows" className="btn-link">{t.back}</Link>
      <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
        <h1 style={{ margin: 0 }}>{t.title(run.workflow.name)}</h1>
        <p role="status" style={{ margin: 0 }}>
          {t.status[run.status] ?? run.status}
          {run.mode === "test" && <span className="chip" style={{ marginLeft: 10 }}>{t.test}</span>}
        </p>
        {run.mode === "test" && <p className="quiet" style={{ margin: 0 }}>{t.testNote}</p>}
        {(run.status === "queued" || run.status === "running") && <p className="quiet" style={{ margin: 0 }}>{t.workerNote}</p>}
        {run.replaces_run_id && <p className="quiet" style={{ margin: 0 }}>{t.replaces}</p>}
        {run.due_at && <p style={{ margin: 0 }}>{t.dueAt(new Date(run.due_at).toLocaleDateString(undefined, { dateStyle: "medium" }))}</p>}
      </div>

      {stopped && (
        <section aria-labelledby="run-stopped" className="panel" style={{ padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
          <h2 id="run-stopped" style={{ fontSize: 18, margin: 0 }}>{t.stopped}</h2>
          <p style={{ margin: 0 }}>
            {run.error_code ? t.stopReasons[run.error_code] ?? errorText(run.error_code) : ""}
            {run.error_detail ? ` ${run.error_detail}` : ""}
          </p>
          <div><button type="button" className="btn btn-main" disabled={busy} onClick={() => void again()}>{t.again}</button></div>
        </section>
      )}

      {run.request && (
        <section aria-labelledby="run-request" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
          <h2 id="run-request" style={{ fontSize: 18, margin: 0 }}>{t.request}</h2>
          <p style={{ margin: 0 }}>{run.request.subject || t.noSubject}{run.request.sender ? ` · ${run.request.sender}` : ""}</p>
          {run.request.text && <p className="quiet" style={{ margin: 0, whiteSpace: "pre-wrap" }}>{run.request.text}</p>}
        </section>
      )}

      <ol style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 12 }}>
        {run.steps.map((s) => <Step key={s.key} step={s} onAnswered={load} />)}
      </ol>
    </div>
  );
}
