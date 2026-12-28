"use client";

// Decisions and Actions (SPEC 11.4), each in two sections, AI and Human, newest first.
// Decisions: when, decision, agent (or tool), based on, what came of it; for people also the reason.
// Actions: when, action, who, workflow, status; the details show who proposed, approved and sent it.
// Test runs never appear here. Wide tables scroll inside their own box (11.5).
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { api, type ActionItem, type DecisionItem, type Page, type ShownValue } from "@/lib/api";
import { messages } from "@/lib/i18n";
import styles from "./home.module.css";

const LIMIT = 50;
type Side = "ai" | "human";

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** One section's pages: the first on load, more on "Show more". */
function usePages<T>(path: string, side: Side) {
  const [items, setItems] = useState<T[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  const load = useCallback((before: string | null) => {
    const q = new URLSearchParams({ side, limit: String(LIMIT) });
    if (before) q.set("before", before);
    api<Page<T>>(`${path}?${q.toString()}`).then(
      (p) => { setItems((old) => (before ? [...(old ?? []), ...p.items] : p.items)); setNext(p.next); setFailed(false); setBusy(false); },
      () => { setFailed(true); setBusy(false); },
    );
  }, [path, side]);
  useEffect(() => { load(null); }, [load]);
  return {
    items, next, failed, busy,
    more: () => { setBusy(true); load(next); },
    retry: () => { setFailed(false); load(null); },
  };
}

function Section<T>({ id, title, path, side, head, row }: {
  id: string;
  title: string;
  path: string;
  side: Side;
  head: string[];
  row: (item: T) => React.ReactNode;
}) {
  const t = messages().decisions;
  const page = usePages<T>(path, side);
  return (
    <section aria-labelledby={id}>
      <h2 id={id} style={{ marginBottom: 10 }}>{title}</h2>
      {page.items === null ? (page.failed ? <LoadError onRetry={page.retry} /> : <Loading />) : page.items.length === 0 ? (
        <p className="quiet" style={{ margin: 0 }}>{path.endsWith("decisions") ? t.none : messages().actions.none}</p>
      ) : (
        <>
          <div className={styles.scroll} tabIndex={0} role="region" aria-labelledby={id}>
            <table className={styles.table}>
              <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
              <tbody>{page.items.map(row)}</tbody>
            </table>
          </div>
          {page.next && (
            <button type="button" className="btn btn-outline" style={{ alignSelf: "flex-start", marginTop: 12 }} disabled={page.busy} onClick={page.more}>
              {t.more}
            </button>
          )}
          {page.failed && <p className="error" role="alert">{messages().states.loadFailed}</p>}
        </>
      )}
    </section>
  );
}

function Value({ v }: { v: ShownValue }) {
  const t = messages().decisions;
  const shown = v.rows !== undefined ? t.rows(v.rows) : v.yes_no !== undefined ? (v.yes_no ? t.yes : t.no) : v.value;
  return <li><span className="quiet">{v.label}: </span>{shown}</li>;
}

function CameOf({ d }: { d: DecisionItem }) {
  const t = messages().decisions;
  const c = d.came_of;
  const text = c.kind === "replaced" ? t.replaced(c.who) : (c.status ? t.run[c.status] ?? c.status : "–");
  return (
    <>
      <span>{text}</span>
      {c.kind === "replaced" && c.reason && <span className="quiet" style={{ display: "block" }}>“{c.reason}”</span>}
      {d.run_id && <Link href={`/runs/${d.run_id}`} className="btn-link" style={{ display: "block" }}>{t.openRun}</Link>}
    </>
  );
}

export function DecisionsView() {
  const t = messages().decisions;
  const decision = (d: DecisionItem) => (
    <td className={styles.cell}>
      <span style={{ display: "block" }}>{d.title}</span>
      <ul className={styles.values}>{d.decision.map((v) => <Value key={v.label} v={v} />)}</ul>
    </td>
  );
  return (
    <>
      <Section<DecisionItem> id="decisions-ai" title={t.ai} path="/home/decisions" side="ai"
        head={[t.when, t.decision, t.agent, t.basedOn, t.cameOf]}
        row={(d) => (
          <tr key={d.id}>
            <td style={{ whiteSpace: "nowrap" }}>{when(d.at)}</td>
            {decision(d)}
            <td>{d.who.name}{d.who.type === "tool" && <span className="quiet"> · {t.tool}</span>}</td>
            <td className={styles.cell}>{d.based_on.length ? d.based_on.map((b) => b.name).join(", ") : "–"}</td>
            <td className={styles.cell}><CameOf d={d} /></td>
          </tr>
        )} />
      <Section<DecisionItem> id="decisions-human" title={t.human} path="/home/decisions" side="human"
        head={[t.when, t.decision, t.person, t.reason, t.cameOf]}
        row={(d) => (
          <tr key={d.id}>
            <td style={{ whiteSpace: "nowrap" }}>{when(d.at)}</td>
            {decision(d)}
            <td>{d.who.name}</td>
            <td className={styles.cell}>{d.reason || "–"}</td>
            <td className={styles.cell}><CameOf d={d} /></td>
          </tr>
        )} />
    </>
  );
}

export function ActionsView() {
  const t = messages().actions;
  const row = (a: ActionItem) => (
    <tr key={a.id}>
      <td style={{ whiteSpace: "nowrap" }}>{when(a.at)}</td>
      <td className={styles.cell}>
        {a.title}
        <details>
          <summary className="btn-link">{t.details}</summary>
          <dl style={{ margin: "6px 0 0" }}>
            <dt className="quiet">{t.proposedBy}</dt><dd style={{ margin: 0 }}>{a.proposed_by ?? "–"}</dd>
            {a.approved_by && <><dt className="quiet">{t.approvedBy}</dt><dd style={{ margin: 0 }}>{a.approved_by}</dd></>}
            {a.rejected_by && <><dt className="quiet">{t.rejectedBy}</dt><dd style={{ margin: 0 }}>{a.rejected_by}</dd></>}
            {a.carried_out_by && <><dt className="quiet">{t.carriedOutBy}</dt><dd style={{ margin: 0 }}>{a.carried_out_by}</dd></>}
          </dl>
        </details>
      </td>
      <td>{a.who ?? "–"}</td>
      <td className={styles.cell}>{a.run_id ? <Link href={`/runs/${a.run_id}`}>{a.workflow}</Link> : (a.workflow ?? "–")}</td>
      <td>{t.statuses[a.status] ?? a.status}</td>
    </tr>
  );
  return (
    <>
      <Section<ActionItem> id="actions-ai" title={t.ai} path="/home/actions" side="ai"
        head={[t.when, t.action, t.agent, t.workflow, t.status]} row={row} />
      <Section<ActionItem> id="actions-human" title={t.human} path="/home/actions" side="human"
        head={[t.when, t.action, t.person, t.workflow, t.status]} row={row} />
    </>
  );
}
