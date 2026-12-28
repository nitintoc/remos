"use client";

// Review a decision (SPEC 11.4): the question as the title, a picture of the part with the holes
// marked, why it is asked, what it is based on, the editable values with a live price, and the
// answer. A change needs a reason. The live price comes from the shop's own tools, run again by
// the server with the person's values; nothing is saved until the person answers (decision 0025).
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { LoadError, Loading } from "@/components/States";
import { ApiError, api, type PartView as PartData, type PreviewResult, type QuestionForm, type RunDetail, type ToolField } from "@/lib/api";
import { errorText, messages } from "@/lib/i18n";
import { QuestionCard, type StepQuestion } from "../../runs/QuestionCard";
import { PartView } from "./PartView";

const WAIT_MS = 400;  // after the last keystroke

function shown(spec: ToolField, v: unknown): string {
  if (v === null || v === undefined || v === "") return "–";
  if (typeof v === "object") return JSON.stringify(v);
  return `${String(v)}${spec.unit ? ` ${spec.unit}` : ""}`;
}

export default function ReviewPage() {
  const t = messages().review;
  const { id } = useParams<{ id: string }>();
  const [item, setItem] = useState<StepQuestion | null>(null);
  const [missing, setMissing] = useState(false);
  const [failed, setFailed] = useState(false);
  const [done, setDone] = useState("");
  const [form, setForm] = useState<QuestionForm | null>(null);

  const load = useCallback(() => {
    api<StepQuestion>(`/approvals/${id}`).then(setItem, (e: unknown) => {
      if (e instanceof ApiError && e.code === "not_found") setMissing(true);
      else setFailed(true);
    });
  }, [id]);
  useEffect(() => { load(); }, [load]);

  const back = <Link href="/home" className="btn-link">{t.back}</Link>;
  if (done || missing) {
    return (
      <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 14, maxWidth: 720 }}>
        <p role="status" style={{ margin: 0 }}>{done || t.notFound}</p>
        {back}
      </div>
    );
  }
  if (failed) return <LoadError onRetry={() => { setFailed(false); load(); }} />;
  if (!item) return <Loading />;

  return (
    <div className="appear" style={{ display: "flex", flexDirection: "column", gap: 20, maxWidth: 1180, margin: "0 auto" }}>
      {back}
      <p className="quiet" style={{ margin: 0 }}>{t.title}</p>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 420px), 1fr))", gap: 24, alignItems: "start" }}>
        <Review item={item} onForm={setForm} onDone={setDone} />
        <section aria-labelledby="part-title" className="panel" style={{ padding: 20, display: "flex", flexDirection: "column", gap: 12 }}>
          <h2 id="part-title" style={{ margin: 0, fontSize: 20 }}>{t.part}</h2>
          {form ? <Part runId={form.run_id} /> : <Loading />}
        </section>
      </div>
    </div>
  );
}

