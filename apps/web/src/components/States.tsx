"use client";

// The shared states every screen needs (section 11.5).
import { Ring } from "@/components/Ring";
import { messages } from "@/lib/i18n";

export function Loading() {
  const t = messages();
  return (
    <div role="status" style={{ display: "flex", alignItems: "center", gap: 12, padding: "40px 0" }}>
      <Ring /> <span className="quiet">{t.common.loading}</span>
    </div>
  );
}

export function LoadError({ message, onRetry }: { message?: string; onRetry?: () => void }) {
  const t = messages();
  return (
    <div role="alert" className="appear" style={{ display: "flex", flexDirection: "column", gap: 12, padding: "40px 0", maxWidth: 560 }}>
      <h2>{t.states.loadFailed}</h2>
      <p className="quiet" style={{ margin: 0 }}>{message ?? t.states.loadFailedNext}</p>
      {onRetry && <button type="button" className="btn btn-outline" style={{ alignSelf: "flex-start" }} onClick={onRetry}>{t.common.tryAgain}</button>}
    </div>
  );
}

export function NoPermission() {
  const t = messages();
  return (
    <div role="alert" className="appear" style={{ padding: "40px 0" }}>
      <p style={{ margin: 0 }}>{t.states.noPermission}</p>
    </div>
  );
}

/** For pages of later milestones. Says plainly that they are not built (CLAUDE.md: never present simulated parts as working). */
export function NotBuilt({ title, milestone }: { title: string; milestone: string }) {
  const t = messages();
  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 12 }}>
      <h1>{title}</h1>
      <p className="quiet" style={{ margin: 0 }}>
        <span style={{ display: "inline-block", marginRight: 10, padding: "2px 10px", borderRadius: 22, border: "1px solid var(--outline)", color: "var(--text)" }}>
          {t.notBuilt.badge}
        </span>
        {t.notBuilt.body(milestone)}
      </p>
    </div>
  );
}
