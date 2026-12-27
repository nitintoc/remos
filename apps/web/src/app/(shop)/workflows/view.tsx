"use client";

// Workflows (section 11.4): starts empty with "No workflows yet. Describe a job, or build one step
// by step." Describing a job (AI drafting) comes in M3 step 7; building step by step works now.
import { useCallback, useEffect, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type WorkflowCatalog, type WorkflowSummary, type WorkflowVersionDetail } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { Builder, type BuilderStart } from "./Builder";

function WorkflowRow({ item, onEdit }: { item: WorkflowSummary; onEdit: (w: WorkflowSummary) => void }) {
  const t = messages().workflows;
  return (
    <li className="panel" style={{ padding: 20, display: "flex", gap: 16, alignItems: "center", justifyContent: "space-between", flexWrap: "wrap" }}>
      <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 0, flex: "1 1 320px" }}>
        <h2 style={{ fontSize: 20, margin: 0 }}>{item.name}</h2>
        <p className="quiet" style={{ margin: 0 }}>
          {t.steps(item.steps)} · {t.triggers[item.trigger] ?? item.trigger} · {t.version(item.active_version ?? item.latest_version)} · {t.status[item.status]}
        </p>
      </div>
      <button type="button" className="btn btn-outline" aria-label={t.editLabel(item.name)} onClick={() => onEdit(item)}>{t.edit}</button>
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
      setOpen({ name: d.name, definition: d.definition, saved: { lineageId: d.lineage_id, version: d.version, activeVersion: item.active_version } });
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
