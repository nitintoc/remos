"use client";

// Workflows (section 11.4): starts empty with "No workflows yet. Describe a job, or build one step
// by step." Describing a job (AI drafting) comes in M3 step 7. A workflow that is on starts with a
// request entered here; its runs are listed under it.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type RunSummary, type WorkflowCatalog, type WorkflowSummary, type WorkflowVersionDetail } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { Builder, type BuilderStart } from "./Builder";
import { StartRun } from "./StartRun";

function RunsList({ lineageId }: { lineageId: string }) {
  const t = messages().runs;
  const [items, setItems] = useState<RunSummary[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ items: RunSummary[] }>(`/workflows/${lineageId}/runs`).then(
      (r) => setItems(r.items),
      (e: unknown) => setError(errorText(e instanceof ApiError ? e.code : "unknown")),
    );
  }, [lineageId]);
  if (error) return <p className="error" style={{ margin: 0 }}>{error}</p>;
  if (!items) return <Loading />;
  if (items.length === 0) return <p className="quiet" style={{ margin: 0 }}>{t.none}</p>;
  return (
    <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 8 }}>
      {items.map((r) => (
        <li key={r.id} style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "baseline" }}>
          <Link href={`/runs/${r.id}`}>{r.subject || t.noSubject}</Link>
          <span className="quiet">
            {new Date(r.created_at).toLocaleString()} · {t.status[r.status] ?? r.status}
            {r.mode === "test" ? ` · ${t.test}` : ""}
          </span>
        </li>
      ))}
    </ul>
  );
}

function WorkflowRow({ item, onEdit }: { item: WorkflowSummary; onEdit: (w: WorkflowSummary) => void }) {
  const t = messages().workflows;
  const r = messages().runs;
  const [starting, setStarting] = useState(false);
  const [showRuns, setShowRuns] = useState(false);
  const on = item.active_version !== null;
  return (
    <li className="panel" style={{ padding: 20, display: "flex", flexDirection: "column", gap: 16 }}>
      <div style={{ display: "flex", gap: 16, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
        <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0, flex: "1 1 320px" }}>
          <h2 style={{ fontSize: 20, margin: 0 }}>{item.name}</h2>
          <p className="quiet" style={{ margin: 0 }}>
            {t.steps(item.steps)} · {t.triggers[item.trigger] ?? item.trigger} · {t.version(item.active_version ?? item.latest_version)} · {t.status[item.status]}
          </p>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {on && item.trigger === "request" && (
            <button type="button" className="btn btn-main" aria-label={r.startLabel(item.name)} onClick={() => setStarting(true)}>{r.start}</button>
          )}
          <button type="button" className="btn btn-outline" aria-expanded={showRuns} aria-label={r.showLabel(item.name)}
            onClick={() => setShowRuns((v) => !v)}>{r.show}</button>
          <button type="button" className="btn btn-outline" aria-label={t.editLabel(item.name)} onClick={() => onEdit(item)}>{t.edit}</button>
        </div>
      </div>
      {starting && <StartRun name={item.name} lineageId={item.lineage_id} mode="live" onCancel={() => setStarting(false)} />}
      {showRuns && <RunsList lineageId={item.lineage_id} />}
    </li>
  );
}

export default function WorkflowsPage() {
  const t = messages().workflows;
  const [items, setItems] = useState<WorkflowSummary[] | null>(null);
  const [catalog, setCatalog] = useState<WorkflowCatalog | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<BuilderStart | null>(null);

  const load = useCallback(
    () =>
      Promise.all([api<{ items: WorkflowSummary[] }>("/workflows"), api<WorkflowCatalog>("/workflows/catalog")]).then(
        ([list, cat]) => {
          setItems(list.items);
          setCatalog(cat);
        },
        (err: unknown) => setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      ),
    [],
  );
  useEffect(() => {
    void load();
  }, [load]);

  async function edit(item: WorkflowSummary) {
    try {
      const d = await api<WorkflowVersionDetail>(`/workflows/versions/${item.latest_id}`);
      setOpen({ name: d.name, definition: d.definition, saved: { id: d.id, lineageId: d.lineage_id, version: d.version, activeVersion: item.active_version } });
      window.scrollTo(0, 0);
    } catch (err) {
      setError(errorText(err instanceof ApiError ? err.code : "unknown"));
    }
  }

  async function back() {
    setOpen(null);
    await load();
  }

  if (error) return <LoadError message={error} onRetry={() => { setError(""); void load(); }} />;
  if (!items || !catalog) return <Loading />;
  if (open) return <Builder start={open} catalog={catalog} onBack={() => void back()} />;

  const fresh: BuilderStart = { name: "", definition: { schema: 1, trigger: { type: "request" }, steps: [] }, saved: null };
  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 28, maxWidth: 900 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, justifyContent: "space-between" }}>
        <h1>{t.title}</h1>
        <button type="button" className="btn btn-main" onClick={() => setOpen(fresh)}>{t.build}</button>
      </div>
      {items.length === 0 ? (
        <p style={{ margin: 0, fontSize: 20, maxWidth: 560 }}>{t.empty}</p>
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0, display: "flex", flexDirection: "column", gap: 16 }}>
          {items.map((w) => <WorkflowRow key={w.lineage_id} item={w} onEdit={(x) => void edit(x)} />)}
        </ul>
      )}
    </div>
  );
}