function Review({ item, onForm, onDone }: { item: StepQuestion; onForm: (f: QuestionForm) => void; onDone: (text: string) => void }) {
  const [phase, setPhase] = useState<QuestionForm["phase"]>(null);
  const [baseline, setBaseline] = useState<PreviewResult | null>(null);
  const [current, setCurrent] = useState<PreviewResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const wanted = useRef<string | null>(null);  // the newest values, as JSON
  const running = useRef(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stepId = item.run_step_id;

  /** One preview at a time; when it ends, the newest values run next (never an old answer last). */
  const run = useCallback(async () => {
    if (running.current || !stepId) return;
    running.current = true;
    setBusy(true);
    while (wanted.current !== null) {
      const values = JSON.parse(wanted.current) as Record<string, unknown>;
      wanted.current = null;
      try {
        const r = await api<PreviewResult>(`/runs/steps/${stepId}/preview`, { method: "POST", body: { values } });
        if (Object.keys(values).length === 0) setBaseline((b) => b ?? r);
        setCurrent(r);
        setProblem("");
      } catch (e) {
        // A value that does not fit yet (still typing): the answer itself will say what is wrong.
        const code = e instanceof ApiError ? e.code : "unknown";
        if (code === "invalid_input") setCurrent(null);
        setProblem(code === "invalid_input" ? "" : errorText(code));
      }
    }
    running.current = false;
    setBusy(false);
  }, [stepId]);

  const onValues = useCallback((changed: Record<string, unknown>) => {
    wanted.current = JSON.stringify(changed);
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void run(), WAIT_MS);
  }, [run]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  const withForm = useCallback((f: QuestionForm) => { setPhase(f.phase); onForm(f); }, [onForm]);
  const previewing = phase === "review" || phase === "person";

  return (
    <QuestionCard item={item} headingLevel={1} onForm={withForm} onValues={previewing ? onValues : undefined}
      onDone={onDone} onStale={onDone}>
      {previewing && <Price baseline={baseline} current={current} busy={busy} problem={problem} />}
    </QuestionCard>
  );
}

function Price({ baseline, current, busy, problem }: { baseline: PreviewResult | null; current: PreviewResult | null; busy: boolean; problem: string }) {
  const t = messages().review;
  const shownResult = current ?? baseline;
  return (
    <section aria-labelledby="price-title" aria-busy={busy} style={{ borderTop: "1px solid var(--line)", paddingTop: 14, display: "flex", flexDirection: "column", gap: 8 }}>
      <h2 id="price-title" style={{ margin: 0, fontSize: 18 }}>{t.price}</h2>
      <p className="quiet" style={{ margin: 0, fontSize: 14 }}>{t.priceHint}</p>
      <div aria-live="polite" style={{ display: "flex", flexDirection: "column", gap: 8 }}>
        {!shownResult && !problem && <p className="quiet" style={{ margin: 0 }}>{t.calculating}</p>}
        {shownResult?.results.map((r) => {
          const before = baseline?.results.find((b) => b.key === r.key);
          return (
            <div key={r.key}>
              <p className="quiet" style={{ margin: 0 }}>{r.name} · {r.tool}</p>
              {r.outputs.map((o) => {
                const now = shown(o, r.values[o.name]);
                const was = before ? shown(o, before.values[o.name]) : now;
                return (
                  <p key={o.name} style={{ margin: 0, fontSize: 20 }} data-testid={`preview-${o.name}`}>
                    <span className="quiet" style={{ fontSize: 16 }}>{o.label}: </span>{now}
                    {was !== now && <span className="quiet" style={{ fontSize: 16 }}> ({t.was(was)})</span>}
                  </p>
                );
              })}
            </div>
          );
        })}
        {shownResult && shownResult.results.length === 0 && !shownResult.stopped && <p className="quiet" style={{ margin: 0 }}>{t.nothingLater}</p>}
        {shownResult?.stopped && (
          <p className="quiet" style={{ margin: 0, fontSize: 14 }}>
            {t.stopped[shownResult.stopped.why]?.(shownResult.stopped.name)
              ?? t.stoppedOther(shownResult.stopped.name, errorText(shownResult.stopped.why))}
          </p>
        )}
        {busy && shownResult && <p className="quiet" style={{ margin: 0, fontSize: 14 }}>{t.calculating}</p>}
        {problem && <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>}
      </div>
    </section>
  );
}

function Part({ runId }: { runId: string }) {
  const t = messages().review;
  const [part, setPart] = useState<PartData | null>(null);
  const [state, setState] = useState<"loading" | "none" | "error" | "ready">("loading");
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let gone = false;
    api<RunDetail>(`/runs/${runId}`).then(async (run) => {
      if (!run.request?.cad_file) { if (!gone) setState("none"); return; }
      const p = await api<PartData>(`/runs/${runId}/part`);
      if (!gone) { setPart(p); setState("ready"); }
    }).catch((e: unknown) => {
      if (gone) return;
      setProblem(errorText(e instanceof ApiError ? e.code : "unknown"));
      setState("error");
    });
    return () => { gone = true; };
  }, [runId]);

  if (state === "none") return <p className="quiet" style={{ margin: 0 }}>{t.noPart}</p>;
  if (state === "error") return <p className="error" role="alert" style={{ margin: 0 }}>{problem}</p>;
  if (state === "loading" || !part) return <p role="status" className="quiet" style={{ margin: 0 }}>{t.loadingPart}</p>;
  return <PartView part={part} />;
}
