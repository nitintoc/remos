"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { AiIntro } from "@/components/AiIntro";
import { useSession } from "@/components/session";
import { api, type HomeOverview } from "@/lib/api";
import { messages } from "@/lib/i18n";
import { Approvals } from "./Approvals";
import { ActionsView, DecisionsView } from "./Record";
import { OverviewView } from "./Overview";
import { DESCRIBE_KEY } from "../workflows/handover";
import styles from "./home.module.css";

// Home (SPEC 11.4): the text field "What should run by itself?", then four views.
// "Create" opens Workflows, which drafts a workflow from the text (SPEC 6.4).
const VIEWS = ["overview", "approvals", "decisions", "actions"] as const;
type View = (typeof VIEWS)[number];
const REFRESH_MS = 10000;

export default function Home() {
  const t = messages();
  const me = useSession();
  const router = useRouter();
  const idea = me.shop_details?.biggest_time_loss.trim() ?? "";
  const [text, setText] = useState("");
  const [view, setView] = useState<View>("overview");
  const [overview, setOverview] = useState<HomeOverview | null>(null);
  const [overviewError, setOverviewError] = useState(false);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  const loadOverview = useCallback(() => {
    api<HomeOverview>("/home/overview").then(
      (o) => { setOverview(o); setOverviewError(false); },
      () => setOverviewError(true),
    );
  }, []);
  useEffect(() => {
    loadOverview();
    const timer = setInterval(loadOverview, REFRESH_MS);
    return () => clearInterval(timer);
  }, [loadOverview]);

  const waiting = overview ? overview.approvals_waiting + overview.waiting_for_you : 0;

  function create(e: React.FormEvent) {
    e.preventDefault();
    if (!text.trim()) return;
    sessionStorage.setItem(DESCRIBE_KEY, text.trim());
    router.push("/workflows");
  }

  function onKey(e: React.KeyboardEvent, i: number) {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    const to = e.key === "Home" ? 0 : e.key === "End" ? VIEWS.length - 1 : (i + step + VIEWS.length) % VIEWS.length;
    if (!step && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    setView(VIEWS[to]!);
    tabs.current[to]?.focus();
  }

  return (
    <div className={`${styles.page} appear`}>
      <AiIntro />
      <form onSubmit={create} className={styles.prompt}>
        <label htmlFor="cmd" className="h1">{t.home.prompt}</label>
        <div className={styles.bar}>
          <input id="cmd" type="text" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)}
            placeholder={t.home.promptHint} className={styles.cmd} maxLength={4000} />
          <button type="submit" className="btn btn-main" disabled={!text.trim()}>{t.home.create}</button>
        </div>
        {idea && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button type="button" className="chip" aria-pressed={text === idea} onClick={() => setText(idea)}
              aria-label={`${t.home.yourIdea}: ${idea}`}>
              {idea}
            </button>
          </div>
        )}
      </form>

      <div>
        <div role="tablist" aria-label={t.homeViews.label} className={styles.tabs}>
          {VIEWS.map((v, i) => (
            <button key={v} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`tab-${v}`}
              aria-selected={view === v} aria-controls={`view-${v}`} tabIndex={view === v ? 0 : -1}
              className={styles.tab} onClick={() => setView(v)} onKeyDown={(e) => onKey(e, i)}>
              {t.homeViews[v]}
              {v === "approvals" && waiting > 0 && <span className={styles.count}>{waiting}</span>}
            </button>
          ))}
        </div>
        <div role="tabpanel" id={`view-${view}`} aria-labelledby={`tab-${view}`} className={styles.view}>
          {view === "overview" && (
            <OverviewView data={overview} failed={overviewError} onRetry={loadOverview} onOpen={setView} />
          )}
          {view === "approvals" && <Approvals onChange={loadOverview} />}
          {view === "decisions" && <DecisionsView />}
          {view === "actions" && <ActionsView />}
        </div>
      </div>
    </div>
  );
}
