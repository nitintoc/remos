"use client";

import Link from "next/link";
import { useState } from "react";
import { AiIntro } from "@/components/AiIntro";
import { useSession } from "@/components/session";
import { Approvals } from "./Approvals";
import { messages } from "@/lib/i18n";
import styles from "./home.module.css";

// Home before M3 step 6: pending approvals (step 2) above the setup steps. The tabs for
// decisions, actions and the overview arrive in M3 step 6.
// Setup steps that are not built yet say so instead of pretending to work.
const MILESTONE: Record<string, string> = { email: "4", workflow: "3", backup: "5" };
const OPEN: Record<string, string> = { ai: "/ai", assets: "/assets" };

export default function Home() {
  const t = messages();
  const me = useSession();
  const details = me.shop_details;
  const idea = details?.biggest_time_loss.trim() ?? "";
  const [text, setText] = useState("");

  return (
    <div className={`${styles.page} appear`}>
      <AiIntro />
      <form onSubmit={(e) => e.preventDefault()} className={styles.prompt}>
        <label htmlFor="cmd" className="h1">{t.home.prompt}</label>
        <div className={styles.bar}>
          <input id="cmd" type="text" autoComplete="off" value={text} onChange={(e) => setText(e.target.value)}
            placeholder={t.home.promptHint} className={styles.cmd} aria-describedby="cmd-note" />
          <button type="submit" className="btn btn-main" disabled>{t.home.create}</button>
        </div>
        <p id="cmd-note" className="quiet" style={{ margin: 0 }}>{t.notBuilt.body(MILESTONE.workflow!)}</p>
        {idea && (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
            <button type="button" className="chip" aria-pressed={text === idea} onClick={() => setText(idea)}
              aria-label={`${t.home.yourIdea}: ${idea}`}>
              {idea}
            </button>
          </div>
        )}
      </form>

      <Approvals />

      <section>
        <h2 style={{ marginBottom: 14 }}>{t.home.setupTitle(me.shop.name)}</h2>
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
    </div>
  );
}
