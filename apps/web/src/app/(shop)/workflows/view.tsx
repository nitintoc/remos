"use client";

// Workflows (section 11.4): starts empty with "No workflows yet. Describe a job, or build one step
// by step." Describing a job asks the AI for a draft (SPEC 6.4); the draft stays in this browser
// tab until the person opens it in the builder, and nothing is made before they confirm each new
// agent and tool. Home's "Create" hands its text over the same way. A workflow that is on starts
// with a request entered here; its runs are listed under it.
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { Blob } from "@/components/Blob";
import { LoadError, Loading } from "@/components/States";
import {
  ApiError,
  api,
  type AgentOptions,
  type RunSummary,
  type WorkflowCatalog,
  type WorkflowDraft,
  type WorkflowSummary,
  type WorkflowVersionDetail,
} from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { Builder, type BuilderStart } from "./Builder";
import { DraftReview, withMade, type StoredDraft } from "./DraftReview";
import { DESCRIBE_KEY } from "./handover";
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

const DRAFT_KEY = "rf.workflowDraft";

function readStored(): StoredDraft | null {
  try {
    const raw = sessionStorage.getItem(DRAFT_KEY);
    return raw ? (JSON.parse(raw) as StoredDraft) : null;
  } catch {
    return null;
  }
}

const aiName = (p: string) => {
  const o = messages().outside;
  return p === "local" ? o.thisComputer : (o.names[p] ?? p);
};

const empty = (): WorkflowDraft["definition"] => ({ schema: 1, trigger: { type: "request" }, steps: [] });

export default function WorkflowsPage() {
  const t = messages().workflows;
  const w = t.describe;
  const [items, setItems] = useState<WorkflowSummary[] | null>(null);
  const [catalog, setCatalog] = useState<WorkflowCatalog | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<BuilderStart | null>(null);
  const [describe, setDescribe] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [describeNote, setDescribeNote] = useState("");
  const [stored, setStored] = useState<StoredDraft | null>(null);
  // Which AI drafts: "" is the shop's default. Never switched without the person (SPEC 8.1).
  const [ais, setAis] = useState<{ providers: string[]; fallback: string }>({ providers: [], fallback: "local" });
  const [aiChoice, setAiChoice] = useState("");
  const abort = useRef<AbortController | null>(null);
  useEffect(() => () => abort.current?.abort(), []);

  function keep(next: StoredDraft | null) {
    setStored(next);
    if (next) sessionStorage.setItem(DRAFT_KEY, JSON.stringify(next));
    else sessionStorage.removeItem(DRAFT_KEY);
  }

  const startDraft = useCallback(async (text: string, provider: string) => {
    setDescribeNote("");
    setDrafting(true);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const draft = await api<WorkflowDraft>("/workflows/draft/ai", { method: "POST", body: { description: text, provider: provider || null }, signal: controller.signal });
      const next = { draft, made: {} };
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(next));
      setStored(next);
    } catch (err) {
      if (abort.current !== controller) return;
      const code = err instanceof ApiError ? err.code : "unknown";
      if (code === "cancelled") setDescribeNote(w.cancelled);
      else if (code === "workflow_draft_invalid" || code.startsWith("ai_")) {
        // The AI is off or could not draft one that holds: the person builds it by hand.
        const notice = code === "workflow_draft_invalid" ? w.invalid : code === "ai_too_slow" ? w.tooSlow : errorText(code);
        setOpen({ name: "", definition: empty(), saved: null, notice });
      } else setDescribeNote(errorText(code));
    } finally {
      if (abort.current === controller) setDrafting(false);
    }
  }, [w]);

  const load = useCallback(
    () =>
      Promise.all([
        api<{ items: WorkflowSummary[] }>("/workflows"),
        api<WorkflowCatalog>("/workflows/catalog"),
        api<AgentOptions>("/agents/options"),
      ]).then(
        ([list, cat, options]) => {
          setItems(list.items);
          setCatalog(cat);
          setAis({ providers: options.providers, fallback: options.default_provider });
          setStored(readStored());
          // Text handed over from Home's "Create".
          const handed = sessionStorage.getItem(DESCRIBE_KEY);
          if (handed) {
            sessionStorage.removeItem(DESCRIBE_KEY);
            setDescribe(handed);
            void startDraft(handed, "");
          }
        },
        (err: unknown) => setError(errorText(err instanceof ApiError ? err.code : "unknown")),
      ),
    [startDraft],
  );
  useEffect(() => {
    void load();
  }, [load]);

  function submitDescribe(e: React.FormEvent) {
    e.preventDefault();
    const text = describe.trim();
    if (!text) { setDescribeNote(w.describeFirst); return; }
    void startDraft(text, aiChoice);
  }

  async function openDraft(s: StoredDraft) {
    const definition = withMade(s);
    keep(null);
    await load();
    setOpen({ name: s.draft.name, definition, saved: null });
    window.scrollTo(0, 0);
  }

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
  if (drafting) {
    return (
      <div role="status" className="appear" style={{ maxWidth: 760, paddingTop: 60, display: "flex", flexDirection: "column", gap: 26 }}>
        <p style={{ margin: 0, fontSize: 32, lineHeight: 1.2, overflowWrap: "anywhere" }}>“{describe.trim()}”</p>
        <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
          <Blob size={96} cells={17} energy={1} />
          <span className="quiet" style={{ fontSize: 18, flex: "1 1 240px" }}>{w.thinking}</span>
        </div>
        <div><button type="button" className="btn btn-outline" onClick={() => abort.current?.abort()}>{w.cancel}</button></div>
      </div>
    );
  }
  if (stored) {
    return <DraftReview stored={stored} catalog={catalog} onChange={keep} onOpen={() => void openDraft(stored)} onDiscard={() => keep(null)} />;
  }

  const fresh: BuilderStart = { name: "", definition: empty(), saved: null };
  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 28, maxWidth: 900 }}>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16, justifyContent: "space-between" }}>
        <h1>{t.title}</h1>
        <button type="button" className="btn btn-outline" onClick={() => setOpen(fresh)}>{t.build}</button>
      </div>
      <form onSubmit={submitDescribe} className="panel" style={{ padding: 24, display: "flex", flexDirection: "column", gap: 14 }}>
        <label htmlFor="wf-describe" style={{ fontSize: 22 }}>{w.title}</label>
        <textarea id="wf-describe" className="input" rows={3} value={describe} maxLength={4000}
          placeholder={w.placeholder} onChange={(e) => setDescribe(e.target.value)}
          style={{ fontSize: 18, resize: "vertical", paddingTop: 12 }} />
        {ais.providers.length > 1 && (
          <label className="field" style={{ maxWidth: 420 }}>
            <span>{w.which}</span>
            <select className="input" value={aiChoice} onChange={(e) => setAiChoice(e.target.value)}>
              <option value="">{w.shopDefault(aiName(ais.fallback))}</option>
              {ais.providers.map((p) => <option key={p} value={p}>{aiName(p)}</option>)}
            </select>
          </label>
        )}
        {(aiChoice || ais.fallback) !== "local" && <p className="quiet" style={{ margin: 0, maxWidth: 640 }}>{w.outside}</p>}
        <div style={{ display: "flex", alignItems: "center", gap: 14, flexWrap: "wrap" }}>
          <button type="submit" className="btn btn-main">{w.draft}</button>
          {describeNote && <span role="alert" className="error">{describeNote}</span>}
        </div>
      </form>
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
