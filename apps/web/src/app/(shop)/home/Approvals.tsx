"use client";

// Pending approvals (section 11.4): the facts, a reason field, the buttons for the action,
// "Say no" and "Later". The server checks role, limit and exact content again (7.4); this
// screen only shows what the server allows this person to answer.
import { useCallback, useEffect, useRef, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { QuestionCard } from "../runs/QuestionCard";
import styles from "./home.module.css";

type ActionInfo = {
  id: string;
  kind: string;
  title: string;
  payload: Record<string, unknown>;
  hash: string;
  amount: string | null;
  is_external: boolean;
};
type Approval = {
  id: string;
  purpose: "approve_action" | "question" | "check_action";
  title: string;
  why: string;
  facts: { label: string; value: string }[];
  created_at: string;
  run_step_id: string | null;
  action: ActionInfo | null;
};
type Note = { key: string; text: string; again?: string };
type Answer = "approve" | "change" | "reject";

const POLL_MS = 2000;
const POLL_TRIES = 15;
const REFRESH_MS = 10000;

export function Approvals({ onChange }: { onChange?: () => void } = {}) {
  const t = messages().approvals;
  const [items, setItems] = useState<Approval[] | null>(null);
  const [error, setError] = useState("");
  const [later, setLater] = useState<string[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const alive = useRef(true);

  const load = useCallback(() => {
    api<{ items: Approval[] }>("/approvals").then(
      (d) => { setError(""); setItems(d.items); onChange?.(); },
      (e: unknown) => setError(errorText(e instanceof ApiError ? e.code : "unknown")),
    );
  }, [onChange]);

  useEffect(() => {
    alive.current = true;
    load();
    // Workflow steps ask while the worker runs, so new questions are looked for now and then.
    const timer = setInterval(load, REFRESH_MS);
    return () => { alive.current = false; clearInterval(timer); };
  }, [load]);

  const note = useCallback((n: Note) => setNotes((all) => [n, ...all.filter((x) => x.key !== n.key)].slice(0, 5)), []);

  /** Follows an approved email until the worker has sent it, so the person sees the outcome. */
  const follow = useCallback(async (key: string, actionId: string) => {
    note({ key, text: t.sending });
    for (let i = 0; i < POLL_TRIES && alive.current; i++) {
      await new Promise((r) => setTimeout(r, POLL_MS));
      const a = await api<{ status: string | null }>(`/actions/${actionId}`).catch(() => null);
      if (a?.status === "succeeded") return note({ key, text: t.sent });
      if (a?.status === "failed") return note({ key, text: t.sendFailed, again: actionId });
      if (a?.status === "unknown") { load(); return note({ key, text: t.sendUnknown }); }
    }
    if (alive.current) note({ key, text: t.stillWaiting });
  }, [load, note, t]);

  async function sendAgain(actionId: string) {
    try {
      await api(`/actions/${actionId}/send-again`, { method: "POST" });
      note({ key: actionId, text: t.sendAgainAsked });
      load();
    } catch (e) {
      note({ key: actionId, text: errorText(e instanceof ApiError ? e.code : "unknown") });
    }
  }

  if (error) return <LoadError message={error} onRetry={load} />;
  if (!items) return <Loading />;
  const shown = items.filter((a) => !later.includes(a.id));

  return (
    <section aria-labelledby="approvals-title" className={styles.approvals}>
      <h2 id="approvals-title" style={{ marginBottom: 14 }}>{t.title}</h2>
      <div role="status" aria-live="polite">
        {notes.map((n) => (
          <p key={n.key} className={styles.note}>
            {n.text}{" "}
            {n.again && <button type="button" className="btn-link" onClick={() => void sendAgain(n.again!)}>{t.sendAgain}</button>}
          </p>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="quiet" style={{ margin: 0 }}>{t.none}</p>
      ) : (
        <ul className={styles.cards}>
          {shown.map((a) => (
            <li key={a.id}>
              {a.purpose === "question" && a.run_step_id ? (
                <QuestionCard item={a} reviewHref={`/review/${a.id}`} onLater={() => setLater((l) => [...l, a.id])}
                  onDone={(text) => { note({ key: a.id, text }); load(); }}
                  onStale={(text) => { note({ key: a.id, text }); load(); }} />
              ) : (
              <Card item={a} onLater={() => setLater((l) => [...l, a.id])}
                onDone={(text, follow_id, again) => {
                  note({ key: a.id, text, again });
                  if (follow_id) void follow(a.id, follow_id);
                  load();
                }}
                onStale={(text) => { note({ key: a.id, text }); load(); }} />
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Card({ item, onLater, onDone, onStale }: {
  item: Approval;
  onLater: () => void;
  onDone: (text: string, followActionId?: string, sendAgainId?: string) => void;
  onStale: (text: string) => void;
}) {
  const t = messages().approvals;
  const action = item.action;
  const email = action?.kind === "send_email" ? (action.payload as { to: string[]; subject: string; body: string }) : null;
  const order = action?.kind === "place_order" ? (action.payload as { supplier: string; currency: string; lines: { item: string; quantity: string; unit_price: string }[] }) : null;
  const checking = item.purpose === "check_action";
  const [reason, setReason] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({ to: email?.to.join("\n") ?? "", subject: email?.subject ?? "", body: email?.body ?? "" });
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const reasonId = `reason-${item.id}`;

  async function answer(kind: Answer) {
    if (kind !== "approve" && !reason.trim()) {
      setProblem(t.reasonNeeded);
      document.getElementById(reasonId)?.focus();
      return;
    }
    setBusy(true);
    setProblem("");
    const changes = kind === "change" && email
      ? { ...action!.payload, to: draft.to.split(/\n+/).map((s) => s.trim()).filter(Boolean), subject: draft.subject, body: draft.body }
      : undefined;
    try {
      const r = await api<{ status: string; new_action_id: string | null }>(`/approvals/${item.id}/answer`, {
        method: "POST",
        body: { answer: kind, reason, changes, seen_hash: action?.hash },
      });
      const text = t.done[r.status] ?? t.done.approved!;
      const sending = action?.is_external && action.kind === "send_email";
      if (checking) onDone(text, undefined, r.status === "failed" ? action!.id : undefined);
      else if (r.status === "approved" && sending) onDone(text, action!.id);
      else if (r.status === "changed" && sending && r.new_action_id) onDone(text, r.new_action_id);
      else onDone(text);
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.code === "already_answered") return onStale(t.answeredBy(e.details.answered_by ?? ""));
      if (e instanceof ApiError && e.code === "content_changed") return onStale(t.contentChanged);
      if (e instanceof ApiError && e.code === "not_found") return onStale(errorText("not_found"));
      const field = e instanceof ApiError ? e.fields[0] : undefined;
      setProblem(field?.field === "reason" ? t.reasonNeeded : errorText(field?.code ?? (e instanceof ApiError ? e.code : "unknown")));
    }
  }

  return (
    <article className={`panel ${styles.card}`} aria-labelledby={`title-${item.id}`}>
      <h3 id={`title-${item.id}`} style={{ margin: 0 }}>{item.title}</h3>
      <p className="quiet" style={{ margin: 0 }}>{checking ? t.checkQuestion : t.why[item.why] ?? item.why}</p>
      {checking && <p style={{ margin: 0 }}>{t.why.result_unknown}</p>}

      {item.facts.length > 0 && (
        <dl className={styles.facts}>
          {item.facts.map((f, i) => (<div key={i}><dt className="quiet">{f.label}</dt><dd>{f.value}</dd></div>))}
        </dl>
      )}

      {email && !editing && (
        <div className={styles.email}>
          <p className={styles.mailbox}>{t.testMailbox}</p>
          <dl className={styles.facts}>
            <div><dt className="quiet">{t.to}</dt><dd>{email.to.join(", ")}</dd></div>
            <div><dt className="quiet">{t.subject}</dt><dd>{email.subject}</dd></div>
          </dl>
          <p className={styles.body}>{email.body}</p>
        </div>
      )}
      {email && editing && (
        <div className={styles.email}>
          <p className={styles.mailbox}>{t.testMailbox}</p>
          <label className="field">{t.to}
            <textarea className="input" rows={2} value={draft.to} aria-describedby={`to-hint-${item.id}`}
              onChange={(e) => setDraft({ ...draft, to: e.target.value })} />
          </label>
          <span id={`to-hint-${item.id}`} className="quiet">{t.addressesHint}</span>
          <label className="field">{t.subject}
            <input className="input" value={draft.subject} maxLength={200} onChange={(e) => setDraft({ ...draft, subject: e.target.value })} />
          </label>
          <label className="field">{t.body}
            <textarea className="input" rows={8} value={draft.body} onChange={(e) => setDraft({ ...draft, body: e.target.value })} />
          </label>
        </div>
      )}
      {order && (
        <dl className={styles.facts}>
          <div><dt className="quiet">{t.supplier}</dt><dd>{order.supplier}</dd></div>
          {order.lines.map((l, i) => (<div key={i}><dt className="quiet">{l.quantity} ×</dt><dd>{l.item} · {l.unit_price} {order.currency}</dd></div>))}
          <div><dt className="quiet">{t.total}</dt><dd>{action?.amount} {order.currency}</dd></div>
        </dl>
      )}

      <label className="field" htmlFor={reasonId}>
        {checking || editing ? t.reason : t.reasonOptional}
        <textarea id={reasonId} className="input" rows={2} maxLength={2000} value={reason}
          aria-invalid={problem === t.reasonNeeded || undefined} onChange={(e) => setReason(e.target.value)} />
      </label>
      {problem && <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>}

      <div className={styles.buttons}>
        {checking ? (
          <>
            <button type="button" className="btn btn-main" disabled={busy} onClick={() => void answer("approve")}>{t.wentOut}</button>
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => void answer("reject")}>{t.didNotGoOut}</button>
          </>
        ) : editing ? (
          <>
            <button type="button" className="btn btn-main" disabled={busy} onClick={() => void answer("change")}>{t.saveChange}</button>
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => setEditing(false)}>{t.cancel}</button>
          </>
        ) : (
          <>
            <button type="button" className="btn btn-main" disabled={busy} onClick={() => void answer("approve")}>{email ? t.send : t.approve}</button>
            {email && <button type="button" className="btn btn-outline" disabled={busy} onClick={() => setEditing(true)}>{t.change}</button>}
            <button type="button" className="btn btn-outline" disabled={busy} onClick={() => void answer("reject")}>{t.sayNo}</button>
            <button type="button" className="btn-link" disabled={busy} onClick={onLater}>{t.later}</button>
          </>
        )}
      </div>
    </article>
  );
}
