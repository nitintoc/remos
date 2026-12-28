"use client";

// Overview (SPEC 11.4). A new shop sees its setup steps. A running shop (one with a live run) sees
// what waits, what is due, what runs, what to reorder, the last seven days and the latest events.
import Link from "next/link";
import { useSession } from "@/components/session";
import { LoadError, Loading } from "@/components/States";
import type { HomeOverview } from "@/lib/api";
import { messages } from "@/lib/i18n";
import styles from "./home.module.css";

// Setup steps that are not built yet say so instead of pretending to work.
const MILESTONE: Record<string, string> = { email: "4", backup: "5" };
const OPEN: Record<string, string> = { ai: "/ai", assets: "/assets", workflow: "/workflows" };

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function sameDay(a: Date, b: Date): boolean {
  return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
}

export function OverviewView({ data, failed, onRetry, onOpen }: {
  data: HomeOverview | null;
  failed: boolean;
  onRetry: () => void;
  onOpen: (view: "approvals" | "decisions" | "actions") => void;
}) {
  if (!data) return failed ? <LoadError onRetry={onRetry} /> : <Loading />;
  return data.running_shop ? <Running data={data} onOpen={onOpen} /> : <SetupSteps />;
}

function SetupSteps() {
  const t = messages();
  const me = useSession();
  const details = me.shop_details;
  return (
    <section aria-labelledby="setup-title">
      <h2 id="setup-title" style={{ marginBottom: 14 }}>{t.home.setupTitle(me.shop.name)}</h2>
      <ol className={`${styles.steps} appear-list`}>
        {t.home.steps.map((s) => {
          const note = s.key === "assets" ? t.home.machinesAdded(details?.machine_count ?? 0) : s.note;
          return (
            <li key={s.key} className={styles.step}>
              <span aria-hidden="true" className={styles.dot} />
              <span style={{ flex: "1 1 320px", minWidth: 0 }}>
                <span style={{ display: "block", fontSize: 18 }}>{s.name}</span>
                {note && <span className="quiet" style={{ display: "block" }}>{note}</span>}
              </span>
              {MILESTONE[s.key] ? (
                <span className="quiet">{t.notBuilt.badge} · M{MILESTONE[s.key]}</span>
              ) : (
                <Link href={OPEN[s.key] ?? "/home"} className="btn btn-outline">{t.home.open[s.key]}</Link>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Running({ data, onOpen }: { data: HomeOverview; onOpen: (view: "approvals" | "decisions" | "actions") => void }) {
  const t = messages().overview;
  const now = new Date();
  const today = data.due.filter((d) => new Date(d.due_at) < now || sameDay(new Date(d.due_at), now));
  const later = data.due.filter((d) => !today.includes(d));
  const most = Math.max(1, ...data.activity.map((a) => a.count));

  return (
    <>
      <div className={`${styles.tiles} appear-list`}>
        <Tile title={t.approvalsWaiting} count={data.approvals_waiting} note={t.approvalsWaitingNote} onOpen={() => onOpen("approvals")} />
        <Tile title={t.waitingForYou} count={data.waiting_for_you} note={t.waitingForYouNote} onOpen={() => onOpen("approvals")} />
        <Tile title={t.dueToday} count={today.length} note={data.due.length ? "" : t.noDueDates} />
        <Tile title={t.running} count={data.running.length} />
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))", gap: 28 }}>
        <section aria-labelledby="due-title">
          <h2 id="due-title" style={{ marginBottom: 10 }}>{t.upcoming}</h2>
          {data.due.length === 0 ? <p className="quiet" style={{ margin: 0 }}>{t.noDueDates}</p> : (
            <ul className={styles.list}>
              {[...today, ...later].map((d) => (
                <li key={d.run_id}>
                  <Link href={`/runs/${d.run_id}`}>{d.subject || t.noSubject}</Link>
                  <span className="quiet">{d.workflow}</span>
                  <span>{when(d.due_at)}{new Date(d.due_at) < now ? ` · ${t.overdue}` : ""}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="running-title">
          <h2 id="running-title" style={{ marginBottom: 10 }}>{t.running}</h2>
          {data.running.length === 0 ? <p className="quiet" style={{ margin: 0 }}>{t.nothingRunning}</p> : (
            <ul className={styles.list}>
              {data.running.map((r) => (
                <li key={r.run_id}>
                  <Link href={`/runs/${r.run_id}`}>{r.workflow}</Link>
                  <span className="quiet">{r.subject || t.noSubject}</span>
                  <span>{messages().runs.status[r.status] ?? r.status}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section aria-labelledby="reorder-title">
          <h2 id="reorder-title" style={{ marginBottom: 10 }}>{t.reorder}</h2>
          {data.reorder.length === 0 ? <p className="quiet" style={{ margin: 0 }}>{t.reorderNone}</p> : (
            <ul className={styles.list}>
              {data.reorder.map((r) => (
                <li key={r.id}><span>{r.name}</span><span className="quiet">{t.stock(r.in_stock, r.reorder_at)}</span></li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section aria-labelledby="activity-title">
        <h2 id="activity-title" style={{ marginBottom: 4 }}>{t.activity}</h2>
        <p className="quiet" style={{ margin: "0 0 14px" }}>{t.activityNote}</p>
        <ol className={styles.bars}>
          {data.activity.map((a) => {
            const day = new Date(`${a.day}T12:00:00Z`).toLocaleDateString(undefined, { weekday: "short" });
            return (
              <li key={a.day} aria-label={t.activityDay(day, a.count)}>
                <span aria-hidden="true">{a.count}</span>
                <span aria-hidden="true" className={styles.fill} style={{ height: `${(a.count / most) * 80}%` }} />
                <span aria-hidden="true" className="quiet" style={{ fontSize: 14 }}>{day}</span>
              </li>
            );
          })}
        </ol>
      </section>

      <section aria-labelledby="latest-title">
        <h2 id="latest-title" style={{ marginBottom: 10 }}>{t.latest}</h2>
        {data.latest.length === 0 ? <p className="quiet" style={{ margin: 0 }}>{t.noEvents}</p> : (
          <ul className={styles.list}>
            {data.latest.map((e) => (
              <li key={`${e.type}-${e.id}`}>
                <span className="quiet">{when(e.at)}</span>
                <span>{e.title}</span>
                <span className="quiet">
                  {e.type === "decision" ? t.eventDecision(e.who.name) : t.eventAction(messages().actions.statuses[e.status] ?? e.status)}
                </span>
                {e.run_id && <Link href={`/runs/${e.run_id}`} className="btn-link">{t.open}</Link>}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function Tile({ title, count, note, onOpen }: { title: string; count: number; note?: string; onOpen?: () => void }) {
  return (
    <div className={`panel ${styles.tile}`}>
      <span className="quiet">{title}</span>
      <span className={styles.big}>{count}</span>
      {note && <span className="quiet" style={{ fontSize: 14 }}>{note}</span>}
      {onOpen && count > 0 && (
        <button type="button" className="btn-link" style={{ alignSelf: "flex-start" }} onClick={onOpen}>
          {messages().overview.open}<span className="sr-only"> {title}</span>
        </button>
      )}
    </div>
  );
}
